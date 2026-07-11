#include "tree_event_fixture.h"

#include <QAbstractTableModel>
#include <QCoreApplication>
#include <QEvent>
#include <utility>

struct ModelWork
{
    int flags = 0;
    int indexes = 0;
    int parents = 0;
    bool operator==(const ModelWork &other) const
    { return flags == other.flags && indexes == other.indexes && parents == other.parents; }
    QJsonObject json() const { return {{"flags", flags}, {"indexes", indexes}, {"parents", parents}}; }
};

struct EventProbe
{
    bool tracking = false;
    bool inSelectionChanged = false;
    bool dispatched = false;
    EventCapture *capture = nullptr;
    ModelWork notification, observer, bookkeeping, afterDispatch;

    void read(int ModelWork::*counter)
    {
        if (!tracking)
            return;
        const bool handling = capture && capture->handling;
        auto &work = handling ? observer : inSelectionChanged ? notification : bookkeeping;
        ++(work.*counter);
        if (dispatched && inSelectionChanged && !handling)
            ++(afterDispatch.*counter);
    }
};

class CountedEventModel final : public QAbstractTableModel
{
public:
    CountedEventModel(EventProbe &probe, int rows, QString prefix = "r")
        : probe(probe), rows(rows), prefix(std::move(prefix)) {}
    int rowCount(const QModelIndex &parent = {}) const override { return parent.isValid() ? 0 : rows; }
    int columnCount(const QModelIndex & = {}) const override { return 2; }
    QModelIndex index(int row, int column, const QModelIndex &parent = {}) const override
    {
        probe.read(&ModelWork::indexes);
        return !parent.isValid() && row >= 0 && row < rows && column >= 0 && column < 2
            ? createIndex(row, column) : QModelIndex();
    }
    QModelIndex parent(const QModelIndex &) const override
    {
        probe.read(&ModelWork::parents);
        return {};
    }
    Qt::ItemFlags flags(const QModelIndex &index) const override
    {
        probe.read(&ModelWork::flags);
        return index.isValid() ? Qt::ItemFlags(Qt::ItemIsEnabled | Qt::ItemIsSelectable) : Qt::NoItemFlags;
    }
    QVariant data(const QModelIndex &index, int role = Qt::DisplayRole) const override
    {
        return index.isValid() && role == Qt::DisplayRole
            ? QVariant(prefix + QString("%1/c%2").arg(index.row()).arg(index.column())) : QVariant();
    }
private:
    EventProbe &probe;
    int rows;
    QString prefix;
};

class MeasuredEventTree final : public QTreeView
{
public:
    explicit MeasuredEventTree(EventProbe &probe) : probe(probe) {}
protected:
    void selectionChanged(const QItemSelection &selected, const QItemSelection &deselected) override
    {
        const bool previous = probe.inSelectionChanged;
        probe.inSelectionChanged = true;
        QTreeView::selectionChanged(selected, deselected);
        probe.inSelectionChanged = previous;
    }
private:
    EventProbe &probe;
};

static void prepare(MeasuredEventTree &view, QAbstractItemModel &model)
{
    view.setModel(&model);
    view.setAccessibleName("event-tree");
    view.setAnimated(false);
    view.setAutoScroll(false);
    view.setUniformRowHeights(true);
    view.setSelectionMode(QAbstractItemView::ExtendedSelection);
    view.setSelectionBehavior(QAbstractItemView::SelectItems);
    view.resize(500, 300);
    view.show();
    view.doItemsLayout();
    for (int turn = 0; turn < 3; ++turn) {
        QCoreApplication::processEvents();
        QCoreApplication::sendPostedEvents(nullptr, QEvent::MetaCall);
    }
    // Exclude ordinary repaint-region calculation without bypassing selectionChanged().
    view.setUpdatesEnabled(false);
}

static void measuredChange(ReadReport &report, EventProbe &probe, MeasuredEventTree &view,
                           const QItemSelection &range, QItemSelectionModel::SelectionFlags flags,
                           const QStringList &expected, const ExpectedTreeEvent &event)
{
    EventCapture capture(view);
    probe = {};
    probe.capture = &capture;
    probe.tracking = true;
    view.selectionModel()->select(range, flags);
    const auto notification = probe.notification;
    const auto observer = probe.observer;
    const auto bookkeeping = probe.bookkeeping;
    readRecord("work_measured", {{"case", report.name}, {"phase", report.phase},
        {"notification", notification.json()}, {"observer", observer.json()},
        {"bookkeeping", bookkeeping.json()}});
    expectTreeEvents(report, capture, {event});
    expectEventSelection(report, view, expected, "r19999/c1");
    report.check(probe.notification == notification,
                 "independent full-selection validation is outside notification work");
    report.check(notification.flags <= 32 && notification.indexes <= 128 && notification.parents <= 128,
                 "notification discovery has bounded model work independent of range size",
                 {{"notification", notification.json()}, {"capture", observer.json()},
                  {"outside_selection_changed", bookkeeping.json()}});
    report.check(!view.rootIndex().isValid() && !view.isColumnHidden(0) && !view.isColumnHidden(1)
                     && !view.isRowHidden(0, {}) && !view.isRowHidden(19999, {}),
                 "notification preserves root and boundary row/column visibility");
    probe.tracking = false;
    probe.capture = nullptr;
}

void testSelectionEventLimits(ReadReport &report)
{
    EventProbe probe;
    CountedEventModel model(probe, 20000);
    MeasuredEventTree view(probe);
    prepare(view, model);
    const auto last = model.index(19999, 1);
    view.selectionModel()->setCurrentIndex(last, QItemSelectionModel::NoUpdate);
    report.check(model.rowCount() == 20000 && model.columnCount() == 2
                     && view.selectionModel()->selectedIndexes().isEmpty(),
                 "large fixture starts with forty thousand unselected eligible cells");
    QStringList all;
    all.reserve(40000);
    for (int row = 0; row < 20000; ++row)
        for (int column = 0; column < 2; ++column)
            all.append(QString("r%1/c%2").arg(row).arg(column));
    const QItemSelection whole(model.index(0, 0), last);
    const ExpectedTreeEvent coalesced{QAccessible::SelectionWithin, -1, QAccessible::Tree, "event-tree"};
    report.phase = "large range add without full index materialization";
    measuredChange(report, probe, view, whole, QItemSelectionModel::Select, all, coalesced);
    report.phase = "large range remove without full index materialization";
    measuredChange(report, probe, view, whole, QItemSelectionModel::Deselect, {}, coalesced);
    const QItemSelection single(last, last);
    report.phase = "single distant cell add has bounded model work";
    measuredChange(report, probe, view, single, QItemSelectionModel::Select, {"r19999/c1"},
                   {QAccessible::SelectionAdd, 40001, QAccessible::TreeItem, "r19999/c1"});
    report.phase = "single distant cell remove has bounded model work";
    measuredChange(report, probe, view, single, QItemSelectionModel::Deselect, {},
                   {QAccessible::SelectionRemove, 40001, QAccessible::TreeItem, "r19999/c1"});
}

void testSelectionEventObserverReplacement(ReadReport &report)
{
    EventProbe probe;
    CountedEventModel original(probe, 8), replacement(probe, 2, "replacement");
    QItemSelectionModel ownedSelection(&original);
    MeasuredEventTree view(probe);
    prepare(view, original);
    view.setSelectionModel(&ownedSelection);
    ownedSelection.setCurrentIndex(original.index(7, 1), QItemSelectionModel::NoUpdate);
    ownedSelection.select(original.index(1, 1), QItemSelectionModel::ClearAndSelect);
    expectEventSelection(report, view, {"r1/c1"}, "r7/c1");
    QItemSelection changed(original.index(3, 0), original.index(3, 0));
    changed.select(original.index(4, 1), original.index(4, 1));
    EventCapture capture(view);
    int notifications = 0;
    capture.afterEvent = [&] {
        ++notifications;
        if (notifications != 1)
            return;
        probe.dispatched = true;
        view.setModel(&replacement);
    };
    probe.capture = &capture;
    probe.tracking = true;
    report.phase = "observer replaces the model during the single prepared notification";
    ownedSelection.select(changed, QItemSelectionModel::ClearAndSelect);
    probe.tracking = false;
    probe.capture = nullptr;
    expectTreeEvents(report, capture,
                     {{QAccessible::SelectionWithin, -1, QAccessible::Tree, "event-tree"}});
    report.check(notifications == 1 && view.model() == &replacement,
                 "exactly one copied event lets the observer replace model ownership");
    report.check(probe.afterDispatch == ModelWork{},
                 "notification implementation performs no model index/flags/parent reads after observer return",
                 {{"after_dispatch", probe.afterDispatch.json()}, {"capture", probe.observer.json()}});
    expectEventSelection(report, view, {}, "");
    report.check(view.selectionModel()->model() == &replacement,
                 "replacement has its own empty selection model");
    QStringList oldTokens;
    for (const auto &index : ownedSelection.selectedIndexes())
        oldTokens.append(index.data().toString());
    oldTokens.sort();
    report.check(oldTokens == QStringList{"r3/c0", "r4/c1"}
                     && ownedSelection.currentIndex().data().toString() == "r7/c1",
                 "observer preserves the original selection-model result and current index");
    report.check(original.index(1, 1).data().toString() == "r1/c1"
                     && replacement.index(0, 1).data().toString() == "replacement0/c1",
                 "notification does not alter either model's data");
}
