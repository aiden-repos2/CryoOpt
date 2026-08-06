#pragma once

#include "tree_read_fixture.h"

#include <QCoreApplication>
#include <QEvent>
#include <QPointer>
#include <QTableView>
#include <algorithm>
#include <cstdlib>

inline void cacheRequire(ReadReport &report, bool condition, const QString &message)
{
    report.check(condition, message);
    if (!condition) {
        report.finish();
        std::_Exit(1);
    }
}

inline void cacheDrain()
{
    for (int turn = 0; turn < 3; ++turn) {
        QCoreApplication::processEvents();
        QCoreApplication::sendPostedEvents(nullptr, QEvent::MetaCall);
        QCoreApplication::sendPostedEvents(nullptr, QEvent::DeferredDelete);
    }
}

struct CacheView
{
    ReadReport &report;
    QPointer<QAbstractItemView> view;
    QAccessible::Id parentId;
    QList<QAccessible::Id> children;

    CacheView(ReadReport &report, QAbstractItemView &view) : report(report), view(&view)
    {
        auto *iface = QAccessible::queryAccessibleInterface(&view);
        cacheRequire(report, iface && iface->isValid(), "view exposes a live interface");
        parentId = QAccessible::uniqueId(iface);
    }

    QAccessibleInterface *parent()
    {
        auto *iface = QAccessible::accessibleInterface(parentId);
        cacheRequire(report, view && QAccessible::isActive() && iface && iface->isValid(),
                     "live view keeps its parent accessibility ID");
        cacheRequire(report, QAccessible::queryAccessibleInterface(view) == iface,
                     "parent cache lookup preserves identity");
        return iface;
    }

    QAccessible::Id remember(QAccessibleInterface *iface)
    {
        cacheRequire(report, iface && iface->isValid(), "lookup returns a valid child");
        const auto id = QAccessible::uniqueId(iface);
        cacheRequire(report, id != parentId, "child does not borrow the parent ID");
        if (!children.contains(id))
            children.append(id);
        return id;
    }

    QAccessibleInterface *live(QAccessible::Id id)
    {
        auto *iface = QAccessible::accessibleInterface(id);
        cacheRequire(report, iface && iface->isValid(), "saved child ID remains live");
        return iface;
    }

    void missing(QAccessible::Id id)
    {
        cacheRequire(report, !QAccessible::accessibleInterface(id), "retired child ID is absent");
    }

    QAccessible::Id discard(QAccessibleInterface *iface)
    {
        const auto id = remember(iface);
        QAccessible::deleteAccessibleInterface(id);
        missing(id);
        parent();
        readRecord("external_delete", {{"case", report.name}, {"phase", report.phase},
                                      {"parent_id", qint64(parentId)}, {"child_id", qint64(id)}});
        return id;
    }

    QAccessibleInterface *cell(int row, int column = 0)
    {
        if (qobject_cast<QTableView *>(view.data())) {
            auto *table = parent()->tableInterface();
            cacheRequire(report, table != nullptr, "table interface exists");
            return table->cellAt(row, column);
        }
        return parent()->child(row);
    }

    void matches(QAccessibleInterface *iface, const QString &token, int logical)
    {
        const auto id = remember(iface);
        cacheRequire(report, live(id)->text(QAccessible::Name) == token,
                     "accessible child matches exact model token: " + token);
        cacheRequire(report, parent()->indexOfChild(live(id)) == logical,
                     "child retains its current logical index: " + token);
        cacheRequire(report, parent()->child(logical) == live(id),
                     "child/indexOfChild round trip: " + token);
    }

    void snapshot(const QString &phase)
    {
        report.phase = phase;
        auto *model = view->model();
        const int rows = model->rowCount(), columns = model->columnCount();
        const bool tableView = qobject_cast<QTableView *>(view.data());
        auto *table = parent()->tableInterface();
        cacheRequire(report, table && table->rowCount() == rows
                         && table->columnCount() == columns, "accessible model dimensions");
        for (int row = 0; row < rows; ++row) {
            for (int column = 0; column < columns; ++column) {
                const auto index = model->index(row, column);
                const int logical = tableView ? (row + 1) * (columns + 1) + column + 1 : row;
                auto *iface = cell(row, column);
                matches(iface, index.data().toString(), logical);
                auto *coordinates = live(QAccessible::uniqueId(iface))->tableCellInterface();
                cacheRequire(report, coordinates && coordinates->rowIndex() == row
                                 && coordinates->columnIndex() == column,
                             "cell coordinates follow the model");
                cacheRequire(report, coordinates->isSelected()
                                 == view->selectionModel()->isSelected(index),
                             "accessible selection flag follows the model");
            }
        }
        if (tableView) {
            remember(cell(-1, -1));
            for (int column = 0; column < columns; ++column)
                matches(cell(-1, column), model->headerData(column, Qt::Horizontal).toString(),
                        column + 1);
            for (int row = 0; row < rows; ++row)
                matches(cell(row, -1), model->headerData(row, Qt::Vertical).toString(),
                        (row + 1) * (columns + 1));
        }
        QStringList expected, actual;
        for (const auto &index : view->selectionModel()->selectedIndexes())
            expected.append(index.data().toString());
        auto *selection = parent()->selectionInterface();
        cacheRequire(report, selection != nullptr, "selection interface exists");
        for (auto *iface : selection->selectedItems())
            actual.append(live(remember(iface))->text(QAccessible::Name));
        expected.sort();
        actual.sort();
        cacheRequire(report, actual == expected && selection->selectedItemCount() == expected.size(),
                     "selected items match exact model tokens");
        readRecord("snapshot", {{"case", report.name}, {"phase", phase}, {"rows", rows},
                                {"columns", columns}, {"parent_id", qint64(parentId)},
                                {"selected", QJsonArray::fromStringList(actual)},
                                {"current", view->currentIndex().data().toString()}});
    }

    void destroyed()
    {
        cacheDrain();
        cacheRequire(report, !view && !QAccessible::accessibleInterface(parentId),
                     "destroyed view releases parent ID");
        for (const auto id : children)
            missing(id);
    }
};

inline void fillTable(QStandardItemModel &model, const QString &generation)
{
    model.setRowCount(3);
    model.setColumnCount(3);
    for (int row = 0; row < 3; ++row) {
        model.setHeaderData(row, Qt::Vertical, generation + QString("/V%1").arg(row));
        model.setHeaderData(row, Qt::Horizontal, generation + QString("/H%1").arg(row));
        for (int column = 0; column < 3; ++column)
            model.setData(model.index(row, column), generation + QString("/%1/%2").arg(row).arg(column));
    }
}
