#include "tree_read_fixture.h"

#include <QApplication>
#include <QHeaderView>
#include <QJsonDocument>
#include <algorithm>
#include <cstdio>
#include <functional>

void readRecord(const char *event, QJsonObject detail)
{
    detail.insert("event", event);
    const auto json = QJsonDocument(detail).toJson(QJsonDocument::Compact);
    std::fprintf(stdout, "%s\n", json.constData());
    std::fflush(stdout);
}

void ReadReport::check(bool condition, const QString &invariant, QJsonObject detail)
{
    ++checks;
    if (condition)
        return;
    detail.insert("invariant", invariant);
    detail.insert("phase", phase);
    failures.append(detail);
}

bool ReadReport::finish() const
{
    readRecord("case", {{"name", name}, {"status", failures.isEmpty() ? "passed" : "failed"},
                        {"checks", checks}, {"failures", failures}});
    return failures.isEmpty();
}

TreeFixture::TreeFixture(int columns) : model(0, columns)
{
    for (int column = 0; column < columns; ++column)
        model.setHeaderData(column, Qt::Horizontal, QString("header/%1").arg(column));
    for (const QString &parent : {QString("A"), QString("B")}) {
        append(model.invisibleRootItem(), parent, columns);
        auto *item = model.itemFromIndex(index(parent));
        append(item, parent + "/0", columns);
        append(item, parent + "/1", columns);
    }
    view.setModel(&model);
    view.setSelectionMode(QAbstractItemView::ExtendedSelection);
    view.setSelectionBehavior(QAbstractItemView::SelectItems);
    view.resize(700, 500);
    view.expandAll();
    view.show();
    settle();
}

void TreeFixture::append(QStandardItem *parent, const QString &path, int columns)
{
    QList<QStandardItem *> items;
    for (int column = 0; column < columns; ++column) {
        auto *item = new QStandardItem(path + QString("/c%1").arg(column));
        item->setData(path, Qt::UserRole);
        items.append(item);
    }
    parent->appendRow(items);
}

QModelIndex TreeFixture::index(const QString &path, int column) const
{
    std::function<QModelIndex(QModelIndex)> find = [&](QModelIndex parent) -> QModelIndex {
        for (int row = 0; row < model.rowCount(parent); ++row) {
            const auto candidate = model.index(row, 0, parent);
            if (candidate.data(Qt::UserRole).toString() == path)
                return model.index(row, column, parent);
            const auto nested = find(candidate);
            if (nested.isValid())
                return nested;
        }
        return {};
    };
    return find({});
}

QList<QModelIndex> TreeFixture::visibleRows() const
{
    QList<QModelIndex> result;
    std::function<void(QModelIndex)> visit = [&](QModelIndex parent) {
        for (int row = 0; row < model.rowCount(parent); ++row) {
            if (view.isRowHidden(row, parent))
                continue;
            const auto child = model.index(row, 0, parent);
            result.append(child);
            if (view.isExpanded(child))
                visit(child);
        }
    };
    visit(view.rootIndex());
    return result;
}

bool TreeFixture::represented(const QModelIndex &cell, const QList<QModelIndex> &rows) const
{
    return cell.isValid() && cell.model() == &model
        && cell.column() < model.columnCount(view.rootIndex())
        && rows.contains(cell.siblingAtColumn(0));
}

void TreeFixture::select(const QString &path, int column, bool wholeRow)
{
    auto flags = QItemSelectionModel::Select;
    view.selectionModel()->select(index(path, column), wholeRow
        ? QItemSelectionModel::SelectionFlags(flags | QItemSelectionModel::Rows)
        : QItemSelectionModel::SelectionFlags(flags));
}

void TreeFixture::current(const QString &path, int column)
{
    const bool autoScroll = view.hasAutoScroll();
    // Setting a hidden current index must not expand its ancestors via scrollTo.
    view.setAutoScroll(false);
    view.selectionModel()->setCurrentIndex(index(path, column), QItemSelectionModel::NoUpdate);
    view.setAutoScroll(autoScroll);
}

void TreeFixture::settle()
{
    view.doItemsLayout();
    QCoreApplication::processEvents();
}

static QString token(QAccessibleInterface *cell)
{
    return cell && cell->isValid() ? cell->text(QAccessible::Name) : QString("<null-or-invalid>");
}

static void compareTokens(ReadReport &report, QStringList actual, QStringList expected,
                          const QString &invariant)
{
    actual.sort();
    expected.sort();
    report.check(actual == expected, invariant,
                 {{"actual", QJsonArray::fromStringList(actual)},
                  {"expected", QJsonArray::fromStringList(expected)}});
}

void TreeFixture::inspect(ReadReport &report, const QString &phase)
{
    report.phase = phase;
    settle();
    readSnapshot(report, phase);
}

void TreeFixture::readSnapshot(ReadReport &report, const QString &phase)
{
    report.phase = phase;
    const auto rows = visibleRows();
    const int columns = model.columnCount(view.rootIndex());
    auto *accessible = QAccessible::queryAccessibleInterface(&view);
    auto *table = accessible ? accessible->tableInterface() : nullptr;
    auto *selection = accessible ? accessible->selectionInterface() : nullptr;
    report.check(accessible && table && selection, "tree exposes table and selection interfaces");
    if (!accessible || !table || !selection)
        return;
    report.check(table->rowCount() == rows.size(), "visible row count");
    report.check(table->columnCount() == columns, "root logical column count");
    report.check(accessible->childCount() == (rows.size() + 1) * columns, "header slots reserved");

    for (int row = 0; row < rows.size(); ++row) {
        for (int column = 0; column < columns; ++column) {
            const auto modelCell = model.index(rows[row].row(), column, rows[row].parent());
            const QString expected = modelCell.data().toString();
            auto *cell = table->cellAt(row, column);
            report.check(token(cell) == expected, "cellAt model path",
                         {{"expected", expected}, {"actual", token(cell)}});
            if (!cell || !cell->isValid())
                continue;
            const int childIndex = (row + 1) * columns + column;
            report.check(accessible->indexOfChild(cell) == childIndex, "flattened child index",
                         {{"expected", childIndex}, {"path", expected}});
            report.check(token(accessible->child(childIndex)) == expected, "child model path");
            report.check(accessible->child(accessible->indexOfChild(cell)) == cell,
                         "child index round trip");
            auto *coordinates = cell->tableCellInterface();
            report.check(coordinates != nullptr, "cell exposes coordinates");
            if (coordinates) {
                report.check(coordinates->rowIndex() == row
                                 && coordinates->columnIndex() == column,
                             "cell flattened coordinates", {{"path", expected}});
                report.check(table->cellAt(coordinates->rowIndex(), coordinates->columnIndex()) == cell,
                             "cell coordinate round trip");
                report.check(coordinates->isSelected() == view.selectionModel()->isSelected(modelCell),
                             "cell selected flag matches model", {{"path", expected}});
            }
            const auto rectangle = view.visualRect(modelCell);
            if (!view.isColumnHidden(column) && !rectangle.isEmpty()
                && view.viewport()->rect().contains(rectangle.center())) {
                const auto point = view.viewport()->mapToGlobal(rectangle.center());
                report.check(token(accessible->childAt(point.x(), point.y())) == expected,
                             "hit test model path", {{"path", expected}});
            }
        }
    }

    QStringList modelCells, expectedCells;
    for (const auto &cell : view.selectionModel()->selectedIndexes()) {
        modelCells.append(cell.data().toString());
        if (represented(cell, rows))
            expectedCells.append(cell.data().toString());
    }
    QStringList actualCells;
    for (auto *cell : table->selectedCells()) {
        actualCells.append(token(cell));
        report.check(cell && cell->isValid() && cell->state().selected,
                     "selectedCells contains genuinely selected cells", {{"actual", token(cell)}});
    }
    compareTokens(report, actualCells, expectedCells, "selectedCells model paths");
    QStringList actualItems;
    for (auto *cell : selection->selectedItems())
        actualItems.append(token(cell));
    compareTokens(report, actualItems, expectedCells, "selectedItems model paths");
    report.check(table->selectedCellCount() == expectedCells.size(), "selected cell count");
    report.check(selection->selectedItemCount() == expectedCells.size(), "selected item count");

    QList<int> expectedRows;
    for (int row = 0; row < rows.size(); ++row)
        if (view.selectionModel()->isRowSelected(rows[row].row(), rows[row].parent()))
            expectedRows.append(row);
    auto actualRows = table->selectedRows();
    std::sort(actualRows.begin(), actualRows.end());
    report.check(actualRows == expectedRows, "selected rows use flattened coordinates");
    report.check(table->selectedRowCount() == expectedRows.size(), "selected row count");
    const auto focused = view.currentIndex();
    const QString expectedFocus = represented(focused, rows) ? focused.data().toString()
                                                            : QString("<null-or-invalid>");
    report.check(token(accessible->focusChild()) == expectedFocus, "focused model path or no cell",
                 {{"expected", expectedFocus}, {"actual", token(accessible->focusChild())}});
    QJsonArray expectedRowNumbers, actualRowNumbers;
    for (int row : expectedRows)
        expectedRowNumbers.append(row);
    for (int row : actualRows)
        actualRowNumbers.append(row);
    readRecord("snapshot", {{"case", report.name}, {"phase", phase},
                            {"visible_rows", rows.size()}, {"logical_columns", columns},
                            {"model_current", focused.data().toString()},
                            {"model_selected", QJsonArray::fromStringList(modelCells)},
                            {"expected_cells", QJsonArray::fromStringList(expectedCells)},
                            {"actual_cells", QJsonArray::fromStringList(actualCells)},
                            {"expected_rows", expectedRowNumbers}, {"actual_rows", actualRowNumbers},
                            {"expected_focus", expectedFocus},
                            {"actual_focus", token(accessible->focusChild())}});
    report.check(table->cellAt(-1, 0) == nullptr && table->cellAt(rows.size(), 0) == nullptr,
                 "invalid rows do not alias a cell or header");
    report.check(table->cellAt(0, -1) == nullptr && table->cellAt(0, columns) == nullptr,
                 "invalid columns do not alias another row");
    report.check(accessible->child(-1) == nullptr
                     && accessible->child(accessible->childCount()) == nullptr,
                 "invalid child coordinates rejected");
}
