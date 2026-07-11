#include "tree_selection_fixture.h"

static const QStringList allPaths{"A", "A/0", "A/1", "B", "B/0", "B/1"};

static QStringList unit(SelectionBehavior behavior, const QString &path, int column)
{
    if (behavior == QAbstractItemView::SelectRows)
        return selectionTokens({path}, {0, 1, 2});
    if (behavior == QAbstractItemView::SelectColumns)
        return selectionTokens(allPaths, {column});
    return selectionTokens({path}, {column});
}

void testSelectionCells(ReadReport &report, SelectionMode mode, SelectionBehavior behavior)
{
    ActionFixture test(report);
    test.configure(mode, behavior);
    const bool allowed = mode != QAbstractItemView::NoSelection;
    const auto before = unit(behavior, "A/1", 0);
    const auto target = unit(behavior, "B/0", 1);
    const auto id = test.cellId("B/0", 1);
    auto *selection = test.selection();
    if (!selection)
        return;
    report.phase = "explicit cell selection adds the permitted behavior unit";
    test.seed(before);
    test.result(selection->select(test.live(id)), allowed, "select B/0/c1 through selection interface");
    QStringList after = before;
    if (allowed) {
        if (mode == QAbstractItemView::SingleSelection)
            after = target;
        else if (mode == QAbstractItemView::ContiguousSelection)
            after = selectionTokens(behavior == QAbstractItemView::SelectColumns ? allPaths
                : QStringList{"A/1", "B", "B/0"}, behavior == QAbstractItemView::SelectRows
                    ? QList<int>{0, 1, 2} : QList<int>{0, 1});
        else
            after = before + target;
    }
    test.expect(after, "cell-interface selection");
    report.phase = "explicit select is idempotent rather than toggle";
    test.seed(target);
    test.result(selection->select(test.live(id)), allowed, "select already-selected cell unit");
    test.expect(target, "already-selected cell unit");
    report.phase = "explicit unselect removes the last behavior unit";
    test.seed(target);
    test.result(selection->unselect(test.live(id)), allowed, "unselect final cell unit");
    test.expect(allowed ? QStringList{} : target, "last cell-unit removal");
    report.phase = "explicit unselect is idempotent";
    test.seed({});
    test.result(selection->unselect(test.live(id)), allowed, "unselect already-empty unit");
    test.expect({}, "already-empty unit");
    report.phase = "toggle action selects the proper cell row or column";
    test.seed({});
    auto *cell = test.live(id);
    auto *action = cell ? cell->actionInterface() : nullptr;
    report.check(action, "tree cell exposes a toggle action");
    if (action)
        action->doAction(QAccessibleActionInterface::toggleAction());
    test.expect(allowed ? target : QStringList{}, "toggle initially unselected unit");
    report.phase = "toggle action can deselect the final unit";
    test.seed(target);
    cell = test.live(id);
    action = cell ? cell->actionInterface() : nullptr;
    if (action)
        action->doAction(QAccessibleActionInterface::toggleAction());
    test.expect(allowed ? QStringList{} : target, "toggle initially selected unit");
}

void testSelectAllAndClear(ReadReport &report, SelectionMode mode, SelectionBehavior behavior)
{
    ActionFixture test(report);
    test.configure(mode, behavior);
    const auto before = unit(behavior, "A/0", 0);
    const bool enabled = mode != QAbstractItemView::NoSelection;
    const bool allAllowed = enabled && mode != QAbstractItemView::SingleSelection;
    auto *selection = test.selection();
    if (!selection)
        return;
    report.phase = "select all validates the number of permitted behavior units";
    test.seed(before);
    test.result(selection->selectAll(), allAllowed, "select all in populated tree");
    test.expect(allAllowed ? selectionTokens(allPaths, {0, 1, 2}) : before, "select all populated tree");
    report.phase = "clear permits an empty selection without changing current index";
    test.fixture.current("B/1", 2);
    const QPersistentModelIndex current = test.fixture.view.currentIndex();
    test.seed(before);
    test.result(selection->clear(), enabled, "clear authored selection");
    test.expect(enabled ? QStringList{} : before, "clear selection");
    report.check(test.fixture.view.currentIndex() == current,
                 "selection clear does not alter the independent current index");
    report.phase = "clear is idempotent";
    test.seed({});
    test.result(selection->clear(), enabled, "clear already-empty selection");
    test.expect({}, "clear already-empty selection");
}

void testSelectAllEligibility(ReadReport &report)
{
    for (SelectionBehavior behavior : {QAbstractItemView::SelectItems, QAbstractItemView::SelectRows,
                                       QAbstractItemView::SelectColumns}) {
        ActionFixture test(report);
        test.configure(QAbstractItemView::SingleSelection, behavior);
        const auto keep = unit(behavior, "B/0", 1);
        for (const auto &path : allPaths)
            for (int column = 0; column < 3; ++column) {
                const auto index = test.fixture.index(path, column);
                test.fixture.model.itemFromIndex(index)->setSelectable(keep.contains(index.data().toString()));
            }
        report.phase = QString("select all with one eligible behavior unit %1").arg(int(behavior));
        test.seed({});
        auto *selection = test.selection();
        if (!selection)
            continue;
        test.result(selection->selectAll(), true, "select all single eligible behavior unit");
        test.expect(keep, "single eligible behavior unit");
        test.result(selection->clear(), true, "clear single eligible behavior unit");
        test.expect({}, "single eligible behavior unit cleared");
    }
    ActionFixture test(report);
    report.phase = "selectAll preserves collapsed and outside-root authored selections";
    test.configure(QAbstractItemView::ExtendedSelection, QAbstractItemView::SelectItems);
    test.fixture.view.collapse(test.fixture.index("A"));
    selectionDrain();
    test.seed({"A/0/c1"});
    auto *selection = test.selection();
    if (!selection)
        return;
    test.result(selection->selectAll(), true, "select all represented rows with parked selection");
    test.expect(QStringList{"A/0/c1"} + selectionTokens({"A", "B", "B/0", "B/1"}, {0, 1, 2}),
                "select all leaves the parked selected cell intact");
    test.result(selection->clear(), true, "explicit clear removes parked selection too");
    test.expect({}, "clear leaves the entire selection empty");
}
