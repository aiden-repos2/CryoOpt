#include "tree_selection_fixture.h"

#include <QHeaderView>

static QStringList allPaths()
{
    return {"A", "A/0", "A/1", "B", "B/0", "B/1"};
}

static QStringList columnTokens(const QList<int> &columns)
{
    return selectionTokens(allPaths(), columns);
}

void testSelectionColumns(ReadReport &report, SelectionMode mode, SelectionBehavior behavior)
{
    ActionFixture action(report);
    action.configure(mode, behavior);
    auto *table = action.table();
    if (!table)
        return;
    const bool allowed = mode != QAbstractItemView::NoSelection
        && behavior != QAbstractItemView::SelectRows
        && !(mode == QAbstractItemView::SingleSelection && behavior == QAbstractItemView::SelectItems);
    const bool single = mode == QAbstractItemView::SingleSelection;
    const auto first = columnTokens({0});
    const auto second = columnTokens({1});
    const auto both = columnTokens({0, 1});

    action.seed(first);
    action.result(table->selectColumn(1), allowed, "select nested column");
    action.expect(allowed ? (single ? second : both) : first, "select nested column");

    action.seed(second);
    action.result(table->selectColumn(1), allowed, "explicit column select is idempotent");
    action.expect(second, "explicit column select is idempotent");

    const auto removalSeed = single ? second : both;
    action.seed(removalSeed);
    action.result(table->unselectColumn(1), allowed, "unselect requested column only");
    action.expect(allowed ? (single ? QStringList{} : first) : removalSeed,
                  "unselect requested column only");

    action.seed(second);
    action.result(table->unselectColumn(1), allowed, "last column can be removed");
    action.expect(allowed ? QStringList{} : second, "last column can be removed");

    action.seed(first);
    action.result(table->unselectColumn(1), allowed, "absent eligible column is a successful no-op");
    action.expect(first, "absent eligible column is a successful no-op");
    for (int column : {-1, 3}) {
        action.seed(first);
        action.result(table->selectColumn(column), false, "invalid column selection refused");
        action.expect(first, "invalid column selection refused");
        action.result(table->unselectColumn(column), false, "invalid column deselection refused");
        action.expect(first, "invalid column deselection refused");
    }
}

void testContiguousColumns(ReadReport &report)
{
    ActionFixture action(report);
    action.configure(QAbstractItemView::ContiguousSelection, QAbstractItemView::SelectColumns);
    auto &view = action.fixture.view;
    view.header()->moveSection(2, 0);
    view.setColumnHidden(0, true);
    selectionDrain();
    report.check(view.header()->logicalIndex(0) == 2 && view.header()->logicalIndex(1) == 0
                     && view.header()->logicalIndex(2) == 1 && view.isColumnHidden(0),
                 "fixture visual column order is 2,0,1 with logical zero hidden");
    auto *table = action.table();
    if (!table)
        return;
    action.seed(columnTokens({2}));
    action.result(table->selectColumn(1), true, "extend through the visual middle column");
    action.expect(columnTokens({0, 1, 2}), "extend through the visual middle column");

    action.seed(columnTokens({0, 1, 2}));
    action.result(table->unselectColumn(0), false, "interior visual column removal refused");
    action.expect(columnTokens({0, 1, 2}), "interior visual column removal refused");

    action.seed(columnTokens({0, 1, 2}));
    action.result(table->unselectColumn(2), true, "remove visual edge without truncating others");
    action.expect(columnTokens({0, 1}), "remove visual edge without truncating others");

    action.seed(columnTokens({2}));
    action.result(table->selectColumn(0), true, "hidden logical column is visually adjacent");
    action.expect(columnTokens({0, 2}), "hidden logical column is visually adjacent");

    action.seed(columnTokens({0, 2}));
    action.result(table->unselectColumn(2), true, "hidden remaining column stays selected");
    action.expect(columnTokens({0}), "hidden remaining column stays selected");

    auto *hole = action.fixture.model.itemFromIndex(action.fixture.index("A/0", 0));
    hole->setFlags(hole->flags() & ~Qt::ItemIsSelectable);
    report.check(!(hole->flags() & Qt::ItemIsSelectable),
                 "fixture has an ineligible cell inside the visual bounding rectangle");
    auto eligibleRectangle = columnTokens({0, 1, 2});
    eligibleRectangle.removeAll("A/0/c0");
    action.seed(columnTokens({2}));
    action.result(table->selectColumn(1), true, "contiguous bounding rectangle ignores eligibility hole");
    action.expect(eligibleRectangle, "contiguous bounding rectangle ignores eligibility hole");
    action.seed(eligibleRectangle);
    action.result(table->unselectColumn(0), false, "one eligibility hole does not permit an interior cut");
    action.expect(eligibleRectangle, "one eligibility hole does not permit an interior cut");
}

static void completeQueries(ReadReport &report)
{
    ActionFixture action(report);
    action.configure(QAbstractItemView::ExtendedSelection, QAbstractItemView::SelectItems);
    action.seed({});
    action.columns({});
    const auto topLevelOnly = selectionTokens({"A", "B"}, {1});
    action.seed(topLevelOnly);
    action.columns({});
    action.expect(topLevelOnly, "top-level selections do not imply a complete tree column");
    action.seed(columnTokens({1}));
    action.columns({1});
    action.expect(columnTokens({1}), "complete nested column counted once");
    const auto partial = columnTokens({0}) + selectionTokens({"B/0"}, {2});
    action.seed(partial);
    action.columns({0});
    action.expect(partial, "partial second column omitted");
    action.seed(columnTokens({0, 2}));
    action.columns({0, 2});
    action.expect(columnTokens({0, 2}), "complete column numbers remain unique across parents");
}

static void rootAndHiddenColumns(ReadReport &report)
{
    ActionFixture action(report);
    action.configure(QAbstractItemView::ExtendedSelection, QAbstractItemView::SelectItems);
    auto &fixture = action.fixture;
    fixture.model.itemFromIndex(fixture.index("A"))->setColumnCount(2);
    fixture.view.setRootIndex(fixture.index("A"));
    fixture.view.header()->moveSection(1, 0);
    fixture.view.setColumnHidden(1, true);
    selectionDrain();
    report.check(fixture.model.columnCount() == 3
                     && fixture.model.columnCount(fixture.view.rootIndex()) == 2
                     && fixture.visibleRows().size() == 2
                     && fixture.view.header()->logicalIndex(0) == 1
                     && fixture.view.isColumnHidden(1),
                 "fixture has a two-column nested root with moved hidden logical column one");
    const auto outside = selectionTokens({"B/0"}, {2});
    const auto first = selectionTokens({"A/0", "A/1"}, {0});
    const auto full = selectionTokens({"A/0", "A/1"}, {0, 1}) + outside;
    action.seed(full);
    action.columns({0, 1});
    action.expect(full, "outside-root selection does not add a column");
    const auto partial = first + selectionTokens({"A/0"}, {1}) + outside;
    action.seed(partial);
    action.columns({0});
    auto *table = action.table();
    if (!table)
        return;
    action.result(table->selectColumn(1), true, "select hidden logical column under nested root");
    action.expect(full, "select hidden logical column preserves outside-root cells");
    action.seed(full);
    action.result(table->unselectColumn(1), true, "unselect hidden logical column under nested root");
    action.expect(first + outside, "unselect hidden logical column preserves outside-root cells");
}

static void eligibilityHoles(ReadReport &report)
{
    ActionFixture action(report);
    action.configure(QAbstractItemView::ExtendedSelection, QAbstractItemView::SelectColumns);
    auto &fixture = action.fixture;
    auto *disabled = fixture.model.itemFromIndex(fixture.index("A/0", 1));
    auto *unselectable = fixture.model.itemFromIndex(fixture.index("A/1", 1));
    disabled->setFlags(disabled->flags() & ~Qt::ItemIsEnabled);
    unselectable->setFlags(unselectable->flags() & ~Qt::ItemIsSelectable);
    for (const auto &path : allPaths()) {
        auto *item = fixture.model.itemFromIndex(fixture.index(path, 2));
        item->setFlags(item->flags() & ~Qt::ItemIsSelectable);
        report.check(!(item->flags() & Qt::ItemIsSelectable),
                     "fixture third column contains no selectable cells", {{"path", path}});
    }
    selectionDrain();
    report.check(!(disabled->flags() & Qt::ItemIsEnabled)
                     && !(unselectable->flags() & Qt::ItemIsSelectable),
                 "fixture column has distinct disabled and unselectable holes");
    auto eligible = columnTokens({1});
    eligible.removeAll("A/0/c1");
    eligible.removeAll("A/1/c1");
    action.seed(eligible);
    action.columns({1});
    auto *table = action.table();
    if (!table)
        return;
    action.result(table->selectColumn(1), true, "eligible column completeness ignores holes");
    action.expect(eligible, "eligible column completeness ignores holes");
    action.seed(columnTokens({0}));
    action.result(table->selectColumn(1), true, "column selection excludes ineligible holes");
    action.expect(columnTokens({0}) + eligible, "column selection excludes ineligible holes");
    action.seed(columnTokens({0}) + eligible);
    action.result(table->unselectColumn(1), true, "column deselection excludes ineligible holes");
    action.expect(columnTokens({0}), "column deselection excludes ineligible holes");
    action.seed(columnTokens({0}));
    action.columns({0});
    action.result(table->selectColumn(2), false, "all-ineligible column selection refused");
    action.expect(columnTokens({0}), "all-ineligible column selection refused");
    action.result(table->unselectColumn(2), false, "all-ineligible column deselection refused");
    action.expect(columnTokens({0}), "all-ineligible column deselection refused");
}

static void singleEligibleCell(ReadReport &report)
{
    ActionFixture action(report);
    action.configure(QAbstractItemView::SingleSelection, QAbstractItemView::SelectItems);
    for (const auto &path : allPaths()) {
        if (path == "B/1")
            continue;
        auto *item = action.fixture.model.itemFromIndex(action.fixture.index(path, 2));
        item->setFlags(item->flags() & ~Qt::ItemIsSelectable);
        report.check(!(item->flags() & Qt::ItemIsSelectable),
                     "fixture other third-column cells are ineligible", {{"path", path}});
    }
    const auto remaining = action.fixture.index("B/1", 2);
    report.check((remaining.flags() & Qt::ItemIsEnabled) && (remaining.flags() & Qt::ItemIsSelectable),
                 "fixture B/1/c2 is the sole eligible third-column cell");
    selectionDrain();
    auto *table = action.table();
    if (!table)
        return;
    action.seed(selectionTokens({"A/0"}, {0}));
    action.result(table->selectColumn(2), true, "single eligible cell makes a permitted column unit");
    action.expect(selectionTokens({"B/1"}, {2}), "single column unit replaces prior selection");
    action.seed(selectionTokens({"B/1"}, {2}));
    action.result(table->unselectColumn(2), true, "single eligible column unit can be removed");
    action.expect({}, "single eligible column unit can be removed");
}

void testColumnQueries(ReadReport &report)
{
    completeQueries(report);
    rootAndHiddenColumns(report);
    eligibilityHoles(report);
    singleEligibleCell(report);
}
