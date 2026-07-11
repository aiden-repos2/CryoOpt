#include "tree_selection_fixture.h"

#include <QApplication>
#include <QLibraryInfo>
#include <functional>
#ifdef Q_OS_UNIX
#include <dlfcn.h>
#endif

int main(int argc, char **argv)
{
    QApplication app(argc, argv);
    if (QApplication::platformName() != "offscreen") {
        readRecord("refused", {{"reason", "selection action tests require the offscreen platform"}});
        return 2;
    }
    QAccessible::setActive(true);
    if (!QAccessible::isActive()) {
        readRecord("refused", {{"reason", "selection action tests require active accessibility"}});
        return 2;
    }
    QJsonObject runtime{{"qt", qVersion()}, {"platform", QApplication::platformName()},
                        {"accessibility_active", QAccessible::isActive()},
                        {"qt_libraries_path", QLibraryInfo::path(QLibraryInfo::LibrariesPath)},
                        {"scope", "public tree selection actions; independent model-path expectations"}};
#ifdef Q_OS_UNIX
    Dl_info provider{};
    const bool found = dladdr(&QWidget::staticMetaObject, &provider);
    runtime.insert("qtwidgets_symbol", "QWidget::staticMetaObject");
    runtime.insert("qtwidgets_symbol_image", found && provider.dli_fname
        ? QString::fromLocal8Bit(provider.dli_fname) : QString("unresolved"));
#endif
    readRecord("started", runtime);
    const QList<QPair<QString, SelectionMode>> modes = {
        {"none", QAbstractItemView::NoSelection}, {"single", QAbstractItemView::SingleSelection},
        {"multi", QAbstractItemView::MultiSelection}, {"extended", QAbstractItemView::ExtendedSelection},
        {"contiguous", QAbstractItemView::ContiguousSelection}};
    const QList<QPair<QString, SelectionBehavior>> behaviors = {
        {"items", QAbstractItemView::SelectItems}, {"rows", QAbstractItemView::SelectRows},
        {"columns", QAbstractItemView::SelectColumns}};
    using MatrixCase = std::function<void(ReadReport &, SelectionMode, SelectionBehavior)>;
    const QList<QPair<QString, MatrixCase>> matrix = {
        {"direct_rows", testSelectionRows}, {"direct_columns", testSelectionColumns},
        {"cell_select_unselect_toggle", testSelectionCells}, {"select_all_clear", testSelectAllAndClear}};
    int cases = 0, failed = 0;
    const auto run = [&](const QString &name, const std::function<void(ReadReport &)> &function) {
        ReadReport report{name, "setup"};
        readRecord("case_started", {{"name", name}});
        function(report);
        ++cases;
        if (!report.finish())
            ++failed;
    };
    for (const auto &mode : modes)
        for (const auto &behavior : behaviors)
            for (const auto &test : matrix)
                run(test.first + "/" + mode.first + "/" + behavior.first,
                    [&](ReadReport &report) { test.second(report, mode.second, behavior.second); });
    const QList<QPair<QString, std::function<void(ReadReport &)>>> additional = {
        {"contiguous_cross_parent_rows_cells", testContiguousRows},
        {"row_eligibility", testRowEligibility}, {"nested_root_rows", testNestedRootRows},
        {"contiguous_visual_columns", testContiguousColumns}, {"column_queries", testColumnQueries},
        {"select_all_eligibility", testSelectAllEligibility},
        {"refused_target_boundaries", testSelectionBoundaries},
        {"selection_callback_ownership_changes", testSelectionCallbacks}};
    for (const auto &test : additional)
        run(test.first, test.second);
    readRecord("completed", {{"cases", cases}, {"failed_cases", failed},
                             {"status", failed ? "failed" : "passed"}});
    return failed ? 1 : 0;
}
