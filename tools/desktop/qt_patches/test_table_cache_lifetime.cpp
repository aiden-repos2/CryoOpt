#include "table_cache_fixture.h"

#include <QApplication>
#include <QComboBox>
#include <QLibraryInfo>
#include <dlfcn.h>
#include <functional>
#include <memory>

void testTableCacheBounds(ReadReport &);
void testTableCacheCorner(ReadReport &);
void testTableCacheDestructionReentry(ReadReport &);

static void comboCase(ReadReport &report, const QString &operation)
{
    auto combo = std::make_unique<QComboBox>();
    combo->addItems({"A", "B", "C"});
    combo->setCurrentIndex(1);
    auto *view = combo->view();
    view->setCurrentIndex(view->model()->index(1, 0));
    CacheView cache(report, *view);
    cache.snapshot("initial");
    const auto deleted = cache.discard(cache.cell(0));
    const auto survivor = cache.remember(cache.cell(1));
    report.phase = operation;
    if (operation == "read") {
        const auto fresh = cache.remember(cache.cell(0));
        cacheRequire(report, fresh != deleted, "fresh read reconstructs a deleted child ID");
    } else if (operation == "clear") {
        for (int iteration = 0; iteration < 3; ++iteration) {
            const auto old = cache.children;
            combo->clear();
            cacheRequire(report, combo->count() == 0 && combo->currentIndex() == -1
                             && combo->currentText().isEmpty() && !view->currentIndex().isValid(),
                         "clear removes all items and current state");
            cache.snapshot("cleared");
            cacheDrain();
            for (const auto id : old)
                cache.missing(id);
            const QString token = QString("replacement/%1").arg(iteration);
            combo->addItems({token, token + "/next"});
            combo->setCurrentIndex(0);
            view->setCurrentIndex(view->model()->index(0, 0));
            cache.snapshot("refilled");
            cacheRequire(report, combo->currentText() == token, "refill exposes current generation");
            cache.discard(cache.cell(1));
        }
    } else {
        if (operation == "insert")
            combo->insertItem(0, "inserted");
        else
            combo->removeItem(0);
        cacheRequire(report, combo->currentText() == "B"
                         && view->currentIndex().data().toString() == "B",
                     "row mutation preserves the actual current item");
        cacheRequire(report, cache.live(survivor)->text(QAccessible::Name) == "B",
                     "row mutation keeps surviving model identity");
    }
    cache.missing(deleted);
    cache.snapshot("after operation");
    cacheDrain();
    cache.snapshot("after queued events");
    combo.reset();
    cache.destroyed();
}

static void tableCase(ReadReport &report, const QString &operation)
{
    QStandardItemModel model;
    fillTable(model, "original");
    auto view = std::make_unique<QTableView>();
    view->setModel(&model);
    view->setSelectionBehavior(QAbstractItemView::SelectItems);
    view->setCurrentIndex(model.index(2, 2));
    CacheView cache(report, *view);
    cache.snapshot("initial");
    const auto survivor = cache.remember(cache.cell(2, 2));
    const auto oldCell = cache.discard(cache.cell(0, 0));
    report.phase = operation;
    if (operation == "read") {
        cacheRequire(report, cache.remember(cache.cell(0, 0)) != oldCell,
                     "table read reconstructs a deleted cell");
        for (const auto point : {QPair<int, int>{-1, 0}, {0, -1}, {-1, -1}}) {
            const auto oldHeader = cache.discard(cache.cell(point.first, point.second));
            cacheRequire(report, cache.remember(cache.cell(point.first, point.second)) != oldHeader,
                         "table read reconstructs deleted header or corner");
        }
    } else if (operation == "reset") {
        for (int iteration = 0; iteration < 3; ++iteration) {
            cache.discard(cache.cell(-1, 0));
            const auto old = cache.children;
            model.clear();
            cacheRequire(report, model.rowCount() == 0 && model.columnCount() == 0
                             && !view->currentIndex().isValid(), "model reset empties dimensions and current");
            cacheDrain();
            for (const auto id : old)
                cache.missing(id);
            fillTable(model, QString("reset/%1").arg(iteration));
            view->setCurrentIndex(model.index(2, 2));
            cache.snapshot("reset refill");
            cacheRequire(report, view->currentIndex().data().toString()
                             == QString("reset/%1/2/2").arg(iteration),
                         "reset current value uses the new generation");
            cache.discard(cache.cell(0, 0));
        }
    } else {
        const bool rows = operation.startsWith("rows");
        const bool insert = operation.endsWith("insert");
        const auto crossHeader = cache.remember(rows ? cache.cell(-1, 2) : cache.cell(2, -1));
        const auto movingHeader = cache.remember(rows ? cache.cell(2, -1) : cache.cell(-1, 2));
        const auto deletedHeader = cache.discard(rows ? cache.cell(0, -1) : cache.cell(-1, 0));
        cacheRequire(report, rows ? (insert ? model.insertRow(0) : model.removeRow(0))
                                  : (insert ? model.insertColumn(0) : model.removeColumn(0)),
                     "requested row or column mutation succeeds");
        if (insert) {
            model.setHeaderData(0, rows ? Qt::Vertical : Qt::Horizontal, "inserted/header");
            for (int index = 0; index < (rows ? model.columnCount() : model.rowCount()); ++index)
                model.setData(model.index(rows ? 0 : index, rows ? index : 0),
                              QString("inserted/%1").arg(index));
        }
        const int shifted = insert ? 3 : 1;
        cacheRequire(report, cache.cell(rows ? -1 : 2, rows ? 2 : -1) == cache.live(crossHeader),
                     "opposite-axis header remains cached under the same ID");
        cacheRequire(report, cache.cell(rows ? shifted : -1, rows ? -1 : shifted)
                             == cache.live(movingHeader), "same-axis header follows its shifted index");
        cacheRequire(report, cache.live(crossHeader)->text(QAccessible::Name)
                             == (rows ? "original/H2" : "original/V2"),
                     "opposite-axis header retains the exact model token");
        cacheRequire(report, cache.cell(rows ? shifted : 2, rows ? 2 : shifted)
                             == cache.live(survivor), "surviving cell keeps its persistent model identity");
        cacheRequire(report, view->currentIndex().data().toString() == "original/2/2",
                     "current cell value survives row or column mutation");
        cache.missing(deletedHeader);
    }
    cache.missing(oldCell);
    cache.snapshot("after operation");
    cacheDrain();
    cache.snapshot("after queued events");
    view.reset();
    cache.destroyed();
}

int main(int argc, char **argv)
{
    QApplication app(argc, argv);
    if (QApplication::platformName() != "offscreen") {
        readRecord("refused", {{"reason", "table cache regression requires offscreen"}});
        return 2;
    }
    QAccessible::setActive(true);
    if (!QAccessible::isActive()) {
        readRecord("refused", {{"reason", "accessibility must remain active"}});
        return 2;
    }
    QJsonObject runtime{{"qt", qVersion()}, {"platform", QApplication::platformName()},
                        {"accessibility_active", QAccessible::isActive()},
                        {"qt_libraries_path", QLibraryInfo::path(QLibraryInfo::LibrariesPath)},
                        {"scope", "public Qt external-ID deletion; not native Cocoa lifetime proof"}};
    for (const auto &entry : {qMakePair("qtcore_image", &QObject::staticMetaObject),
                              qMakePair("qtgui_image", &QGuiApplication::staticMetaObject),
                              qMakePair("qtwidgets_image", &QWidget::staticMetaObject)}) {
        Dl_info provider{};
        if (!dladdr(entry.second, &provider) || !provider.dli_fname)
            return 2;
        runtime.insert(entry.first, QString::fromLocal8Bit(provider.dli_fname));
    }
    readRecord("started", runtime);
    const auto arguments = app.arguments();
    if (arguments.size() != 1 && !(arguments.size() == 3 && arguments[1] == "--case"))
        return 2;
    const QString selected = arguments.size() == 3 ? arguments[2] : QString();
    const QList<QPair<QString, std::function<void(ReadReport &)>>> tests{
        {"combo_child_reconstruction", [](auto &r) { comboCase(r, "read"); }},
        {"combo_clear_refill", [](auto &r) { comboCase(r, "clear"); }},
        {"combo_rows_insert", [](auto &r) { comboCase(r, "insert"); }},
        {"combo_rows_remove", [](auto &r) { comboCase(r, "remove"); }},
        {"table_child_reconstruction", [](auto &r) { tableCase(r, "read"); }},
        {"table_rows_insert", [](auto &r) { tableCase(r, "rows_insert"); }},
        {"table_rows_remove", [](auto &r) { tableCase(r, "rows_remove"); }},
        {"table_columns_insert", [](auto &r) { tableCase(r, "columns_insert"); }},
        {"table_columns_remove", [](auto &r) { tableCase(r, "columns_remove"); }},
        {"table_reset_refill", [](auto &r) { tableCase(r, "reset"); }},
        {"invalid_child_bounds", testTableCacheBounds},
        {"corner_survives_removal", testTableCacheCorner},
        {"table_destruction_reentry", testTableCacheDestructionReentry}};
    int completed = 0, checks = 0;
    for (const auto &test : tests) {
        if (!selected.isEmpty() && selected != test.first)
            continue;
        ReadReport report{test.first, "setup"};
        readRecord("case_started", {{"name", test.first}});
        test.second(report);
        if (!report.finish())
            return 1;
        ++completed;
        checks += report.checks;
    }
    if (!completed)
        return 2;
    readRecord("completed", {{"cases", completed}, {"checks", checks}, {"status", "passed"}});
    return 0;
}
