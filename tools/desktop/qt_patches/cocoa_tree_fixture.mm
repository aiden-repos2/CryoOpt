#include "cocoa_tree_fixture.h"

#import <objc/runtime.h>

#include <QApplication>
#include <QEvent>
#include <QEventLoop>
#include <QJsonDocument>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <functional>

void cocoaRecord(const char *event, QJsonObject details)
{
    details.insert("event", event);
    const auto json = QJsonDocument(details).toJson(QJsonDocument::Compact);
    std::fprintf(stdout, "%s\n", json.constData());
    std::fflush(stdout);
}

void cocoaRequire(bool condition, const char *message)
{
    if (!condition) {
        cocoaRecord("failed", {{"message", message}});
        // Avoid Qt teardown after a native ownership invariant has failed.
        std::_Exit(1);
    }
}

void cocoaDrain()
{
    for (int turn = 0; turn < 3; ++turn) {
        QCoreApplication::processEvents(QEventLoop::AllEvents);
        QCoreApplication::sendPostedEvents(nullptr, QEvent::MetaCall);
        QCoreApplication::sendPostedEvents(nullptr, QEvent::DeferredDelete);
    }
}

void releaseNativeCell(NativeTreeCell &cell)
{
    [cell.element release];
    cell.element = nil;
}

CocoaTreeFixture::CocoaTreeFixture() : tree(std::make_unique<QTreeWidget>())
{
    @autoreleasepool {
        tree->setColumnCount(2);
        tree->setHeaderLabels({"Name", "Value"});
        tree->setAnimated(false);
        tree->setAutoScroll(false);
        first = new QTreeWidgetItem(tree.get(), {"A/c0", "A/c1"});
        firstChild = new QTreeWidgetItem(first, {"A/0/c0", "A/0/c1"});
        new QTreeWidgetItem(first, {"A/1/c0", "A/1/c1"});
        new QTreeWidgetItem(tree.get(), {"B/c0", "B/c1"});
        new QTreeWidgetItem(tree.get(), {"C/c0", "C/c1"});
        tree->expandAll();
        tree->resize(600, 400);
        tree->show();
        cocoaDrain();
        cocoaRequire(visibleTokens() == QStringList({"A/c1", "A/0/c1", "A/1/c1",
                                                     "B/c1", "C/c1"}),
                     "Fixture does not have the expected five expanded model rows");
        auto *iface = QAccessible::queryAccessibleInterface(tree.get());
        cocoaRequire(iface && iface->isValid() && iface->tableInterface(),
                     "Fixture has no valid accessible tree table");
        identifier = QAccessible::uniqueId(iface);
        nativeTable = [[objc_getClass("QMacAccessibilityElement") elementWithId:identifier] retain];
        cocoaRequire(nativeTable != nil, "Fixture has no native tree table");
        stableParent();
    }
}

CocoaTreeFixture::~CocoaTreeFixture()
{
    tree.reset();
    [nativeTable release];
}

QStringList CocoaTreeFixture::visibleTokens() const
{
    QStringList result;
    std::function<void(QTreeWidgetItem *)> visit = [&](QTreeWidgetItem *item) {
        if (item->isHidden())
            return;
        result.append(item->text(1));
        if (item->isExpanded())
            for (int row = 0; row < item->childCount(); ++row)
                visit(item->child(row));
    };
    for (int row = 0; row < tree->topLevelItemCount(); ++row)
        visit(tree->topLevelItem(row));
    return result;
}

NSArray *CocoaTreeFixture::nativeRows() const
{
    NSArray *rows = [nativeTable accessibilityRows];
    cocoaRequire(rows && NSInteger(rows.count) == visibleTokens().size(),
                 "Native rows do not match the represented model rows");
    stableParent();
    return rows;
}

NativeTreeCell CocoaTreeFixture::promote(const QString &token) const
{
    const auto row = visibleTokens().indexOf(token);
    cocoaRequire(row >= 0, "Requested native cell is not represented in the model");
    NSArray *rows = nativeRows();
    NSArray *children = [[rows objectAtIndex:row] accessibilityChildren];
    cocoaRequire(children.count == 2, "Real native row does not expose both logical cells");
    NativeTreeCell result{[[children objectAtIndex:1] retain], 0, token};
    auto *iface = [result.element qtInterface];
    cocoaRequire(iface && iface->isValid(), "Real native cell promotion failed");
    result.identifier = QAccessible::uniqueId(iface);
    Ivar role = class_getInstanceVariable(object_getClass(result.element), "synthesizedRole");
    Ivar nativeId = class_getInstanceVariable(object_getClass(result.element), "axid");
    cocoaRequire(role && std::strcmp(ivar_getTypeEncoding(role), "@\"NSString\"") == 0,
                 "Unexpected native synthesized-role field layout");
    cocoaRequire(nativeId && std::strcmp(ivar_getTypeEncoding(nativeId), "I") == 0,
                 "Unexpected native accessible-ID field layout");
    QAccessible::Id storedId = 0;
    std::memcpy(&storedId, reinterpret_cast<const char *>(result.element)
                    + ivar_getOffset(nativeId), sizeof(storedId));
    cocoaRequire(result.identifier != identifier && storedId == result.identifier
                     && object_getIvar(result.element, role) == nil,
                 "Real hierarchy cell did not become a promoted cell");
    live(result);
    return result;
}

void CocoaTreeFixture::mutate(const QString &operation)
{
    if (operation == "collapse") {
        tree->collapseItem(first);
        cocoaRequire(!first->isExpanded()
                         && visibleTokens() == QStringList({"A/c1", "B/c1", "C/c1"}),
                     "Collapse must remove exactly the two descendants");
    } else if (operation == "hide") {
        firstChild->setHidden(true);
        cocoaRequire(firstChild->isHidden()
                         && visibleTokens() == QStringList({"A/c1", "A/1/c1", "B/c1", "C/c1"}),
                     "Hide must remove exactly the first descendant");
    } else {
        cocoaRequire(operation == "sort", "Unknown native mutation");
        tree->sortItems(0, Qt::DescendingOrder);
        cocoaRequire(visibleTokens().size() == 5 && visibleTokens().indexOf("B/c1") == 1,
                     "Sort must move B while preserving five represented rows");
    }
}

void CocoaTreeFixture::live(const NativeTreeCell &cell) const
{
    auto *iface = QAccessible::accessibleInterface(cell.identifier);
    cocoaRequire(iface && iface->isValid(), "Saved native cell ID is not live");
    cocoaRequire(iface->text(QAccessible::Name) == cell.token,
                 "Saved native cell ID changed model identity");
    cocoaRequire([cell.element qtInterface] == QAccessible::accessibleInterface(cell.identifier),
                 "Retained native cell no longer resolves to its saved Qt ID");
}

void CocoaTreeFixture::parent(const NativeTreeCell &cell) const
{
    const auto expectedRow = visibleTokens().indexOf(cell.token);
    cocoaRequire(expectedRow >= 0, "Parent check requires a represented model cell");
    live(cell);
    id actual = [[cell.element accessibilityParent] retain];
    live(cell);
    NSArray *rows = nativeRows();
    // Qt's synthetic-row isEqual: ignores row coordinates, so compare object identity.
    cocoaRequire(actual == [rows objectAtIndex:expectedRow], "Promoted cell has the wrong native row parent");
    cocoaRequire([actual accessibilityIndex] == expectedRow, "Native parent has the wrong row index");
    [actual release];
    live(cell);
}

void CocoaTreeFixture::parked(const NativeTreeCell &cell) const
{
    cocoaRequire(!visibleTokens().contains(cell.token), "Parked cell is still represented");
    live(cell);
    auto *coordinates = QAccessible::accessibleInterface(cell.identifier)->tableCellInterface();
    cocoaRequire(coordinates && coordinates->rowIndex() == -1, "Parked cell retains a represented Qt row");
    live(cell);
    cocoaRequire([cell.element accessibilityParent] == nil, "Parked cell has an unrelated native parent");
    live(cell);
}

void CocoaTreeFixture::retired(const NativeTreeCell &cell) const
{
    cocoaRequire(!QAccessible::accessibleInterface(cell.identifier), "Deferred cleanup retained an old cell ID");
    cocoaRequire([cell.element qtInterface] == nullptr, "Retired native cell still exposes a Qt interface");
}

void CocoaTreeFixture::stableParent() const
{
    auto *iface = QAccessible::accessibleInterface(identifier);
    cocoaRequire(QAccessible::isActive() && iface && iface->isValid(), "Native tree parent is no longer live");
    cocoaRequire(QAccessible::queryAccessibleInterface(tree.get()) == iface
                     && [nativeTable qtInterface] == iface,
                 "Native tree parent identity changed");
}

void CocoaTreeFixture::destroy()
{
    tree.reset();
    @autoreleasepool {
        cocoaDrain();
    }
    cocoaRequire(!QAccessible::accessibleInterface(identifier), "Destroyed tree ID remains registered");
    cocoaRequire([nativeTable qtInterface] == nullptr, "Destroyed native table retains its Qt interface");
}
