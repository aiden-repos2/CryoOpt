#include "tree_cache_lifetime.h"

#include <QApplication>
#include <QEvent>
#include <QEventLoop>
#include <QSet>

void drainLifetimeEvents()
{
    // Fixed turns cover the delayed layout, reset notification, and retirement.
    for (int turn = 0; turn < 3; ++turn) {
        QCoreApplication::processEvents(QEventLoop::AllEvents);
        QCoreApplication::sendPostedEvents(nullptr, QEvent::MetaCall);
    }
}

LifetimeFixture::LifetimeFixture(ReadReport &report_)
    : report(report_), fixture(std::make_unique<TreeFixture>())
{
    fixture->view.setAnimated(false);
    fixture->view.setAutoScroll(false);
    drainLifetimeEvents();
    auto *tree = QAccessible::queryAccessibleInterface(&fixture->view);
    report.check(tree && tree->isValid() && tree->tableInterface(),
                 "fixture exposes a live accessible tree table");
    if (tree)
        treeId = QAccessible::uniqueId(tree);
    report.check(fixture->visibleRows().size() == 6
                     && fixture->model.columnCount() == 2
                     && !fixture->view.isAnimated() && !fixture->view.hasAutoScroll(),
                 "fixture starts with six expanded rows and two logical columns");
}

QAccessibleInterface *LifetimeFixture::live(QAccessible::Id id, const QString &expected)
{
    auto *iface = QAccessible::accessibleInterface(id);
    report.check(id && iface, "saved ID still resolves", {{"id", double(id)}, {"path", expected}});
    if (!iface)
        return nullptr;
    report.check(iface->isValid(), "resolved cell or header remains valid", {{"path", expected}});
    if (!iface->isValid())
        return nullptr;
    const QString actual = iface->text(QAccessible::Name);
    report.check(actual == expected, "saved ID preserves model identity",
                 {{"expected", expected}, {"actual", actual}});
    return iface;
}

QAccessible::Id LifetimeFixture::cell(const QString &path, int column)
{
    const auto index = fixture->index(path, column);
    const auto rows = fixture->visibleRows();
    const int row = rows.indexOf(index.siblingAtColumn(0));
    report.check(index.isValid() && row >= 0, "requested model cell is represented", {{"path", path}});
    auto *tree = QAccessible::accessibleInterface(treeId);
    auto *table = tree ? tree->tableInterface() : nullptr;
    report.check(table, "saved tree ID resolves to a table");
    if (row < 0 || !table)
        return 0;
    auto *iface = table->cellAt(row, column);
    const auto id = iface ? QAccessible::uniqueId(iface) : 0;
    live(id, index.data().toString());
    return id;
}

QAccessible::Id LifetimeFixture::header(int column)
{
    auto *tree = QAccessible::accessibleInterface(treeId);
    auto *iface = tree ? tree->child(column) : nullptr;
    const auto id = iface ? QAccessible::uniqueId(iface) : 0;
    live(id, fixture->model.headerData(column, Qt::Horizontal).toString());
    return id;
}

QList<QAccessible::Id> LifetimeFixture::prime()
{
    QList<QAccessible::Id> ids;
    for (int column = 0; column < 2; ++column)
        ids.append(header(column));
    for (const auto &row : fixture->visibleRows())
        for (int column = 0; column < 2; ++column)
            ids.append(cell(row.data(Qt::UserRole).toString(), column));
    report.check(ids.size() == 14 && !ids.contains(0)
                     && QSet<QAccessible::Id>(ids.begin(), ids.end()).size() == ids.size(),
                 "priming captures fourteen distinct live child IDs");
    return ids;
}

void LifetimeFixture::absent(const QList<QAccessible::Id> &ids)
{
    for (const auto id : ids)
        report.check(id && !QAccessible::accessibleInterface(id), "retired ID is released",
                     {{"id", double(id)}});
}

void LifetimeFixture::hideFirstChild()
{
    fixture->view.setRowHidden(0, fixture->index("A"), true);
    report.check(fixture->view.isRowHidden(0, fixture->index("A"))
                     && fixture->visibleRows().size() == 5,
                 "hide mutation removes only A/0 from represented model rows");
}

void LifetimeFixture::collapseFirstParent()
{
    fixture->view.collapse(fixture->index("A"));
    report.check(!fixture->view.isExpanded(fixture->index("A"))
                     && fixture->visibleRows().size() == 4,
                 "collapse mutation removes both A descendants from represented rows");
}

void LifetimeFixture::parked(QAccessible::Id id)
{
    auto *iface = live(id, "A/0/c1");
    if (!iface)
        return;
    auto *coordinates = iface->tableCellInterface();
    report.check(coordinates && coordinates->rowIndex() == -1,
                 "parked model cell has no represented row");
    live(id, "A/0/c1");
}
