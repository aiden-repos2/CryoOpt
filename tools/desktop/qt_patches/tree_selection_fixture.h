#pragma once

#include "tree_read_fixture.h"

using SelectionMode = QAbstractItemView::SelectionMode;
using SelectionBehavior = QAbstractItemView::SelectionBehavior;

QStringList selectionTokens(const QStringList &paths, const QList<int> &columns);
void selectionDrain();

struct ActionFixture
{
    TreeFixture fixture;
    ReadReport &report;

    explicit ActionFixture(ReadReport &report, int columns = 3);
    void configure(SelectionMode mode, SelectionBehavior behavior);
    void seed(const QStringList &tokens);
    void expect(QStringList expected, const QString &operation);
    void result(bool actual, bool expected, const QString &operation);
    QAccessibleInterface *tree();
    QAccessibleTableInterface *table();
    QAccessibleSelectionInterface *selection();
    QAccessible::Id cellId(const QString &path, int column);
    QAccessibleInterface *live(QAccessible::Id id);
    void columns(QList<int> expected);
    void rows(QList<int> expected);
};

void testSelectionRows(ReadReport &, SelectionMode, SelectionBehavior);
void testSelectionColumns(ReadReport &, SelectionMode, SelectionBehavior);
void testSelectionCells(ReadReport &, SelectionMode, SelectionBehavior);
void testSelectAllAndClear(ReadReport &, SelectionMode, SelectionBehavior);
void testContiguousRows(ReadReport &);
void testRowEligibility(ReadReport &);
void testNestedRootRows(ReadReport &);
void testSelectAllEligibility(ReadReport &);
void testContiguousColumns(ReadReport &);
void testColumnQueries(ReadReport &);
void testSelectionBoundaries(ReadReport &);
void testSelectionCallbacks(ReadReport &);
