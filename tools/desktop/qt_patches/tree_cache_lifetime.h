#pragma once

#include "tree_read_fixture.h"
#include <memory>

void drainLifetimeEvents();
void checkModelReplacement(ReadReport &report);
void checkRetainedHeader(ReadReport &report, bool rootShrink);
void checkForeignTreeChildren(ReadReport &report);

struct LifetimeFixture
{
    ReadReport &report;
    std::unique_ptr<TreeFixture> fixture;
    QAccessible::Id treeId = 0;

    explicit LifetimeFixture(ReadReport &report);
    QAccessibleInterface *live(QAccessible::Id id, const QString &expected);
    QAccessible::Id cell(const QString &path, int column = 1);
    QAccessible::Id header(int column = 0);
    QList<QAccessible::Id> prime();
    void absent(const QList<QAccessible::Id> &ids);
    void hideFirstChild();
    void collapseFirstParent();
    void parked(QAccessible::Id id);
};
