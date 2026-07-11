// Independent regression for the Qt 6.11.2 Cocoa ownership repair candidate.
#import <AppKit/AppKit.h>
#import <objc/runtime.h>

#include <QAccessibleObject>
#include <QApplication>
#include <QEvent>
#include <QGuiApplication>
#include <QJsonDocument>
#include <QJsonObject>
#include <QTreeWidget>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <dlfcn.h>

@interface NSObject (CryoOptOwnershipTest)
- (instancetype)initWithId:(QAccessible::Id)identifier role:(NSAccessibilityRole)role;
+ (id)elementWithId:(QAccessible::Id)identifier;
+ (void)removeElementsFromCache:(NSArray *)array;
- (QAccessibleInterface *)qtInterface;
@end

static Class elementClass;

static void record(const char *event, QJsonObject details = {})
{
    details.insert("event", event);
    const QByteArray json = QJsonDocument(details).toJson(QJsonDocument::Compact);
    std::fprintf(stdout, "%s\n", json.constData());
    std::fflush(stdout);
}

static void require(bool condition, const char *message)
{
    if (!condition) {
        record("failed", {{"message", message}});
        // Do not run Qt teardown after an ownership invariant has already failed.
        std::_Exit(1);
    }
}

static QString providerImage(const void *symbol)
{
    Dl_info provider{};
    require(dladdr(symbol, &provider) && provider.dli_fname, "Cannot identify a Qt provider image");
    return QString::fromLocal8Bit(provider.dli_fname);
}

class CountedInterface final : public QAccessibleObject
{
public:
    CountedInterface(QObject *object, int &destroyed)
        : QAccessibleObject(object), destroyed(destroyed) {}
    ~CountedInterface() override { ++destroyed; }
    QAccessibleInterface *parent() const override { return nullptr; }
    QAccessibleInterface *child(int) const override { return nullptr; }
    int childCount() const override { return 0; }
    int indexOfChild(const QAccessibleInterface *) const override { return -1; }
    QString text(QAccessible::Text) const override { return "ownership fixture"; }
    QAccessible::Role role() const override { return QAccessible::Client; }
    QAccessible::State state() const override { return {}; }
private:
    int &destroyed;
};

struct Fixture
{
    QObject object;
    int destroyed = 0;
    CountedInterface *interface = new CountedInterface(&object, destroyed);
    QAccessible::Id identifier = QAccessible::registerAccessibleInterface(interface);
    ~Fixture()
    {
        if (QAccessible::accessibleInterface(identifier))
            QAccessible::deleteAccessibleInterface(identifier);
    }
    bool intact() const
    {
        return destroyed == 0 && QAccessible::accessibleInterface(identifier) == interface;
    }
};

static Ivar field(const char *name, const char *encoding)
{
    Ivar result = class_getInstanceVariable(elementClass, name);
    require(result && std::strcmp(ivar_getTypeEncoding(result), encoding) == 0,
            "Unexpected Cocoa runtime ivar layout");
    return result;
}

template <typename T> static T scalar(id element, const char *name, const char *encoding)
{
    T value;
    std::memcpy(&value, reinterpret_cast<const char *>(element)
                + ivar_getOffset(field(name, encoding)), sizeof(value));
    return value;
}

static void setIndex(id element, const char *name, int value)
{
    std::memcpy(reinterpret_cast<char *>(element) + ivar_getOffset(field(name, "i")),
                &value, sizeof(value));
}

static id makeElement(QAccessible::Id identifier, NSAccessibilityRole role)
{
    id result = [[elementClass alloc] initWithId:identifier role:role];
    require(result != nil, "Could not construct native accessibility element");
    return result;
}

static void syntheticReleases()
{
    Fixture parent;
    for (NSAccessibilityRole role : {NSAccessibilityRowRole, NSAccessibilityColumnRole,
                                     NSAccessibilityCellRole}) {
        @autoreleasepool {
            [makeElement(parent.identifier, role) release];
        }
        require(parent.intact(), "Synthetic release deleted the parent interface");
    }
    record("passed", {{"case", "synthetic_row_column_cell_release"}});
}

static void mixedCleanup()
{
    Fixture parent, real;
    id borrowed = makeElement(parent.identifier, NSAccessibilityCellRole);
    id owned = makeElement(real.identifier, nil);
    NSArray *array = [[NSArray alloc] initWithObjects:borrowed, owned, nil];
    [borrowed release];
    [owned release];
    [elementClass removeElementsFromCache:array];
    require(parent.intact(), "Mixed cleanup deleted the borrowed parent ID");
    require(real.destroyed == 1 && !QAccessible::accessibleInterface(real.identifier),
            "Mixed cleanup did not destroy the real interface exactly once");
    [array release];
    require(parent.intact() && real.destroyed == 1, "Array release repeated interface deletion");
    record("passed", {{"case", "mixed_array_cleanup"}, {"real_destructions", real.destroyed}});
}

static void rowDescendants()
{
    Fixture parent, real;
    id row = makeElement(parent.identifier, NSAccessibilityRowRole);
    id owned = makeElement(real.identifier, nil);
    id borrowed = makeElement(parent.identifier, NSAccessibilityCellRole);
    // A retained columns array reproduces the row's normal manual-reference ownership.
    Ivar columns = field("columns", "@\"NSMutableArray\"");
    require(object_getIvar(row, columns) == nil, "New row already owns columns");
    NSMutableArray *array = [[NSMutableArray alloc] initWithObjects:owned, borrowed, nil];
    object_setIvar(row, columns, array);
    [owned release];
    [borrowed release];
    [row release];
    require(parent.intact(), "Synthetic row cleanup deleted its parent");
    require(real.destroyed == 1 && !QAccessible::accessibleInterface(real.identifier),
            "Synthetic row skipped or repeated real descendant cleanup");
    record("passed", {{"case", "synthetic_row_real_descendant"},
                       {"real_destructions", real.destroyed}});
}

static void settle()
{
    @autoreleasepool {
        for (int turn = 0; turn < 3; ++turn) {
            QCoreApplication::processEvents();
            QCoreApplication::sendPostedEvents(nullptr, QEvent::MetaCall);
            QCoreApplication::sendPostedEvents(nullptr, QEvent::DeferredDelete);
        }
    }
}

static QAccessibleInterface *treeInterface(QTreeWidget *tree, QAccessible::Id identifier,
                                          QAccessibleInterface *original)
{
    require(QAccessible::isActive(), "Native accessibility became inactive");
    auto *current = QAccessible::accessibleInterface(identifier);
    require(current == original && current && current->isValid(), "Live tree interface changed");
    require(QAccessible::queryAccessibleInterface(tree) == current, "Tree cache identity changed");
    return current;
}

static void nativeTree()
{
    auto *tree = new QTreeWidget;
    tree->setColumnCount(2);
    tree->setHeaderLabels({"Name", "Value"});
    tree->setSelectionBehavior(QAbstractItemView::SelectItems);
    auto *original = QAccessible::queryAccessibleInterface(tree);
    require(original && original->isValid(), "Missing initial tree interface");
    const auto identifier = QAccessible::uniqueId(original);
    QList<QAccessible::Id> oldChildren, retiredChildren;
    for (int iteration = 0; iteration < 3; ++iteration) {
        record("tree_reset_begin", {{"iteration", iteration}, {"parent_id", qint64(identifier)}});
        tree->clear();
        auto *cleared = treeInterface(tree, identifier, original);
        auto *emptySelection = cleared->selectionInterface();
        require(tree->topLevelItemCount() == 0 && tree->model()->rowCount() == 0
                    && cleared->tableInterface() && cleared->tableInterface()->rowCount() == 0,
                "Clear retained model or accessible rows");
        require(emptySelection && emptySelection->selectedItemCount() == 0
                    && emptySelection->selectedItems().isEmpty()
                    && tree->selectedItems().isEmpty() && !tree->currentItem() && !cleared->focusChild(),
                "Clear retained selection or a current child");
        for (auto child : oldChildren) {
            if (auto *retained = QAccessible::accessibleInterface(child))
                require(!retained->isValid() && cleared->indexOfChild(retained) == -1,
                        "Retired child stayed valid or represented before deferred cleanup");
        }
        settle();
        treeInterface(tree, identifier, original);
        for (auto child : oldChildren)
            require(!QAccessible::accessibleInterface(child), "Deferred reset retained an old child interface");
        retiredChildren.append(oldChildren);
        oldChildren.clear();
        auto *item = new QTreeWidgetItem({"Project", "Synthetic data"});
        tree->addTopLevelItem(item);
        tree->setCurrentItem(item);
        if (iteration == 0) {
            tree->resize(600, 400);
            tree->show();
        }
        settle();
        auto *current = treeInterface(tree, identifier, original);
        auto *selection = current->selectionInterface();
        require(selection && selection->selectedItemCount() == 1, "Unexpected native selection");
        for (auto *child : selection->selectedItems()) {
            require(child && child->isValid(), "Invalid selected interface");
            const auto childId = QAccessible::uniqueId(child);
            require(!retiredChildren.contains(childId), "New selection reused a retired child ID");
            oldChildren.append(childId);
        }
        // Exercise real promotion, not a fabricated role transition, on column 1.
        id placeholder = makeElement(identifier, NSAccessibilityCellRole);
        setIndex(placeholder, "m_rowIndex", 0);
        setIndex(placeholder, "m_columnIndex", 1);
        auto *promoted = [placeholder qtInterface];
        require(promoted && promoted->isValid(), "Placeholder promotion failed");
        const auto promotedId = QAccessible::uniqueId(promoted);
        require(promotedId != identifier && !retiredChildren.contains(promotedId)
                    && scalar<QAccessible::Id>(placeholder, "axid", "I") == promotedId
                    && object_getIvar(placeholder, field("synthesizedRole", "@\"NSString\"")) == nil,
                "Promotion did not replace borrowed ownership with a real cell ID");
        oldChildren.append(promotedId);
        [placeholder release];
        settle();
        treeInterface(tree, identifier, original);
        for (auto child : oldChildren) {
            auto *fresh = QAccessible::accessibleInterface(child);
            require(fresh && fresh->isValid(), "Native release removed a fresh child interface");
        }
    }
    delete tree;
    settle();
    require(!QAccessible::accessibleInterface(identifier), "Destroyed tree remains in cache");
    for (auto child : oldChildren)
        require(!QAccessible::accessibleInterface(child), "Destroyed tree retained a child interface");
    record("passed", {{"case", "native_tree_selection_promotion_reset_destruction"},
                       {"resets", 3}, {"parent_id", qint64(identifier)}});
}

int main(int argc, char **argv)
{
    QApplication app(argc, argv);
    require(QApplication::platformName() == "cocoa", "This test requires the Cocoa platform");
    require(QString::fromLatin1(qVersion()) == "6.11.2", "This test requires Qt 6.11.2");
    QAccessible::setActive(true);
    require(QAccessible::isActive(), "Native accessibility did not activate");
    elementClass = objc_getClass("QMacAccessibilityElement");
    require(elementClass != Nil, "Cocoa accessibility class is not loaded");
    const char *image = class_getImageName(elementClass);
    require(image != nullptr, "Cannot identify the Cocoa class image");
    record("started", {{"qt", qVersion()}, {"platform", QApplication::platformName()},
                       {"qtcore_image", providerImage(&QObject::staticMetaObject)},
                       {"qtgui_image", providerImage(&QGuiApplication::staticMetaObject)},
                       {"qtwidgets_image", providerImage(&QWidget::staticMetaObject)},
                       {"cocoa_image", QString::fromLocal8Bit(image)}});
    @autoreleasepool {
        syntheticReleases();
        mixedCleanup();
        rowDescendants();
        nativeTree();
    }
    record("completed", {{"cases", 4}, {"status", "passed"}});
    return 0;
}
