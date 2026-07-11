#include "tree_selection_fixture.h"

#include <limits>

static const QStringList initialSelection{"B/1/c0"};

static void refuseCell(ActionFixture &test, QAccessible::Id id, const QString &name,
                       const QStringList &before = initialSelection)
{
    for (bool selecting : {true, false}) {
        test.seed(before);
        auto *selection = test.selection();
        auto *cell = id ? test.live(id) : nullptr;
        if (!selection || (id && !cell))
            continue;
        const QString operation = name + (selecting ? " select" : " unselect");
        test.result(selecting ? selection->select(cell) : selection->unselect(cell), false, operation);
        test.expect(before, operation);
    }
}

static void invalidTargets(ReadReport &report)
{
    ActionFixture test(report);
    test.configure(QAbstractItemView::ExtendedSelection, QAbstractItemView::SelectItems);
    report.phase = "invalid flattened row and logical column indices";
    for (bool row : {true, false}) {
        const int count = row ? test.fixture.visibleRows().size() : test.fixture.model.columnCount();
        for (int invalid : {-1, count, std::numeric_limits<int>::max()}) {
            for (bool selecting : {true, false}) {
                test.seed(initialSelection);
                auto *table = test.table();
                if (!table)
                    continue;
                const bool result = row ? (selecting ? table->selectRow(invalid) : table->unselectRow(invalid))
                    : (selecting ? table->selectColumn(invalid) : table->unselectColumn(invalid));
                test.result(result, false, "out-of-range action");
                test.expect(initialSelection, "out-of-range action");
            }
        }
    }
    report.phase = "null, header, and foreign-view cell targets";
    refuseCell(test, 0, "null cell");
    auto *tree = test.tree();
    auto *header = tree ? tree->child(1) : nullptr;
    report.check(header && header->role() == QAccessible::ColumnHeader, "header fixture is not a data cell");
    if (header)
        refuseCell(test, QAccessible::uniqueId(header), "header");

    QTreeView other;
    other.setModel(&test.fixture.model);
    other.expandAll();
    other.show();
    selectionDrain();
    const auto foreignSeed = test.fixture.index("B/0", 2);
    other.selectionModel()->select(foreignSeed, QItemSelectionModel::ClearAndSelect);
    auto *otherTree = QAccessible::queryAccessibleInterface(&other);
    auto *table = otherTree ? otherTree->tableInterface() : nullptr;
    auto *cell = table ? table->cellAt(1, 1) : nullptr;
    report.check(cell && cell->text(QAccessible::Name) == "A/0/c1",
                 "foreign-view target shares the model but has a distinct owner");
    if (cell)
        refuseCell(test, QAccessible::uniqueId(cell), "other view with the same model");
    report.check(other.selectionModel()->selectedIndexes() == QModelIndexList{foreignSeed},
                 "foreign target refusal leaves the other view selection unchanged");
}

static void disabledTargets(ReadReport &report)
{
    ActionFixture test(report);
    test.configure(QAbstractItemView::ExtendedSelection, QAbstractItemView::SelectItems);
    const auto id = test.cellId("A/0", 1);
    report.phase = "disabled view";
    test.fixture.view.setEnabled(false);
    refuseCell(test, id, "disabled view cell");
    for (int action = 0; action < 6; ++action) {
        test.seed(initialSelection);
        auto *table = test.table();
        auto *selection = test.selection();
        if (!table || !selection)
            continue;
        const bool result = action == 0 ? table->selectRow(1)
            : action == 1 ? table->unselectRow(1)
            : action == 2 ? table->selectColumn(1)
            : action == 3 ? table->unselectColumn(1)
            : action == 4 ? selection->selectAll() : selection->clear();
        test.result(result, false, "disabled view action");
        test.expect(initialSelection, "disabled view action");
    }
    test.fixture.view.setEnabled(true);
    for (Qt::ItemFlag denied : {Qt::ItemIsEnabled, Qt::ItemIsSelectable}) {
        report.phase = denied == Qt::ItemIsEnabled ? "disabled cell" : "unselectable cell";
        auto *item = test.fixture.model.itemFromIndex(test.fixture.index("A/0", 1));
        const auto flags = item->flags();
        item->setFlags(flags & ~denied);
        refuseCell(test, id, report.phase);
        item->setFlags(flags);
    }
    report.phase = "row without eligible cells";
    for (int column = 0; column < 3; ++column) {
        auto *item = test.fixture.model.itemFromIndex(test.fixture.index("A/0", column));
        item->setFlags(item->flags() & ~Qt::ItemIsSelectable);
    }
    for (bool selecting : {true, false}) {
        test.seed(initialSelection);
        if (auto *table = test.table())
            test.result(selecting ? table->selectRow(1) : table->unselectRow(1), false,
                        "row without eligible cells");
        test.expect(initialSelection, "row without eligible cells");
    }
}

static void unrepresentedTargets(ReadReport &report, const QString &mutation)
{
    ActionFixture test(report);
    test.configure(QAbstractItemView::ExtendedSelection, QAbstractItemView::SelectItems);
    const auto parkedId = test.cellId("A/0", 1);
    const QStringList before{"A/0/c1", "B/1/c0"};
    test.seed(before);
    report.phase = mutation + " target before queued cleanup";
    if (mutation == "collapsed")
        test.fixture.view.collapse(test.fixture.index("A"));
    else if (mutation == "hidden")
        test.fixture.view.setRowHidden(0, test.fixture.index("A"), true);
    else
        test.fixture.view.setRootIndex(test.fixture.index("B"));
    report.check(!test.fixture.visibleRows().contains(test.fixture.index("A/0")),
                 "saved target has left the represented model rows");
    refuseCell(test, parkedId, mutation + " saved cell", before);
    selectionDrain();
    report.phase = mutation + " selections preserved by additive actions";
    test.seed(before);
    const auto target = test.cellId("B/0", 2);
    auto *selection = test.selection();
    auto *cell = test.live(target);
    if (selection && cell)
        test.result(selection->select(cell), true, "add represented cell");
    test.expect(before + QStringList{"B/0/c2"}, "add represented cell");
    const int row = test.fixture.visibleRows().indexOf(test.fixture.index("B/0"));
    if (auto *table = test.table())
        test.result(table->selectRow(row), true, "add represented row");
    test.expect(before + selectionTokens({"B/0"}, {0, 1, 2}), "add represented row");
    if (auto *table = test.table())
        test.result(table->unselectRow(row), true, "remove only represented row");
    test.expect(before, "remove only represented row");
}

void testSelectionBoundaries(ReadReport &report)
{
    invalidTargets(report);
    disabledTargets(report);
    for (const QString &mutation : {QString("collapsed"), QString("hidden"), QString("outside root")})
        unrepresentedTargets(report, mutation);
}
