#include "tree_cache_lifetime.h"

#include <QApplication>
#include <QLibraryInfo>
#include <functional>
#ifdef Q_OS_UNIX
#include <dlfcn.h>
#endif

static void firstPendingRead(ReadReport &report, bool rectangle)
{
    LifetimeFixture test(report);
    const auto oldIds = test.prime();
    const auto id = test.cell("B/1");
    report.phase = "first cell query with pending hide layout";
    test.hideFirstChild();
    auto *iface = test.live(id, "B/1/c1");
    if (iface) {
        if (rectangle) {
            const QRect actual = iface->rect();
            test.live(id, "B/1/c1");
            QRect expected = test.fixture->view.visualRect(test.fixture->index("B/1", 1));
            expected.translate(test.fixture->view.viewport()->mapToGlobal(QPoint(0, 0)));
            report.check(!actual.isEmpty() && actual == expected,
                         "first rect query returns the current model rectangle");
        } else {
            auto *coordinates = iface->tableCellInterface();
            report.check(coordinates && coordinates->rowIndex() == 4,
                         "first rowIndex query executes pending layout");
            test.live(id, "B/1/c1");
        }
    }
    report.check(test.cell("B/1") == id, "immediate lookup keeps the surviving cell ID");
    report.phase = "queued reset retires the previous generation";
    drainLifetimeEvents();
    test.absent(oldIds);
    const auto fresh = test.cell("B/1");
    report.check(fresh && fresh != id, "post-reset lookup receives a fresh ID");
}

static void collapseIdentity(ReadReport &report)
{
    LifetimeFixture test(report);
    const auto oldIds = test.prime();
    const auto surviving = test.cell("B/1");
    const auto parked = test.cell("A/0");
    report.phase = "immediate collapse queries";
    test.collapseFirstParent();
    report.check(test.cell("B/1") == surviving, "collapse keeps immediate model-cell identity");
    test.parked(parked);
    test.live(surviving, "B/1/c1");
    report.phase = "deferred collapse reset";
    drainLifetimeEvents();
    test.absent(oldIds);
    report.check(test.cell("B/1") != surviving, "collapse reset starts a fresh generation");
}

static void parkedModelCleanup(ReadReport &report, bool reset)
{
    LifetimeFixture test(report);
    const auto oldIds = test.prime();
    const auto parked = test.cell("A/0");
    report.phase = "parked before model mutation";
    if (reset)
        test.collapseFirstParent();
    else
        test.hideFirstChild();
    test.parked(parked);
    report.phase = "model reset";
    if (reset) {
        test.fixture->model.clear();
        report.check(test.fixture->model.rowCount() == 0, "model reset removes every row");
    } else {
        report.phase = "model row removal";
        const bool removed = test.fixture->model.removeRow(0, test.fixture->index("A"));
        report.check(removed && !test.fixture->index("A/0").isValid(),
                     "the parked model row was removed");
    }
    drainLifetimeEvents();
    test.absent(oldIds);
}

static void parkedDestruction(ReadReport &report, bool collapse)
{
    LifetimeFixture test(report);
    const auto oldIds = test.prime();
    const auto parked = test.cell("A/0");
    report.phase = "parked before view destruction";
    if (collapse)
        test.collapseFirstParent();
    else
        test.hideFirstChild();
    test.parked(parked);
    test.fixture.reset();
    report.phase = "view destruction before queued work";
    test.absent(oldIds);
    test.absent({test.treeId});
    drainLifetimeEvents();
    test.absent(oldIds);
    test.absent({test.treeId});
}

static void externallyDeleted(ReadReport &report, bool header)
{
    LifetimeFixture test(report);
    const auto old = header ? test.header() : test.cell("B/1");
    report.phase = "explicit global child-interface deletion";
    QAccessible::deleteAccessibleInterface(old);
    test.absent({old});
    const auto fresh = header ? test.header() : test.cell("B/1");
    report.check(fresh && fresh != old, "missing global ID is reconstructed");
    report.check((header ? test.header() : test.cell("B/1")) == fresh,
                 "reconstructed ID is cached");
    test.fixture.reset();
    test.absent({old, fresh, test.treeId});
}

static void parentDeletedWithPendingCleanup(ReadReport &report)
{
    LifetimeFixture test(report);
    const auto oldIds = test.prime();
    report.phase = "structural reset queues retirement";
    const auto newRoot = test.fixture->index("B");
    test.fixture->view.setRootIndex(newRoot);
    report.check(test.fixture->view.rootIndex() == newRoot,
                 "root change is a real structural view mutation");
    for (const auto id : oldIds)
        report.check(QAccessible::accessibleInterface(id),
                     "structural notification defers retired child deletion", {{"id", double(id)}});
    const QList<QAccessible::Id> freshIds{test.cell("B/1"), test.header()};
    for (const auto id : freshIds)
        report.check(id && !oldIds.contains(id), "new generation does not reuse retired IDs");
    QAccessible::deleteAccessibleInterface(test.treeId);
    report.phase = "parent deletion owns pending retired IDs";
    test.absent(oldIds);
    test.absent(freshIds);
    test.absent({test.treeId});
    drainLifetimeEvents();
    report.phase = "queued work after parent deletion";
    test.absent(oldIds);
    test.absent(freshIds);
    test.absent({test.treeId});
    auto *replacement = QAccessible::queryAccessibleInterface(&test.fixture->view);
    report.check(replacement && QAccessible::uniqueId(replacement) != test.treeId,
                 "the still-live view can obtain a new tree interface");
    if (replacement) {
        test.treeId = QAccessible::uniqueId(replacement);
        test.cell("B/1");
    }
}

int main(int argc, char **argv)
{
    QApplication app(argc, argv);
    if (QApplication::platformName() != "offscreen") {
        readRecord("refused", {{"reason", "cache lifetime tests require the offscreen platform"}});
        return 2;
    }
    QAccessible::setActive(true);
    if (!QAccessible::isActive()) {
        readRecord("refused", {{"reason", "cache lifetime tests require active accessibility"}});
        return 2;
    }
    QJsonObject runtime{{"qt", qVersion()}, {"platform", QApplication::platformName()},
                        {"accessibility_active", QAccessible::isActive()},
                        {"qt_libraries_path", QLibraryInfo::path(QLibraryInfo::LibrariesPath)},
                        {"scope", "public Qt tree cache lifetime; not native Cocoa acceptance"}};
#ifdef Q_OS_UNIX
    Dl_info provider{};
    const bool foundProvider = dladdr(&QWidget::staticMetaObject, &provider);
    runtime.insert("qtwidgets_symbol", "QWidget::staticMetaObject");
    runtime.insert("qtwidgets_symbol_image", foundProvider && provider.dli_fname
                       ? QString::fromLocal8Bit(provider.dli_fname) : QString("unresolved"));
#endif
    readRecord("started", runtime);
    const QList<QPair<QString, std::function<void(ReadReport &)>>> cases = {
        {"first_row_index_pending_hide", [](auto &r) { firstPendingRead(r, false); }},
        {"first_rect_pending_hide", [](auto &r) { firstPendingRead(r, true); }},
        {"immediate_collapse_identity", collapseIdentity},
        {"parked_hidden_model_removal", [](auto &r) { parkedModelCleanup(r, false); }},
        {"parked_collapsed_model_reset", [](auto &r) { parkedModelCleanup(r, true); }},
        {"parked_hidden_view_destruction", [](auto &r) { parkedDestruction(r, false); }},
        {"parked_collapsed_view_destruction", [](auto &r) { parkedDestruction(r, true); }},
        {"externally_deleted_cell", [](auto &r) { externallyDeleted(r, false); }},
        {"externally_deleted_header", [](auto &r) { externallyDeleted(r, true); }},
        {"parent_deleted_with_pending_cleanup", parentDeletedWithPendingCleanup},
        {"live_model_replacement", checkModelReplacement},
        {"retained_header_root_width_shrink", [](auto &r) { checkRetainedHeader(r, true); }},
        {"retained_header_column_removal", [](auto &r) { checkRetainedHeader(r, false); }},
        {"foreign_children_shared_model", checkForeignTreeChildren},
    };
    int failed = 0;
    for (const auto &test : cases) {
        ReadReport report{test.first, "setup"};
        readRecord("case_started", {{"name", report.name}});
        test.second(report);
        if (!report.finish())
            ++failed;
    }
    readRecord("completed", {{"cases", cases.size()}, {"failed_cases", failed},
                             {"status", failed ? "failed" : "passed"}});
    return failed ? 1 : 0;
}
