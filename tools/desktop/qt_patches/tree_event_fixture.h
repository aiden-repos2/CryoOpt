#pragma once

#include "tree_read_fixture.h"

#include <QPointer>
#include <functional>

struct TreeEvent
{
    QAccessible::Event type;
    int child;
    QAccessible::Role role;
    QString token;
    bool owner;
    bool live;
};

struct ExpectedTreeEvent
{
    QAccessible::Event type;
    int child;
    QAccessible::Role role;
    QString token;
};

class EventCapture
{
public:
    explicit EventCapture(QTreeView &tree);
    ~EventCapture();
    Q_DISABLE_COPY_MOVE(EventCapture)
    QList<TreeEvent> events;
    bool handling = false;
    std::function<void()> afterEvent;

private:
    static void receive(QAccessibleEvent *event);
    QPointer<QTreeView> tree;
    QAccessible::UpdateHandler previousHandler;
    EventCapture *previousCapture;
};

void expectTreeEvents(ReadReport &report, const EventCapture &capture,
                      const QList<ExpectedTreeEvent> &expected);
QStringList eventModelTokens(const QTreeView &view);
void expectEventSelection(ReadReport &report, const QTreeView &view,
                          QStringList expected, const QString &currentToken);

struct EventFixture
{
    TreeFixture fixture{3};
    ReadReport &report;

    explicit EventFixture(ReadReport &report);
    QItemSelection ranges(const QStringList &tokens) const;
    void seed(const QStringList &tokens);
    QStringList viewState() const;
    void change(const QItemSelection &ranges, QItemSelectionModel::SelectionFlags flags,
                const QStringList &expected, const QList<ExpectedTreeEvent> &events);
};

void testSingleTreeEvents(ReadReport &report);
void testBulkTreeEvents(ReadReport &report);
void testParkedTreeEvents(ReadReport &report, int mode);
void testColumnTreeEvents(ReadReport &report);
void testOverlapTreeEvents(ReadReport &report);
void testSilentTreeEvents(ReadReport &report);
void testSelectionEventLimits(ReadReport &report);
void testSelectionEventObserverReplacement(ReadReport &report);
