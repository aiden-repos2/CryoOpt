#include "tree_event_fixture.h"

#include <QHeaderView>

static EventCapture *currentCapture = nullptr;

EventCapture::EventCapture(QTreeView &tree)
    : tree(&tree), previousCapture(currentCapture)
{
    currentCapture = this;
    previousHandler = QAccessible::installUpdateHandler(receive);
}

EventCapture::~EventCapture()
{
    QAccessible::installUpdateHandler(previousHandler);
    currentCapture = previousCapture;
}

void EventCapture::receive(QAccessibleEvent *event)
{
    if (!currentCapture)
        return;
    const auto type = event->type();
    if (type != QAccessible::Selection && type != QAccessible::SelectionAdd
        && type != QAccessible::SelectionRemove && type != QAccessible::SelectionWithin
        && type != QAccessible::Focus)
        return;
    auto &capture = *currentCapture;
    const bool previouslyHandling = capture.handling;
    capture.handling = true;
    auto *iface = event->accessibleInterface();
    const bool live = iface && iface->isValid();
    // Copy all interface-derived values while the event is live; never retain the interface.
    capture.events.append({type, event->child(), live ? iface->role() : QAccessible::NoRole,
        live ? iface->text(QAccessible::Name) : QString(),
        capture.tree && event->object() == capture.tree, live});
    const auto observer = capture.afterEvent;
    if (observer)
        observer();
    capture.handling = previouslyHandling;
}

static QJsonObject eventDetails(QAccessible::Event type, int child,
                                QAccessible::Role role, const QString &token)
{
    return {{"type", int(type)}, {"child", child}, {"role", int(role)}, {"token", token}};
}

void expectTreeEvents(ReadReport &report, const EventCapture &capture,
                      const QList<ExpectedTreeEvent> &expected)
{
    QJsonArray actualJson, expectedJson;
    for (const auto &event : capture.events) {
        auto detail = eventDetails(event.type, event.child, event.role, event.token);
        detail.insert("owner", event.owner);
        detail.insert("live", event.live);
        actualJson.append(detail);
    }
    for (const auto &event : expected)
        expectedJson.append(eventDetails(event.type, event.child, event.role, event.token));
    report.check(capture.events.size() == expected.size(), "exact selection notification count; no extra Focus",
                 {{"actual", actualJson}, {"expected", expectedJson}});
    for (int i = 0; i < qMin(capture.events.size(), expected.size()); ++i) {
        const auto &actual = capture.events[i];
        const auto &wanted = expected[i];
        report.check(actual.type == wanted.type && actual.child == wanted.child
                         && actual.role == wanted.role && actual.token == wanted.token
                         && actual.owner && actual.live,
                     "notification resolves to the authored live tree or model cell",
                     {{"actual", actualJson[i]}, {"expected", expectedJson[i]}});
    }
}

QStringList eventModelTokens(const QTreeView &view)
{
    QStringList tokens;
    for (const auto &index : view.selectionModel()->selectedIndexes())
        tokens.append(index.data().toString());
    tokens.sort();
    return tokens;
}

void expectEventSelection(ReadReport &report, const QTreeView &view,
                          QStringList expected, const QString &currentToken)
{
    expected.sort();
    const auto actual = eventModelTokens(view);
    report.check(actual == expected, "model selection equals independent authored tokens",
                 {{"actual", QJsonArray::fromStringList(actual)},
                  {"expected", QJsonArray::fromStringList(expected)}});
    report.check(view.currentIndex().data().toString() == currentToken, "notification preserves current index");
}

EventFixture::EventFixture(ReadReport &report) : report(report)
{
    fixture.view.setAccessibleName("event-tree");
    fixture.view.setAnimated(false);
    fixture.view.setAutoScroll(false);
    fixture.current("B/1", 2);
    fixture.settle();
    auto *tree = QAccessible::queryAccessibleInterface(&fixture.view);
    report.check(tree && tree->isValid() && tree->role() == QAccessible::Tree,
                 "fixture exposes a live accessible tree");
}

QItemSelection EventFixture::ranges(const QStringList &tokens) const
{
    QItemSelection result;
    for (const auto &token : tokens) {
        const auto split = token.lastIndexOf("/c");
        const auto index = fixture.index(token.left(split), token.mid(split + 2).toInt());
        report.check(index.isValid() && index.data().toString() == token, "authored token resolves in public model");
        result.select(index, index);
    }
    return result;
}

void EventFixture::seed(const QStringList &tokens)
{
    fixture.view.selectionModel()->select(ranges(tokens), QItemSelectionModel::ClearAndSelect);
    expectEventSelection(report, fixture.view, tokens, "B/1/c2");
}

QStringList EventFixture::viewState() const
{
    QStringList state{fixture.view.rootIndex().data().toString(),
                      fixture.view.currentIndex().data().toString()};
    for (const QString &path : {"A", "A/0", "A/1", "B", "B/0", "B/1"}) {
        const auto index = fixture.index(path);
        state.append(QString("%1:%2:%3").arg(path).arg(fixture.view.isExpanded(index))
            .arg(fixture.view.isRowHidden(index.row(), index.parent())));
    }
    for (int column = 0; column < 3; ++column)
        state.append(QString("c%1:%2:%3").arg(column).arg(fixture.view.isColumnHidden(column))
            .arg(fixture.view.header()->visualIndex(column)));
    return state;
}

void EventFixture::change(const QItemSelection &ranges, QItemSelectionModel::SelectionFlags flags,
                          const QStringList &expected, const QList<ExpectedTreeEvent> &events)
{
    const auto before = viewState();
    EventCapture capture(fixture.view);
    fixture.view.selectionModel()->select(ranges, flags);
    expectTreeEvents(report, capture, events);
    expectEventSelection(report, fixture.view, expected, "B/1/c2");
    report.check(viewState() == before, "notification preserves root, expansion, hidden state and column order");
}
