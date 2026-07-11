#pragma once

#import <AppKit/AppKit.h>

#include <QAccessible>
#include <QJsonObject>
#include <QTreeWidget>
#include <memory>

@interface NSObject (CryoOptTreeCacheTest)
+ (id)elementWithId:(QAccessible::Id)identifier;
- (QAccessibleInterface *)qtInterface;
@end

void cocoaRecord(const char *event, QJsonObject details = {});
void cocoaRequire(bool condition, const char *message);
void cocoaDrain();

struct NativeTreeCell
{
    id element = nil;
    QAccessible::Id identifier = 0;
    QString token;
};

void releaseNativeCell(NativeTreeCell &cell);

struct CocoaTreeFixture
{
    std::unique_ptr<QTreeWidget> tree;
    QTreeWidgetItem *first = nullptr;
    QTreeWidgetItem *firstChild = nullptr;
    QAccessible::Id identifier = 0;
    id nativeTable = nil;

    CocoaTreeFixture();
    ~CocoaTreeFixture();
    QStringList visibleTokens() const;
    NSArray *nativeRows() const;
    NativeTreeCell promote(const QString &token) const;
    void mutate(const QString &operation);
    void live(const NativeTreeCell &cell) const;
    void parent(const NativeTreeCell &cell) const;
    void parked(const NativeTreeCell &cell) const;
    void retired(const NativeTreeCell &cell) const;
    void stableParent() const;
    void destroy();
};
