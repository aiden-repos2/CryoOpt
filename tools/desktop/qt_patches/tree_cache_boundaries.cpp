#include "tree_cache_lifetime.h"

class ReplacementModel : public QStandardItemModel
{
public:
    mutable int foreignReads = 0;
    mutable int foreignChildQueries = 0;
    int foreignWrites = 0;

    QVariant data(const QModelIndex &index, int role = Qt::DisplayRole) const override
    {
        if (index.isValid() && index.model() != this) {
            ++foreignReads;
            return {};
        }
        return QStandardItemModel::data(index, role);
    }

    bool setData(const QModelIndex &index, const QVariant &value, int role = Qt::EditRole) override
    {
        if (index.isValid() && index.model() != this) {
            ++foreignWrites;
            return false;
        }
        return QStandardItemModel::setData(index, value, role);
    }

    bool hasChildren(const QModelIndex &parent = {}) const override
    {
        if (parent.isValid() && parent.model() != this) {
            ++foreignChildQueries;
            return false;
        }
        return QStandardItemModel::hasChildren(parent);
    }
};

static QAccessibleInterface *retained(ReadReport &report, QAccessible::Id id)
{
    auto *iface = QAccessible::accessibleInterface(id);
    report.check(id && iface, "retired interface remains allocated before queued cleanup",
                 {{"id", double(id)}});
    return iface;
}

void checkModelReplacement(ReadReport &report)
{
    ReplacementModel replacement;
    replacement.appendRow({new QStandardItem("replacement/c0"),
                           new QStandardItem("replacement/c1")});
    LifetimeFixture test(report);
    const auto oldIds = test.prime();
    const auto oldId = test.cell("B/1");
    report.phase = "distinct live replacement model before event processing";
    test.fixture->view.setModel(&replacement);
    report.check(test.fixture->index("B/1", 1).isValid()
                     && test.fixture->index("B/1", 1).data().toString() == "B/1/c1"
                     && test.fixture->view.model() == &replacement,
                 "old model and old index stay live after replacement");
    const auto checkOld = [&](const auto &check) {
        if (auto *iface = retained(report, oldId))
            check(iface);
    };
    checkOld([&](auto *iface) {
        report.check(!iface->isValid(), "old-model tree cell becomes invalid immediately");
    });
    checkOld([&](auto *iface) {
        report.check(iface->text(QAccessible::Name).isEmpty()
                         && iface->text(QAccessible::Description).isEmpty(),
                     "old-model text getters return no replacement data");
    });
    checkOld([&](auto *iface) {
        report.check(iface->rect().isEmpty(), "old-model rectangle is empty");
    });
    checkOld([&](auto *iface) {
        const auto state = iface->state();
        report.check(!state.selected && !state.focused && !state.selectable && !state.expandable,
                     "old-model state getter returns no interactive state");
    });
    checkOld([&](auto *iface) {
        auto *cell = iface->tableCellInterface();
        report.check(cell, "retired cell still exposes its cell interface");
        if (cell)
            report.check(cell->rowIndex() == -1 && cell->columnIndex() == -1 && !cell->isSelected(),
                         "old-model cell has no coordinates or selection");
    });
    checkOld([](auto *iface) { iface->setText(QAccessible::Name, "must-not-be-written"); });
    report.check(replacement.foreignReads == 0 && replacement.foreignWrites == 0
                     && replacement.foreignChildQueries == 0,
                 "replacement model never receives a foreign model index",
                 {{"foreign_reads", replacement.foreignReads},
                  {"foreign_writes", replacement.foreignWrites},
                  {"foreign_child_queries", replacement.foreignChildQueries}});
    report.check(test.fixture->index("B/1", 1).data().toString() == "B/1/c1"
                     && replacement.index(0, 1).data().toString() == "replacement/c1",
                 "invalid-cell setter changes neither model");
    drainLifetimeEvents();
    report.phase = "replacement after queued cleanup";
    test.absent(oldIds);
    auto *tree = QAccessible::accessibleInterface(test.treeId);
    auto *table = tree ? tree->tableInterface() : nullptr;
    auto *fresh = table ? table->cellAt(0, 1) : nullptr;
    const auto freshId = fresh ? QAccessible::uniqueId(fresh) : 0;
    report.check(freshId && !oldIds.contains(freshId), "replacement model receives a fresh cell ID");
    test.live(freshId, "replacement/c1");
}

void checkRetainedHeader(ReadReport &report, bool rootShrink)
{
    LifetimeFixture test(report);
    if (rootShrink) {
        test.fixture->model.itemFromIndex(test.fixture->index("A"))->setColumnCount(1);
        drainLifetimeEvents();
    }
    const auto oldId = test.header(1);
    report.check(test.fixture->model.columnCount() == 2,
                 "old header belongs to a two-column root");
    report.phase = "header after width shrink before queued cleanup";
    if (rootShrink) {
        const auto root = test.fixture->index("A");
        report.check(test.fixture->model.columnCount(root) == 1, "new root has one logical column");
        test.fixture->view.setRootIndex(root);
    } else {
        report.check(test.fixture->model.removeColumn(1), "top-level second column was removed");
    }
    report.check(test.fixture->model.columnCount(test.fixture->view.rootIndex()) == 1,
                 "current root has one logical column");
    auto *oldHeader = retained(report, oldId);
    auto *tree = QAccessible::accessibleInterface(test.treeId);
    report.check(tree, "parent tree remains registered");
    if (oldHeader && tree) {
        report.check(!oldHeader->isValid(), "out-of-range retired header is invalid");
        report.check(tree->indexOfChild(oldHeader) == -1,
                     "retired header cannot alias the first data-cell slot");
    }
    auto *first = tree ? tree->child(1) : nullptr;
    const auto firstId = first ? QAccessible::uniqueId(first) : 0;
    test.live(firstId, rootShrink ? "A/0/c0" : "A/c0");
    report.check(firstId && firstId != oldId, "child slot one now identifies a new data cell");
    drainLifetimeEvents();
    report.phase = "header retirement after queued cleanup";
    test.absent({oldId});
}

void checkForeignTreeChildren(ReadReport &report)
{
    LifetimeFixture test(report);
    QTreeView other;
    other.setModel(&test.fixture->model);
    other.setAnimated(false);
    other.setAutoScroll(false);
    other.expandAll();
    other.show();
    drainLifetimeEvents();
    auto *foreignTree = QAccessible::queryAccessibleInterface(&other);
    const auto foreignTreeId = foreignTree ? QAccessible::uniqueId(foreignTree) : 0;
    auto *foreignTable = foreignTree ? foreignTree->tableInterface() : nullptr;
    report.check(foreignTable && other.model() == test.fixture->view.model(),
                 "two separate accessible tree views share the same model");
    if (!foreignTable)
        return;
    auto *foreignCell = foreignTable->cellAt(1, 1);
    const auto foreignCellId = foreignCell ? QAccessible::uniqueId(foreignCell) : 0;
    auto *foreignHeader = foreignTree->child(1);
    const auto foreignHeaderId = foreignHeader ? QAccessible::uniqueId(foreignHeader) : 0;
    const QList<QAccessible::Id> ownIds{test.cell("A/0"), test.header(1)};
    const QList<QAccessible::Id> foreignIds{foreignCellId, foreignHeaderId};
    report.phase = "same model indexes do not imply the same view ownership";
    for (int item = 0; item < ownIds.size(); ++item) {
        const QString expected = item ? "header/1" : "A/0/c1";
        auto *own = test.live(ownIds[item], expected);
        auto *foreign = test.live(foreignIds[item], expected);
        auto *ownTree = QAccessible::accessibleInterface(test.treeId);
        foreignTree = QAccessible::accessibleInterface(foreignTreeId);
        report.check(ownIds[item] && foreignIds[item] && ownIds[item] != foreignIds[item],
                     "each view owns a distinct child interface ID");
        if (!own || !foreign || !ownTree || !foreignTree)
            continue;
        report.check(ownTree->indexOfChild(foreign) == -1
                         && foreignTree->indexOfChild(own) == -1,
                     "cell or header from the other tree is rejected");
        report.check(ownTree->indexOfChild(own) >= 0 && foreignTree->indexOfChild(foreign) >= 0,
                     "each tree still accepts its own child");
    }
}
