#pragma once

#include <QAccessible>
#include <QJsonArray>
#include <QJsonObject>
#include <QStandardItemModel>
#include <QTreeView>

// Public-model oracle; accessibility actions are covered by a separate repair.
struct ReadReport
{
    QString name;
    QString phase;
    int checks = 0;
    QJsonArray failures;

    void check(bool condition, const QString &invariant, QJsonObject detail = {});
    bool finish() const;
};

struct TreeFixture
{
    QStandardItemModel model;
    QTreeView view;

    explicit TreeFixture(int columns = 2);
    void append(QStandardItem *parent, const QString &path, int columns);
    QModelIndex index(const QString &path, int column = 0) const;
    QList<QModelIndex> visibleRows() const;
    bool represented(const QModelIndex &index, const QList<QModelIndex> &rows) const;
    void select(const QString &path, int column = 0, bool wholeRow = false);
    void current(const QString &path, int column = 0);
    void settle();
    void inspect(ReadReport &report, const QString &phase);
    void readSnapshot(ReadReport &report, const QString &phase);
};

void readRecord(const char *event, QJsonObject detail = {});
