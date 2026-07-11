#include "tree_selection_fixture.h"

void testSelectionRows(ReadReport &report, SelectionMode mode, SelectionBehavior behavior)
{
    ActionFixture test(report);
    test.configure(mode, behavior);
    const bool allowed = mode != QAbstractItemView::NoSelection
        && behavior != QAbstractItemView::SelectColumns
        && !(mode == QAbstractItemView::SingleSelection && behavior == QAbstractItemView::SelectItems);
    const auto target = selectionTokens({"B/0"}, {0, 1, 2});
    const auto before = selectionTokens({"A/1"}, behavior == QAbstractItemView::SelectItems
        ? QList<int>{0} : QList<int>{0, 1, 2});
    report.phase = "direct flattened row addition across model parents";
    test.seed(before);
    auto *table = test.table();
    if (!table)
        return;
    test.result(table->selectRow(4), allowed, "select B/0 at flattened row four");
    const auto after = !allowed ? before : mode == QAbstractItemView::SingleSelection ? target
        : mode == QAbstractItemView::ContiguousSelection
            ? selectionTokens({"A/1", "B", "B/0"}, {0, 1, 2}) : before + target;
    test.expect(after, "row addition");
    report.phase = "idempotent direct row select";
    test.seed(target);
    test.result(table->selectRow(4), allowed, "already-selected row");
    test.expect(target, "already-selected row");
    report.phase = "last row removal";
    test.seed(target);
    test.result(table->unselectRow(4), allowed, "unselect final row");
    test.expect(allowed ? QStringList{} : target, "last row removal");
    report.phase = "idempotent direct row unselect";
    test.seed({});
    test.result(table->unselectRow(4), allowed, "already-unselected row");
    test.expect({}, "already-unselected row");
}

void testContiguousRows(ReadReport &report)
{
    ActionFixture test(report);
    test.configure(QAbstractItemView::ContiguousSelection, QAbstractItemView::SelectRows);
    const auto middle = selectionTokens({"A/1", "B", "B/0"}, {0, 1, 2});
    report.phase = "contiguous interior row removal cannot truncate other parents";
    test.seed(middle);
    auto *table = test.table();
    if (!table)
        return;
    test.result(table->unselectRow(3), false, "remove interior parent B");
    test.expect(middle, "refused interior row removal");
    test.rows({2, 3, 4});
    report.phase = "contiguous endpoint removal";
    test.seed(middle);
    test.result(table->unselectRow(4), true, "remove bottom endpoint B/0");
    test.expect(selectionTokens({"A/1", "B"}, {0, 1, 2}), "endpoint leaves preceding rows selected");
    test.rows({2, 3});
    report.phase = "contiguous cell rectangle hole is refused";
    test.configure(QAbstractItemView::ContiguousSelection, QAbstractItemView::SelectItems);
    const auto rectangle = selectionTokens({"A/1", "B", "B/0"}, {0, 1});
    const auto id = test.cellId("B", 0);
    test.seed(rectangle);
    auto *selection = test.selection();
    if (!selection)
        return;
    test.result(selection->unselect(test.live(id)), false, "remove rectangle interior-edge cell");
    test.expect(rectangle, "refused nonrectangular remainder");
    report.phase = "one-column rectangle endpoint removal";
    test.seed(selectionTokens({"A/1", "B", "B/0"}, {1}));
    const auto endpoint = test.cellId("B/0", 1);
    test.result(selection->unselect(test.live(endpoint)), true, "remove one-column endpoint");
    test.expect(selectionTokens({"A/1", "B"}, {1}), "remaining one-column rectangle");
}

void testRowEligibility(ReadReport &report)
{
    ActionFixture test(report);
    test.configure(QAbstractItemView::SingleSelection, QAbstractItemView::SelectItems);
    auto *disabled = test.fixture.model.itemFromIndex(test.fixture.index("B/0", 0));
    auto *unselectable = test.fixture.model.itemFromIndex(test.fixture.index("B/0", 2));
    disabled->setEnabled(false);
    unselectable->setSelectable(false);
    report.phase = "one eligible row cell permits a SingleSelection item unit";
    test.seed({"A/1/c0"});
    auto *table = test.table();
    if (!table)
        return;
    test.result(table->selectRow(4), true, "select row with one eligible cell");
    test.expect({"B/0/c1"}, "ineligible holes are excluded from the selected row");
    test.rows({4});
    test.result(table->unselectRow(4), true, "unselect one-eligible-cell row");
    test.expect({}, "one-eligible-cell row clears");
    test.fixture.model.itemFromIndex(test.fixture.index("B/0", 1))->setSelectable(false);
    report.phase = "wholly ineligible row refuses without clearing a valid selection";
    test.seed({"A/1/c0"});
    test.result(table->selectRow(4), false, "select wholly ineligible row");
    test.result(table->unselectRow(4), false, "unselect wholly ineligible row");
    test.expect({"A/1/c0"}, "ineligible row leaves authored selection untouched");
    test.rows({});
}

void testNestedRootRows(ReadReport &report)
{
    ActionFixture test(report);
    test.configure(QAbstractItemView::ExtendedSelection, QAbstractItemView::SelectRows);
    auto *root = test.fixture.model.itemFromIndex(test.fixture.index("A/0"));
    test.fixture.append(root, "A/0/X", 2);
    test.fixture.append(root, "A/0/Y", 2);
    test.fixture.view.setRootIndex(test.fixture.index("A/0"));
    selectionDrain();
    report.phase = "nested nondefault root has a different logical width";
    report.check(test.fixture.model.columnCount() == 3
                     && test.fixture.model.columnCount(test.fixture.view.rootIndex()) == 2
                     && test.fixture.visibleRows().size() == 2,
                 "nested root is two columns wide inside a three-column model");
    test.seed({"B/c2"});
    auto *table = test.table();
    if (!table)
        return;
    test.result(table->selectRow(1), true, "select row relative to nested root");
    test.expect({"B/c2", "A/0/Y/c0", "A/0/Y/c1"}, "nested row and outside-root selection");
    test.rows({1});
    test.columns({});
    test.result(table->unselectRow(1), true, "unselect nested-root row");
    test.expect({"B/c2"}, "outside-root selection survives row removal");
}
