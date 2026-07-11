#include "tree_event_fixture.h"

#include <QApplication>
#include <QLibraryInfo>
#ifdef Q_OS_UNIX
#include <dlfcn.h>
#endif

int main(int argc, char **argv)
{
    QApplication app(argc, argv);
    if (QApplication::platformName() != "offscreen") {
        readRecord("refused", {{"reason", "tree event tests require the offscreen platform"}});
        return 2;
    }
    const auto arguments = app.arguments();
    QString selectedCase;
    if (arguments.size() == 3 && arguments[1] == "--case")
        selectedCase = arguments[2];
    else if (arguments.size() != 1) {
        readRecord("refused", {{"reason", "usage: test_tree_selection_events [--case NAME]"}});
        return 2;
    }
    QAccessible::setActive(true);
    if (!QAccessible::isActive()) {
        readRecord("refused", {{"reason", "tree event tests require active accessibility"}});
        return 2;
    }
    QJsonObject runtime{{"qt", qVersion()}, {"platform", QApplication::platformName()},
        {"accessibility_active", QAccessible::isActive()},
        {"qt_libraries_path", QLibraryInfo::path(QLibraryInfo::LibrariesPath)},
        {"scope", "offscreen Qt notifications; scoped public update handler; not native event delivery"}};
#ifdef Q_OS_UNIX
    Dl_info provider{};
    if (!dladdr(&QWidget::staticMetaObject, &provider) || !provider.dli_fname) {
        readRecord("refused", {{"reason", "actual QtWidgets runtime image could not be resolved"}});
        return 2;
    }
    runtime.insert("qtwidgets_symbol", "QWidget::staticMetaObject");
    runtime.insert("qtwidgets_symbol_image", QString::fromLocal8Bit(provider.dli_fname));
#endif
    readRecord("started", runtime);
    const QList<QPair<QString, std::function<void(ReadReport &)>>> tests = {
        {"single_nested_add_remove", testSingleTreeEvents},
        {"row_multi_parent_bulk", testBulkTreeEvents},
        {"collapsed_prefix", [](auto &report) { testParkedTreeEvents(report, 0); }},
        {"hidden_prefix", [](auto &report) { testParkedTreeEvents(report, 1); }},
        {"outside_root_prefix", [](auto &report) { testParkedTreeEvents(report, 2); }},
        {"moved_hidden_logical_columns", testColumnTreeEvents},
        {"replacement_selection_model_overlap", testOverlapTreeEvents},
        {"invalid_ineligible_noop_inactive", testSilentTreeEvents},
        {"bounded_range_and_single_cell_work", testSelectionEventLimits},
        {"observer_model_replacement", testSelectionEventObserverReplacement}};
    int cases = 0, failed = 0, checks = 0;
    for (const auto &test : tests) {
        if (!selectedCase.isEmpty() && test.first != selectedCase)
            continue;
        ReadReport report{test.first, "setup"};
        readRecord("case_started", {{"name", test.first}});
        test.second(report);
        ++cases;
        checks += report.checks;
        if (!report.finish())
            ++failed;
    }
    if (!cases) {
        readRecord("refused", {{"reason", "unknown case"}, {"case", selectedCase}});
        return 2;
    }
    readRecord("completed", {{"cases", cases}, {"checks", checks}, {"failed_cases", failed},
                             {"status", failed ? "failed" : "passed"}});
    return failed ? 1 : 0;
}
