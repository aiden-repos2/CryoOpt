#include "cocoa_tree_fixture.h"

#import <objc/runtime.h>

#include <QApplication>
#include <dlfcn.h>

static QString providerImage(const void *symbol)
{
    Dl_info provider{};
    cocoaRequire(dladdr(symbol, &provider) && provider.dli_fname,
                 "Cannot identify a loaded Qt provider image");
    return QString::fromLocal8Bit(provider.dli_fname);
}

static void nativeMutation(const QString &operation, bool rowsFirst)
{
    const QString name = operation + (rowsFirst ? "_rows_first" : "_parent_first");
    cocoaRecord("case_started", {{"case", name}});
    CocoaTreeFixture fixture;
    NativeTreeCell oldCell, parkedCell, freshCell;
    const QString target = operation == "hide" ? "C/c1" : "B/c1";
    @autoreleasepool {
        oldCell = fixture.promote(target);
        parkedCell = fixture.promote("A/0/c1");
        fixture.parent(oldCell);
        const auto oldRow = fixture.visibleTokens().indexOf(target);
        fixture.mutate(operation);
        const auto rows = fixture.visibleTokens();
        if (operation != "sort")
            cocoaRequire(oldRow == rows.size(), "Mutation did not hit old row equal to new count");
        cocoaRecord("immediate_query", {{"case", name}, {"old_row", int(oldRow)},
                     {"new_row", int(rows.indexOf(target))}, {"new_count", rows.size()}});
        if (rowsFirst)
            fixture.nativeRows();
        fixture.parent(oldCell);
        if (operation != "sort")
            fixture.parked(parkedCell);
        else
            fixture.parent(parkedCell);
        cocoaDrain();
        fixture.retired(oldCell);
        fixture.retired(parkedCell);
        fixture.stableParent();
        freshCell = fixture.promote(target);
        cocoaRequire(freshCell.identifier != oldCell.identifier
                         && freshCell.identifier != parkedCell.identifier,
                     "Fresh generation reused a retired cell ID");
        fixture.parent(freshCell);
        // Old arrays autoreleased during mutation drain only after the fresh lookup.
    }
    @autoreleasepool {
        fixture.stableParent();
        fixture.live(freshCell);
        fixture.parent(freshCell);
        fixture.retired(oldCell);
        fixture.retired(parkedCell);
        releaseNativeCell(oldCell);
        releaseNativeCell(parkedCell);
        cocoaDrain();
        fixture.live(freshCell);
        fixture.stableParent();
        fixture.destroy();
        fixture.retired(oldCell);
        fixture.retired(parkedCell);
        fixture.retired(freshCell);
        releaseNativeCell(freshCell);
        cocoaDrain();
        cocoaRequire(!QAccessible::accessibleInterface(fixture.identifier),
                     "Autorelease drainage restored a destroyed tree ID");
    }
    cocoaRecord("passed", {{"case", name}, {"parent_id", qint64(fixture.identifier)},
                            {"retired_id", qint64(oldCell.identifier)},
                            {"fresh_id", qint64(freshCell.identifier)}});
}

int main(int argc, char **argv)
{
    cocoaRecord("startup", {{"phase", "before QApplication"}});
    QApplication app(argc, argv);
    cocoaRecord("startup", {{"phase", "before accessibility activation"}});
    cocoaRequire(QApplication::platformName() == "cocoa", "This regression requires native Cocoa");
    cocoaRequire(QString::fromLatin1(qVersion()) == "6.11.2", "This regression requires Qt 6.11.2");
    QAccessible::setActive(true);
    cocoaRequire(QAccessible::isActive(), "Native accessibility did not activate");
    Class elementClass = objc_getClass("QMacAccessibilityElement");
    cocoaRequire(elementClass != Nil, "Cocoa accessibility class is not loaded");
    const char *cocoaImage = class_getImageName(elementClass);
    cocoaRequire(cocoaImage != nullptr, "Cannot identify the Cocoa accessibility image");
    cocoaRecord("started", {{"qt", qVersion()}, {"platform", QApplication::platformName()},
                  {"accessibility_active", QAccessible::isActive()},
                  {"qtcore_image", providerImage(&QObject::staticMetaObject)},
                  {"qtgui_image", providerImage(&QGuiApplication::staticMetaObject)},
                  {"qtwidgets_image", providerImage(&QWidget::staticMetaObject)},
                  {"cocoa_image", QString::fromLocal8Bit(cocoaImage)}});
    const QStringList cases{"collapse_parent_first", "collapse_rows_first", "hide_parent_first",
                            "hide_rows_first", "sort_parent_first", "sort_rows_first"};
    const QStringList arguments = QCoreApplication::arguments();
    cocoaRequire(arguments.size() == 1
                     || (arguments.size() == 3 && arguments[1] == "--case"
                         && cases.contains(arguments[2])),
                 "Usage: test_cocoa_tree_cache [--case NAME]");
    const QString selected = arguments.size() == 3 ? arguments[2] : QString();
    int completed = 0;
    @autoreleasepool {
        for (const QString &name : cases) {
            if (!selected.isEmpty() && selected != name)
                continue;
            nativeMutation(name.section('_', 0, 0), name.endsWith("_rows_first"));
            ++completed;
        }
    }
    cocoaRecord("completed", {{"cases", completed}, {"status", "passed"}});
    return 0;
}
