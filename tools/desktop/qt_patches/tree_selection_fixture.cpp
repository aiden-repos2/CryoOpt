#include "tree_selection_fixture.h"

#include <QApplication>
#include <QEvent>
#include <algorithm>

QStringList selectionTokens(const QStringList &paths, const QList<int> &columns)
{
    QStringList tokens;
    for (const auto &path : paths)
        for (int column : columns)
            tokens.append(path + QString("/c%1").arg(column));
    return tokens;
}

void selectionDrain()
{
    for (int turn = 0; turn < 3; ++turn) {
        QCoreApplication::processEvents();
        QCoreApplication::sendPostedEvents(nullptr, QEvent::MetaCall);
        QCoreApplication::sendPostedEvents(nullptr, QEvent::DeferredDelete);
    }
}

ActionFixture::ActionFixture(ReadReport &report_, int columns) : fixture(columns), report(report_)
{
    fixture.view.setAnimated(false);
    fixture.view.setAutoScroll(false);
    selectionDrain();
    report.check(fixture.visibleRows().size() == 6 && fixture.model.columnCount() == columns,
                 "fixture has six expanded rows and authored logical width");
}

void ActionFixture::configure(SelectionMode mode, SelectionBehavior behavior)
{
    fixture.view.setSelectionMode(mode);
    fixture.view.setSelectionBehavior(behavior);
}

void ActionFixture::seed(const QStringList &tokens)
{
    QItemSelection selected;
    for (const auto &token : tokens) {
        const int split = token.lastIndexOf("/c");
        bool number = false;
        const int column = token.mid(split + 2).toInt(&number);
        const auto index = fixture.index(token.left(split), column);
        report.check(split >= 0 && number && index.isValid() && index.data().toString() == token,
                     "seed token resolves to the authored model index", {{"token", token}});
        if (index.isValid())
            selected.select(index, index);
    }
    fixture.view.selectionModel()->select(selected, QItemSelectionModel::ClearAndSelect);
    expect(tokens, "authored starting selection");
}

void ActionFixture::expect(QStringList expected, const QString &operation)
{
    QStringList actual;
    for (const auto &index : fixture.view.selectionModel()->selectedIndexes())
        actual.append(index.data().toString());
    actual.sort();
    expected.sort();
    report.check(actual == expected, operation + ": exact model selection",
                 {{"actual", QJsonArray::fromStringList(actual)},
                  {"expected", QJsonArray::fromStringList(expected)}});
}

void ActionFixture::result(bool actual, bool expected, const QString &operation)
{
    report.check(actual == expected, operation + ": return value",
                 {{"actual", actual}, {"expected", expected}});
}

QAccessibleInterface *ActionFixture::tree()
{
    auto *iface = QAccessible::queryAccessibleInterface(&fixture.view);
    report.check(iface && iface->isValid(), "live tree interface");
    return iface;
}

QAccessibleTableInterface *ActionFixture::table()
{
    auto *iface = tree();
    auto *result = iface ? iface->tableInterface() : nullptr;
    report.check(result, "tree exposes table actions");
    return result;
}

QAccessibleSelectionInterface *ActionFixture::selection()
{
    auto *iface = tree();
    auto *result = iface ? iface->selectionInterface() : nullptr;
    report.check(result, "tree exposes selection actions");
    return result;
}

QAccessible::Id ActionFixture::cellId(const QString &path, int column)
{
    const auto index = fixture.index(path, column);
    const int row = fixture.visibleRows().indexOf(index.siblingAtColumn(0));
    report.check(row >= 0 && index.isValid(), "requested cell is represented", {{"path", path}});
    auto *cells = table();
    auto *cell = cells && row >= 0 ? cells->cellAt(row, column) : nullptr;
    report.check(cell && cell->isValid() && cell->text(QAccessible::Name) == index.data().toString(),
                 "action target matches independent model path");
    return cell ? QAccessible::uniqueId(cell) : 0;
}

QAccessibleInterface *ActionFixture::live(QAccessible::Id id)
{
    auto *iface = QAccessible::accessibleInterface(id);
    report.check(iface && iface->isValid(), "saved action target ID is live", {{"id", double(id)}});
    return iface && iface->isValid() ? iface : nullptr;
}

void ActionFixture::columns(QList<int> expected)
{
    auto *cells = table();
    if (!cells)
        return;
    auto actual = cells->selectedColumns();
    std::sort(actual.begin(), actual.end());
    std::sort(expected.begin(), expected.end());
    report.check(actual == expected && cells->selectedColumnCount() == expected.size(),
                 "complete logical column list and count");
    for (int column = -1; column <= fixture.model.columnCount(fixture.view.rootIndex()); ++column)
        report.check(cells->isColumnSelected(column) == expected.contains(column),
                     "column completeness", {{"column", column}});
}

void ActionFixture::rows(QList<int> expected)
{
    auto *cells = table();
    if (!cells)
        return;
    auto actual = cells->selectedRows();
    std::sort(actual.begin(), actual.end());
    std::sort(expected.begin(), expected.end());
    report.check(actual == expected && cells->selectedRowCount() == expected.size(),
                 "complete flattened row list and count");
    for (int row = -1; row <= fixture.visibleRows().size(); ++row)
        report.check(cells->isRowSelected(row) == expected.contains(row),
                     "row completeness", {{"row", row}});
}
