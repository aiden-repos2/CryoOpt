#include "table_cache_fixture.h"

#include <QComboBox>
#include <QListView>
#include <QSet>
#include <climits>
#include <memory>
#include <utility>

static void rejectBounds(CacheView &cache, const QString &phase)
{
    cache.report.phase = phase;
    const int count = cache.parent()->childCount();
    for (int index : {-1, count, INT_MAX}) {
        readRecord("invalid_lookup", {{"case", cache.report.name}, {"phase", phase},
                                      {"index", index}, {"count", count}});
        cacheRequire(cache.report, cache.parent()->child(index) == nullptr,
                     "invalid child index returns null without materializing a cell");
        cacheRequire(cache.report, cache.parent()->childCount() == count,
                     "invalid lookup preserves child count");
    }
}

void testTableCacheBounds(ReadReport &report)
{
    auto combo = std::make_unique<QComboBox>();
    CacheView list(report, *combo->view());
    cacheRequire(report, list.parent()->childCount() == 0, "empty combo has no children");
    rejectBounds(list, "empty combo");
    combo->addItems({"A", "B"});
    list.snapshot("populated combo");
    rejectBounds(list, "populated combo");
    combo.reset();
    list.destroyed();

    QStandardItemModel model(3, 0);
    auto emptyView = std::make_unique<QListView>();
    emptyView->setModel(&model);
    CacheView empty(report, *emptyView);
    cacheRequire(report, model.columnCount() == 0 && empty.parent()->childCount() == 0,
                 "zero-column list model has no accessible children");
    rejectBounds(empty, "zero-column model");
    emptyView.reset();
    empty.destroyed();

    fillTable(model, "bounds");
    auto view = std::make_unique<QTableView>();
    view->setModel(&model);
    CacheView table(report, *view);
    table.snapshot("populated table");
    rejectBounds(table, "populated table");
    model.clear();
    cacheRequire(report, model.rowCount() == 0 && model.columnCount() == 0,
                 "reset table model has zero rows and columns");
    rejectBounds(table, "empty table with header corner");
    view.reset();
    table.destroyed();
}

void testTableCacheCorner(ReadReport &report)
{
    QStandardItemModel model;
    fillTable(model, "corner");
    auto view = std::make_unique<QTableView>();
    view->setModel(&model);
    CacheView cache(report, *view);
    cache.snapshot("initial");
    const auto corner = cache.remember(cache.cell(-1, -1));
    for (bool rows : {true, false}) {
        report.phase = rows ? "row removal" : "column removal";
        cacheRequire(report, rows ? model.removeRow(0) : model.removeColumn(0),
                     "requested removal succeeds");
        cacheRequire(report, cache.live(corner)->role() == QAccessible::Pane,
                     "removal keeps the original corner interface live");
        cacheRequire(report, cache.parent()->child(0) == cache.live(corner)
                         && cache.parent()->indexOfChild(cache.live(corner)) == 0
                         && cache.cell(-1, -1) == cache.live(corner),
                     "corner ID stays registered at logical child zero");
        cache.snapshot(report.phase);
        cacheDrain();
        cacheRequire(report, cache.cell(-1, -1) == cache.live(corner),
                     "queued events preserve the same corner ID");
    }
    view.reset();
    cache.destroyed();
}

class DestroyCapture
{
public:
    CacheView &cache;
    const QList<QAccessible::Id> expected;
    QSet<QAccessible::Id> notified;
    bool handling = false;

    DestroyCapture(CacheView &cache, QList<QAccessible::Id> expected)
        : cache(cache), expected(std::move(expected)), previousCapture(active)
    {
        active = this;
        previousHandler = QAccessible::installUpdateHandler(receive);
    }

    ~DestroyCapture()
    {
        QAccessible::installUpdateHandler(previousHandler);
        active = previousCapture;
    }

    void finish()
    {
        cacheRequire(cache.report, !expected.isEmpty() && notified.size() == expected.size(),
                     "every retired interface synchronously notified exactly once");
        for (auto id : expected)
            cacheRequire(cache.report, notified.contains(id), "expected retired ID was observed");
    }

private:
    inline static DestroyCapture *active = nullptr;
    DestroyCapture *previousCapture;
    QAccessible::UpdateHandler previousHandler;

    static void receive(QAccessibleEvent *event)
    {
        if (!active || event->type() != QAccessible::ObjectDestroyed)
            return;
        auto &capture = *active;
        const auto destroyed = event->uniqueId();
        if (!capture.expected.contains(destroyed))
            return;
        cacheRequire(capture.cache.report, !capture.handling
                         && !capture.notified.contains(destroyed),
                     "destruction callback does not recurse or repeat the same ID");
        capture.handling = true;
        capture.notified.insert(destroyed);
        capture.inspectCurrent();
        readRecord("destruction_reentry", {{"case", capture.cache.report.name},
                    {"phase", capture.cache.report.phase}, {"retired_id", qint64(destroyed)},
                    {"callbacks", capture.notified.size()}});
        capture.handling = false;
    }

    void inspectCurrent()
    {
        // Query only the current view; the event's retiring interface is never dereferenced.
        auto *model = cache.view->model();
        const int rows = model->rowCount(), columns = model->columnCount();
        cacheRequire(cache.report, cache.parent()->childCount() == (rows + 1) * (columns + 1),
                     "destruction observer sees current table dimensions");
        for (int logical = 0; logical < cache.parent()->childCount(); ++logical) {
            const int row = logical / (columns + 1) - 1;
            const int column = logical % (columns + 1) - 1;
            const auto id = cache.remember(cache.parent()->child(logical));
            cacheRequire(cache.report, !expected.contains(id),
                         "published current children exclude every retiring ID");
            cacheRequire(cache.report, cache.parent()->indexOfChild(cache.live(id)) == logical,
                         "reentrant child round trip uses its current logical index");
            if (row < 0 && column < 0) {
                cacheRequire(cache.report, cache.live(id)->role() == QAccessible::Pane,
                             "reentrant corner stays a corner");
                continue;
            }
            const auto expectedRole = row < 0 ? QAccessible::ColumnHeader
                : column < 0 ? QAccessible::RowHeader : QAccessible::Cell;
            const auto token = row < 0 ? model->headerData(column, Qt::Horizontal).toString()
                : column < 0 ? model->headerData(row, Qt::Vertical).toString()
                             : model->index(row, column).data().toString();
            cacheRequire(cache.report, cache.live(id)->role() == expectedRole
                             && cache.live(id)->text(QAccessible::Name) == token,
                         "reentrant child matches current header or cell token");
        }
    }
};

void testTableCacheDestructionReentry(ReadReport &report)
{
    QStandardItemModel model;
    fillTable(model, "reentry");
    auto view = std::make_unique<QTableView>();
    view->setModel(&model);
    CacheView cache(report, *view);
    cache.snapshot("initial");
    QList<QAccessible::Id> removed{cache.remember(cache.cell(0, -1))};
    for (int column = 0; column < 3; ++column)
        removed.append(cache.remember(cache.cell(0, column)));
    report.phase = "synchronous row removal callback";
    {
        DestroyCapture capture(cache, removed);
        cacheRequire(report, model.removeRow(0), "row removal succeeds with observer installed");
        capture.finish();
    }
    for (auto id : removed)
        cache.missing(id);
    cache.snapshot("after reentrant removal");
    QList<QAccessible::Id> reset;
    for (int index = 0; index < cache.parent()->childCount(); ++index)
        reset.append(cache.remember(cache.parent()->child(index)));
    report.phase = "synchronous reset callback";
    {
        DestroyCapture capture(cache, reset);
        model.clear();
        capture.finish();
    }
    for (auto id : reset)
        cache.missing(id);
    const auto freshCorner = cache.remember(cache.parent()->child(0));
    cacheRequire(report, !reset.contains(freshCorner), "reentry-created reset corner survives cleanup");
    fillTable(model, "refilled");
    cache.snapshot("after reentrant reset and refill");
    cacheDrain();
    cache.snapshot("after restored handler and queued events");
    view.reset();
    cache.destroyed();
}
