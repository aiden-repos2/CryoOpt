#include "tree_event_fixture.h"

#include <QHeaderView>

static ExpectedTreeEvent within()
{
    return {QAccessible::SelectionWithin, -1, QAccessible::Tree, "event-tree"};
}

static ExpectedTreeEvent cellEvent(QAccessible::Event type, int child, const QString &token)
{
    return {type, child, QAccessible::TreeItem, token};
}

static QStringList rowTokens(const QStringList &paths, const QList<int> &columns)
{
    QStringList tokens;
    for (const auto &path : paths)
        for (int column : columns)
            tokens.append(path + QString("/c%1").arg(column));
    return tokens;
}

void testSingleTreeEvents(ReadReport &report)
{
    EventFixture test(report);
    for (const auto &target : QList<QPair<QString, int>>{{"B/0/c1", 16}, {"B/1/c2", 20}}) {
        report.phase = "single nested add: " + target.first;
        test.change(test.ranges({target.first}), QItemSelectionModel::Select, {target.first},
                    {cellEvent(QAccessible::SelectionAdd, target.second, target.first)});
        report.phase = "single nested remove: " + target.first;
        test.change(test.ranges({target.first}), QItemSelectionModel::Deselect, {},
                    {cellEvent(QAccessible::SelectionRemove, target.second, target.first)});
    }
}

void testBulkTreeEvents(ReadReport &report)
{
    EventFixture test(report);
    report.phase = "whole nested row add";
    test.change(test.ranges({"A/1/c1"}), QItemSelectionModel::Select | QItemSelectionModel::Rows,
                {"A/1/c0", "A/1/c1", "A/1/c2"}, {within()});
    report.phase = "whole nested row remove";
    test.change(test.ranges({"A/1/c1"}), QItemSelectionModel::Deselect | QItemSelectionModel::Rows,
                {}, {within()});
    QItemSelection multipleParents;
    multipleParents.select(test.fixture.index("A/0", 1), test.fixture.index("A/1", 2));
    multipleParents.select(test.fixture.index("B/0", 1), test.fixture.index("B/1", 2));
    report.phase = "two true sibling ranges under separate parents";
    test.change(multipleParents, QItemSelectionModel::Select,
                rowTokens({"A/0", "A/1", "B/0", "B/1"}, {1, 2}), {within()});
    report.phase = "simultaneous additions and removals coalesce";
    test.change(test.ranges({"B/c0"}), QItemSelectionModel::ClearAndSelect, {"B/c0"}, {within()});
    report.phase = "one remaining selected cell removes individually";
    test.change({}, QItemSelectionModel::Clear, {},
                {cellEvent(QAccessible::SelectionRemove, 12, "B/c0")});
    test.seed({"B/0/c1"});
    auto *disabled = test.fixture.model.itemFromIndex(test.fixture.index("A/1", 1));
    disabled->setFlags(disabled->flags() & ~Qt::ItemIsEnabled);
    QItemSelection partlyEligible;
    partlyEligible.select(test.fixture.index("A/0", 1), test.fixture.index("A/1", 1));
    report.phase = "true two-row range with one eligible addition preserves unrelated selection";
    test.change(partlyEligible, QItemSelectionModel::Select, {"A/0/c1", "B/0/c1"},
                {cellEvent(QAccessible::SelectionAdd, 7, "A/0/c1")});
    report.phase = "true two-row range with one eligible removal preserves unrelated selection";
    test.change(partlyEligible, QItemSelectionModel::Deselect, {"B/0/c1"},
                {cellEvent(QAccessible::SelectionRemove, 7, "A/0/c1")});
}

void testParkedTreeEvents(ReadReport &report, int mode)
{
    EventFixture test(report);
    if (mode == 0)
        test.fixture.view.collapse(test.fixture.index("A"));
    else if (mode == 1)
        test.fixture.view.setRowHidden(0, {}, true);
    else
        test.fixture.view.setRootIndex(test.fixture.index("B"));
    test.fixture.settle();
    const int child = mode == 0 ? 14 : mode == 1 ? 11 : 8;
    const QStringList prefixAndVisible{"A/0/c1", "B/1/c2"};
    report.phase = "parked prefix does not hide a later represented addition";
    test.change(test.ranges(prefixAndVisible), QItemSelectionModel::Select, prefixAndVisible,
                {cellEvent(QAccessible::SelectionAdd, child, "B/1/c2")});
    report.phase = "parked prefix does not hide a later represented removal";
    test.change(test.ranges(prefixAndVisible), QItemSelectionModel::Deselect, {},
                {cellEvent(QAccessible::SelectionRemove, child, "B/1/c2")});
    report.phase = "entirely parked addition and removal are silent";
    test.change(test.ranges({"A/0/c1"}), QItemSelectionModel::Select, {"A/0/c1"}, {});
    test.change(test.ranges({"A/0/c1"}), QItemSelectionModel::Deselect, {}, {});
    report.phase = "parked prefix before two represented deltas coalesces";
    const QStringList mixed{"A/0/c1", "B/0/c0", "B/1/c2"};
    test.change(test.ranges(mixed), QItemSelectionModel::Select, mixed, {within()});
    test.change(test.ranges(mixed), QItemSelectionModel::Deselect, {}, {within()});
}

void testColumnTreeEvents(ReadReport &report)
{
    EventFixture test(report);
    test.fixture.view.header()->moveSection(2, 0);
    test.fixture.view.setColumnHidden(0, true);
    test.fixture.settle();
    report.phase = "hidden column uses its logical coordinate after a visual move";
    test.change(test.ranges({"A/1/c0"}), QItemSelectionModel::Select, {"A/1/c0"},
                {cellEvent(QAccessible::SelectionAdd, 9, "A/1/c0")});
    test.change(test.ranges({"A/1/c0"}), QItemSelectionModel::Deselect, {},
                {cellEvent(QAccessible::SelectionRemove, 9, "A/1/c0")});
    report.phase = "visually leading column retains logical column two";
    test.change(test.ranges({"B/0/c2"}), QItemSelectionModel::Select, {"B/0/c2"},
                {cellEvent(QAccessible::SelectionAdd, 17, "B/0/c2")});
    report.phase = "hidden and visible logical column changes coalesce";
    test.change(test.ranges({"A/1/c0", "B/1/c1"}), QItemSelectionModel::Select,
                {"A/1/c0", "B/0/c2", "B/1/c1"}, {within()});
}

void testOverlapTreeEvents(ReadReport &report)
{
    EventFixture test(report);
    test.fixture.view.clearFocus();
    const auto replace = [&](const QStringList &before, const QStringList &after,
                             const QList<ExpectedTreeEvent> &expected) {
        test.seed(before);
        auto *original = test.fixture.view.selectionModel();
        QItemSelectionModel replacement(&test.fixture.model);
        replacement.setCurrentIndex(test.fixture.index("B/1", 2), QItemSelectionModel::NoUpdate);
        replacement.select(test.ranges(after), QItemSelectionModel::Select);
        const auto viewState = test.viewState();
        {
            EventCapture capture(test.fixture.view);
            test.fixture.view.setSelectionModel(&replacement);
            expectTreeEvents(report, capture, expected);
            expectEventSelection(report, test.fixture.view, after, "B/1/c2");
            report.check(test.viewState() == viewState, "selection-model replacement preserves view layout state");
        }
        test.fixture.view.setSelectionModel(original);
    };
    report.phase = "identical replacement selections contain no net delta";
    replace({"A/0/c0", "B/0/c1"}, {"A/0/c0", "B/0/c1"}, {});
    report.phase = "overlap with one new cell emits only its addition";
    replace({"A/0/c0"}, {"A/0/c0", "B/0/c1"},
            {cellEvent(QAccessible::SelectionAdd, 16, "B/0/c1")});
    report.phase = "overlap with one missing cell emits only its removal";
    replace({"A/0/c0", "B/0/c1"}, {"A/0/c0"},
            {cellEvent(QAccessible::SelectionRemove, 16, "B/0/c1")});
    report.phase = "overlap with different added and removed cells coalesces";
    replace({"A/0/c0", "A/1/c2"}, {"A/0/c0", "B/0/c1"}, {within()});
}

void testSilentTreeEvents(ReadReport &report)
{
    EventFixture test(report);
    report.phase = "empty and no-update model requests remain silent";
    test.change({}, QItemSelectionModel::Select, {}, {});
    test.change(test.ranges({"A/c0"}), QItemSelectionModel::NoUpdate, {}, {});
    test.seed({"B/0/c1"});
    report.phase = "already-selected and already-unselected requests remain silent";
    test.change(test.ranges({"B/0/c1"}), QItemSelectionModel::Select, {"B/0/c1"}, {});
    test.change(test.ranges({"A/0/c0"}), QItemSelectionModel::Deselect, {"B/0/c1"}, {});
    report.phase = "invalid accessible actions do not notify";
    {
        EventCapture capture(test.fixture.view);
        auto *tree = QAccessible::queryAccessibleInterface(&test.fixture.view);
        report.check(!tree->tableInterface()->selectRow(-1)
                         && !tree->tableInterface()->selectColumn(3)
                         && !tree->selectionInterface()->select(nullptr), "invalid actions refuse unchanged");
        expectTreeEvents(report, capture, {});
        expectEventSelection(report, test.fixture.view, {"B/0/c1"}, "B/1/c2");
    }
    test.seed({});
    for (auto flag : {Qt::ItemIsEnabled, Qt::ItemIsSelectable}) {
        auto *item = test.fixture.model.itemFromIndex(test.fixture.index("A/0", 1));
        const auto flags = item->flags();
        item->setFlags(flags & ~flag);
        report.phase = "ineligible prefix before one eligible cell";
        test.change(test.ranges({"A/0/c1", "B/0/c2"}), QItemSelectionModel::Select, {"B/0/c2"},
                    {cellEvent(QAccessible::SelectionAdd, 17, "B/0/c2")});
        test.change({}, QItemSelectionModel::Clear, {},
                    {cellEvent(QAccessible::SelectionRemove, 17, "B/0/c2")});
        report.phase = "entirely ineligible selection ranges are silent";
        test.change(test.ranges({"A/0/c1"}), QItemSelectionModel::Select, {}, {});
        test.change({}, QItemSelectionModel::Clear, {}, {});
        item->setFlags(flags);
    }
    report.phase = "inactive accessibility does not emit even a real selection delta";
    QAccessible::setActive(false);
    report.check(!QAccessible::isActive(), "inactive gate is actually disabled during capture");
    test.change(test.ranges({"B/0/c1"}), QItemSelectionModel::Select, {"B/0/c1"}, {});
    QAccessible::setActive(true);
    report.check(QAccessible::isActive(), "accessibility restored after inactive capture");
    test.seed({});
    report.phase = "programmatic deltas still notify in a disabled NoSelection view";
    test.fixture.view.setEnabled(false);
    test.fixture.view.setSelectionMode(QAbstractItemView::NoSelection);
    test.change(test.ranges({"B/0/c1"}), QItemSelectionModel::Select, {"B/0/c1"},
                {cellEvent(QAccessible::SelectionAdd, 16, "B/0/c1")});
    test.change({}, QItemSelectionModel::Clear, {},
                {cellEvent(QAccessible::SelectionRemove, 16, "B/0/c1")});
}
