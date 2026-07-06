#include "tree_read_fixture.h"

#include <QApplication>
#include <QHeaderView>
#include <QLibraryInfo>
#include <functional>
#ifdef Q_OS_UNIX
#include <dlfcn.h>
#endif

static void duplicateRows(ReadReport &report)
{
    TreeFixture fixture;
    fixture.select("A/0");
    fixture.select("B/0", 1);
    fixture.current("B/0", 1);
    report.check(fixture.view.selectionModel()->selectedIndexes().size() == 2,
                 "fixture selected distinct nested model cells");
    fixture.inspect(report, "expanded duplicate sibling rows");
}

static void fullRows(ReadReport &report)
{
    TreeFixture fixture(3);
    fixture.select("A/1", 0, true);
    fixture.select("B/1", 0, true);
    fixture.current("B/1", 2);
    report.check(fixture.view.selectionModel()->selectedIndexes().size() == 6,
                 "fixture selected two complete three-column rows");
    fixture.inspect(report, "full rows across different parents");
}

static void hiddenHeadersAndColumns(ReadReport &report)
{
    TreeFixture fixture(3);
    fixture.select("B/0", 1);
    fixture.current("B/0", 1);
    fixture.inspect(report, "header shown");
    fixture.view.setHeaderHidden(true);
    fixture.inspect(report, "header hidden retains child slots");
    fixture.view.setColumnHidden(1, true);
    fixture.inspect(report, "hidden logical column remains represented");
    fixture.view.setHeaderHidden(false);
    fixture.view.setColumnHidden(1, false);
    fixture.inspect(report, "header and column restored");
}

static void differentRootColumns(ReadReport &report)
{
    TreeFixture fixture(3);
    auto *parent = fixture.model.itemFromIndex(fixture.index("A"));
    parent->setColumnCount(2);
    fixture.view.setRootIndex(fixture.index("A"));
    fixture.select("A/1", 1);
    fixture.current("A/1", 1);
    report.check(fixture.model.columnCount() == 3
                     && fixture.model.columnCount(fixture.view.rootIndex()) == 2,
                 "fixture has different top-level and root column counts");
    fixture.inspect(report, "non-default root with two columns");
}

static void collapsedAndHidden(ReadReport &report)
{
    TreeFixture fixture;
    fixture.select("A/0", 0, true);
    fixture.select("B/1", 0, true);
    fixture.current("A/0", 1);
    fixture.inspect(report, "selected descendants expanded");
    fixture.view.collapse(fixture.index("A"));
    fixture.current("A/0", 1);
    fixture.settle();
    report.phase = "collapsed selected and current descendant omitted";
    report.check(!fixture.view.isExpanded(fixture.index("A"))
                     && fixture.visibleRows().size() == 4,
                 "fixture ancestor stays collapsed with four represented rows");
    report.check(fixture.view.currentIndex() == fixture.index("A/0", 1),
                 "fixture current remains the collapsed descendant");
    report.check(fixture.view.selectionModel()->selectedIndexes().size() == 4
                     && fixture.view.selectionModel()->isRowSelected(0, fixture.index("A"))
                     && fixture.view.selectionModel()->isRowSelected(1, fixture.index("B")),
                 "fixture preserves both complete hidden and visible model rows");
    fixture.inspect(report, "collapsed selected and current descendant omitted");
    report.check(!fixture.view.isExpanded(fixture.index("A")),
                 "read queries do not re-expand the collapsed ancestor");
    fixture.view.expand(fixture.index("A"));
    fixture.inspect(report, "expanded descendant restored");
    fixture.view.setRowHidden(0, fixture.index("A"), true);
    fixture.current("A/0", 1);
    fixture.settle();
    report.phase = "hidden selected and current row omitted";
    report.check(fixture.view.isRowHidden(0, fixture.index("A"))
                     && fixture.visibleRows().size() == 5,
                 "fixture hidden row leaves five represented rows");
    report.check(fixture.view.currentIndex() == fixture.index("A/0", 1)
                     && fixture.view.selectionModel()->selectedIndexes().size() == 4
                     && fixture.view.selectionModel()->isRowSelected(0, fixture.index("A"))
                     && fixture.view.selectionModel()->isRowSelected(1, fixture.index("B")),
                 "fixture hidden current and both complete selected model rows remain");
    fixture.inspect(report, "hidden selected and current row omitted");
    fixture.view.setRowHidden(0, fixture.index("A"), false);
    fixture.inspect(report, "shown row restored");
}

static void outsideRoot(ReadReport &report)
{
    TreeFixture fixture;
    fixture.select("A/0", 0, true);
    fixture.select("B/0", 0, true);
    fixture.view.setRootIndex(fixture.index("A"));
    fixture.current("B/0", 1);
    fixture.settle();
    report.check(fixture.view.selectionModel()->selectedIndexes().size() == 4
                     && fixture.view.selectionModel()->isRowSelected(0, fixture.index("A"))
                     && fixture.view.selectionModel()->isRowSelected(0, fixture.index("B")),
                 "fixture retains complete inside-root and outside-root selected rows");
    report.check(fixture.view.currentIndex() == fixture.index("B/0", 1)
                     && fixture.visibleRows().size() == 2,
                 "fixture retains outside-root current with two represented rows");
    fixture.inspect(report, "outside-root current and selections omitted");
    fixture.view.setRootIndex({});
    fixture.view.expandAll();
    fixture.inspect(report, "top-level root restored");
}

static void offscreenRows(ReadReport &report)
{
    TreeFixture fixture;
    fixture.view.resize(700, 90);
    fixture.select("B/1", 1);
    fixture.current("B/1", 1);
    fixture.view.scrollToTop();
    fixture.inspect(report, "scrolled-off rows remain represented");
    fixture.view.scrollToBottom();
    fixture.inspect(report, "scroll position does not change coordinates");
}

static void structuralChanges(ReadReport &report)
{
    TreeFixture fixture;
    fixture.select("B/1", 1);
    fixture.current("B/1", 1);
    fixture.inspect(report, "before structural changes");
    auto *parent = fixture.model.itemFromIndex(fixture.index("A"));
    fixture.append(parent, "A/new", 2);
    fixture.inspect(report, "after insertion");
    fixture.model.removeRow(0, fixture.index("A"));
    fixture.inspect(report, "after removal");
    fixture.model.sort(0, Qt::DescendingOrder);
    fixture.inspect(report, "after sorting");
}

static void emptyModel(ReadReport &report)
{
    TreeFixture fixture;
    fixture.model.removeRows(0, fixture.model.rowCount());
    fixture.inspect(report, "empty model with header columns");
    fixture.model.setColumnCount(0);
    fixture.inspect(report, "zero-column model");
}

static void noModel(ReadReport &report)
{
    QTreeView view;
    view.show();
    QCoreApplication::processEvents();
    auto *accessible = QAccessible::queryAccessibleInterface(&view);
    auto *table = accessible ? accessible->tableInterface() : nullptr;
    report.check(accessible && table, "unassigned model still exposes tree table");
    if (!accessible || !table)
        return;
    report.check(table->rowCount() == 0 && table->columnCount() == 0,
                 "unassigned model has zero dimensions");
    report.check(table->selectedCells().isEmpty() && table->selectedCellCount() == 0,
                 "unassigned model has no selected cells");
    report.check(table->selectedRows().isEmpty() && table->selectedRowCount() == 0,
                 "unassigned model has no selected rows");
    report.check(accessible->focusChild() == nullptr && accessible->child(0) == nullptr,
                 "unassigned model has no focused or indexed cell");
    report.check(table->cellAt(0, 0) == nullptr, "unassigned model rejects cell coordinates");
}

int main(int argc, char **argv)
{
    QApplication app(argc, argv);
    if (QApplication::platformName() != "offscreen") {
        readRecord("refused", {{"reason", "read mapping tests require the offscreen platform"}});
        return 2;
    }
    QAccessible::setActive(true);
    QJsonObject runtime{{"qt", qVersion()}, {"platform", QApplication::platformName()},
                        {"accessibility_active", QAccessible::isActive()},
                        {"qt_libraries_path", QLibraryInfo::path(QLibraryInfo::LibrariesPath)},
                        {"scope", "read mapping only; no accessibility selection actions"}};
#ifdef Q_OS_UNIX
    Dl_info provider{};
    const bool foundProvider = dladdr(&QWidget::staticMetaObject, &provider);
    runtime.insert("qtwidgets_symbol", "QWidget::staticMetaObject");
    runtime.insert("qtwidgets_symbol_image", foundProvider && provider.dli_fname
                       ? QString::fromLocal8Bit(provider.dli_fname) : QString("unresolved"));
#endif
    readRecord("started", runtime);
    const QList<QPair<QString, std::function<void(ReadReport &)>>> cases = {
        {"expanded_duplicate_sibling_rows", duplicateRows},
        {"multicolumn_full_rows", fullRows},
        {"hidden_headers_and_logical_columns", hiddenHeadersAndColumns},
        {"different_root_column_count", differentRootColumns},
        {"collapsed_and_hidden_descendants", collapsedAndHidden},
        {"outside_root_filtering", outsideRoot},
        {"offscreen_rows", offscreenRows},
        {"structural_changes", structuralChanges},
        {"empty_models", emptyModel},
        {"unassigned_model", noModel},
    };
    int failed = 0;
    for (const auto &test : cases) {
        ReadReport report{test.first};
        readRecord("case_started", {{"name", test.first}});
        test.second(report);
        if (!report.finish())
            ++failed;
    }
    readRecord("completed", {{"cases", cases.size()}, {"failed_cases", failed},
                             {"status", failed ? "failed" : "passed"}});
    return failed ? 1 : 0;
}
