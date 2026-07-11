#include "tree_selection_fixture.h"

#include <QPointer>
#include <memory>

static void changedOwner(ReadReport &report, int action, bool deleteView)
{
    ActionFixture test(report);
    QStandardItemModel replacement(1, 3);
    for (int column = 0; column < 3; ++column)
        replacement.setData(replacement.index(0, column), QString("replacement/c%1").arg(column));
    // The signal emitter survives view deletion, isolating the accessible action's lifetime checks.
    QItemSelectionModel ownedSelection(&test.fixture.model);
    auto view = std::make_unique<QTreeView>();
    view->setModel(&test.fixture.model);
    view->setSelectionModel(&ownedSelection);
    view->setSelectionMode(QAbstractItemView::ExtendedSelection);
    view->setSelectionBehavior(QAbstractItemView::SelectItems);
    view->setAnimated(false);
    view->setAutoScroll(false);
    view->expandAll();
    view->show();
    selectionDrain();
    const auto modelTarget = test.fixture.index("B/1", 1);
    if (action == 1 || action == 3 || action == 5)
        ownedSelection.select(modelTarget, QItemSelectionModel::Select | QItemSelectionModel::Rows);
    QStringList seeded;
    for (const auto &index : ownedSelection.selectedIndexes())
        seeded.append(index.data().toString());
    seeded.sort();
    const QStringList expectedSeed = action == 1 || action == 3 || action == 5
        ? QStringList{"B/1/c0", "B/1/c1", "B/1/c2"} : QStringList{};
    report.check(seeded == expectedSeed, "callback action begins from an exact non-idempotent model selection");
    auto *parent = QAccessible::queryAccessibleInterface(view.get());
    auto *table = parent ? parent->tableInterface() : nullptr;
    auto *selection = parent ? parent->selectionInterface() : nullptr;
    auto *target = table ? table->cellAt(5, 1) : nullptr;
    report.check(parent && table && selection && target && target->isValid()
                     && target->text(QAccessible::Name) == "B/1/c1",
                 "callback fixture exposes the expected nested action target");
    if (!parent || !table || !selection || !target)
        return;
    const auto parentId = QAccessible::uniqueId(parent);
    const auto targetId = QAccessible::uniqueId(target);
    QPointer<QTreeView> guardedView(view.get());
    int callbacks = 0;
    const auto connection = QObject::connect(&ownedSelection, &QItemSelectionModel::selectionChanged,
        &replacement, [&](const QItemSelection &, const QItemSelection &) {
            if (callbacks)
                return;
            ++callbacks;
            if (deleteView)
                view.reset();
            else
                view->setModel(&replacement);
        }, Qt::DirectConnection);
    report.phase = QString(deleteView ? "view deletion" : "model replacement")
        + QString(" inside action %1 selection callback").arg(action);
    const bool result = action == 0 ? selection->select(target)
        : action == 1 ? selection->unselect(target)
        : action == 2 ? table->selectRow(5)
        : action == 3 ? table->unselectRow(5)
        : action == 4 ? selection->selectAll() : selection->clear();
    // No saved accessible pointer is used after the callback can replace its owner.
    QObject::disconnect(connection);
    test.result(result, false, "selection callback changed the action owner");
    report.check(callbacks == 1, "the ownership-changing selection callback actually ran once");
    if (deleteView) {
        report.check(!guardedView && !view, "callback destroyed only the independently owned view");
        report.check(!QAccessible::accessibleInterface(parentId)
                         && !QAccessible::accessibleInterface(targetId),
                     "deleted callback view releases its saved accessible IDs");
    } else {
        report.check(guardedView && view->model() == &replacement,
                     "callback installed the replacement model");
        report.check(view->selectionModel()->model() == &replacement
                         && view->selectionModel()->selectedIndexes().isEmpty(),
                     "action does not select old indexes in the replacement model");
        for (int column = 0; column < 3; ++column)
            report.check(replacement.index(0, column).data().toString() == QString("replacement/c%1").arg(column),
                         "callback replacement data remains unchanged");
        if (auto *retired = QAccessible::accessibleInterface(targetId))
            report.check(!retired->isValid(), "old-model action target is invalid before deferred cleanup");
        selectionDrain();
        report.check(!QAccessible::accessibleInterface(targetId), "queued cleanup removes the old-model target ID");
        auto *current = QAccessible::accessibleInterface(parentId);
        report.check(current && current->isValid(), "replacement view retains a live tree interface");
        view.reset();
    }
    selectionDrain();
    report.check(!QAccessible::accessibleInterface(parentId)
                     && !QAccessible::accessibleInterface(targetId),
                 "callback fixture teardown leaves neither saved interface registered");
}

static void reselectedIneligibleDuringClear(ReadReport &report, Qt::ItemFlag removedFlag)
{
    ActionFixture test(report);
    test.configure(QAbstractItemView::ExtendedSelection, QAbstractItemView::SelectItems);
    test.seed({"A/1/c0"});
    const auto target = test.fixture.index("B/1", 1);
    auto *item = test.fixture.model.itemFromIndex(target);
    const auto originalFlags = item->flags();
    item->setFlags(originalFlags & ~removedFlag);
    auto *model = test.fixture.view.selectionModel();
    int callbacks = 0;
    const auto connection = QObject::connect(model, &QItemSelectionModel::selectionChanged,
        &test.fixture.view, [&](const QItemSelection &, const QItemSelection &) {
            if (callbacks)
                return;
            ++callbacks;
            model->select(target, QItemSelectionModel::Select);
        }, Qt::DirectConnection);
    report.phase = removedFlag == Qt::ItemIsEnabled
        ? "clear callback reselects a disabled cell" : "clear callback reselects an unselectable cell";
    const bool result = test.selection()->clear();
    QObject::disconnect(connection);
    test.result(result, false, "clear detects a callback-restored selection range");
    report.check(callbacks == 1, "the ineligible-cell reselect callback ran once");
    report.check(!model->selection().isEmpty(), "a stored selection range survives despite ineligibility");
    test.expect({}, "ineligible stored selection is absent from selectedIndexes");
    item->setFlags(originalFlags);
    test.expect({"B/1/c1"}, "restoring eligibility reveals exactly the callback-reselected cell");
}

void testSelectionCallbacks(ReadReport &report)
{
    for (bool deleteView : {false, true})
        for (int action = 0; action < 6; ++action)
            changedOwner(report, action, deleteView);
    for (auto removedFlag : {Qt::ItemIsEnabled, Qt::ItemIsSelectable})
        reselectedIneligibleDuringClear(report, removedFlag);
}
