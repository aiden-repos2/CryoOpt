#include "tree_read_fixture.h"

#include <QApplication>
#include <QEvent>
#include <QEventLoop>
#include <QLibraryInfo>
#ifdef Q_OS_UNIX
#include <dlfcn.h>
#endif

enum class Mutation { Collapse, Hide, Sort };

static QStringList rowPaths(const TreeFixture &fixture)
{
    QStringList paths;
    for (const auto &row : fixture.visibleRows())
        paths.append(row.data(Qt::UserRole).toString());
    return paths;
}

static QStringList expectedRows(Mutation mutation)
{
    switch (mutation) {
    case Mutation::Collapse:
        return {"A", "B", "B/0", "B/1"};
    case Mutation::Hide:
        return {"A", "A/1", "B", "B/0", "B/1"};
    case Mutation::Sort:
        return {"B", "B/1", "B/0", "A", "A/1", "A/0"};
    }
    return {};
}

static void drainEvents()
{
    // Delayed layout uses a zero timer; its accessibility reset is a queued call.
    for (int turn = 0; turn < 3; ++turn) {
        QCoreApplication::processEvents(QEventLoop::AllEvents);
        QCoreApplication::sendPostedEvents(nullptr, QEvent::MetaCall);
    }
}

static bool preconditions(const TreeFixture &fixture, ReadReport &report,
                          Mutation mutation, bool mutated)
{
    const QStringList expected = mutated ? expectedRows(mutation)
                                         : QStringList{"A", "A/0", "A/1", "B", "B/0", "B/1"};
    const auto paths = rowPaths(fixture);
    const int failuresBefore = report.failures.size();
    report.check(paths == expected, "fixture exact visible model paths",
                 {{"actual", QJsonArray::fromStringList(paths)},
                  {"expected", QJsonArray::fromStringList(expected)}});
    report.check(!fixture.view.rootIndex().isValid() && fixture.model.columnCount() == 2
                     && fixture.model.rowCount() == 2
                     && fixture.model.rowCount(fixture.index("A")) == 2
                     && fixture.model.rowCount(fixture.index("B")) == 2,
                 "fixture retains its two-column model hierarchy");
    report.check(!fixture.view.isAnimated() && !fixture.view.hasAutoScroll()
                     && !fixture.view.isHeaderHidden()
                     && !fixture.view.isColumnHidden(0) && !fixture.view.isColumnHidden(1),
                 "fixture has no animation, autoscroll, hidden header or hidden column");
    report.check(fixture.view.isExpanded(fixture.index("A"))
                         == !(mutated && mutation == Mutation::Collapse)
                     && fixture.view.isExpanded(fixture.index("B")),
                 "fixture exact parent expansion state");
    const auto hiddenCandidate = fixture.index("A/0");
    report.check(fixture.view.isRowHidden(hiddenCandidate.row(), hiddenCandidate.parent())
                         == (mutated && mutation == Mutation::Hide),
                 "fixture exact hidden-row state");
    const auto selected = fixture.view.selectionModel()->selectedIndexes();
    report.check(selected.size() == 1 && selected.first() == fixture.index("B/1", 1)
                     && selected.first().data().toString() == "B/1/c1",
                 "fixture preserves the authored selected model cell");
    report.check(fixture.view.currentIndex() == fixture.index("B/1", 1)
                     && fixture.view.currentIndex().data().toString() == "B/1/c1",
                 "fixture preserves the authored current model cell");
    readRecord("preconditions", {{"case", report.name}, {"phase", report.phase},
                                 {"visible_paths", QJsonArray::fromStringList(paths)},
                                 {"current", fixture.view.currentIndex().data().toString()},
                                 {"selected_count", selected.size()}});
    return report.failures.size() == failuresBefore;
}

static void mutate(TreeFixture &fixture, Mutation mutation)
{
    switch (mutation) {
    case Mutation::Collapse:
        fixture.view.collapse(fixture.index("A"));
        break;
    case Mutation::Hide:
        fixture.view.setRowHidden(0, fixture.index("A"), true);
        break;
    case Mutation::Sort:
        fixture.model.sort(0, Qt::DescendingOrder);
        break;
    }
}

static void checkTiming(ReadReport &report, Mutation mutation, bool eventLoopOnly)
{
    TreeFixture fixture;
    fixture.view.setAnimated(false);
    fixture.view.setAutoScroll(false);
    fixture.select("B/1", 1);
    fixture.current("B/1", 1);
    drainEvents();
    report.phase = "before mutation";
    if (!preconditions(fixture, report, mutation, false))
        return;
    // All slot queries finish before mutation; no cell pointer crosses the boundary.
    fixture.readSnapshot(report, "prime all original row slots");
    mutate(fixture, mutation);
    report.phase = "after mutation before any accessibility query";
    if (!preconditions(fixture, report, mutation, true))
        return;
    if (eventLoopOnly) {
        drainEvents();
        report.phase = "after normal event drain";
        if (!preconditions(fixture, report, mutation, true))
            return;
    }
    readRecord("timing", {{"case", report.name}, {"event_loop_only", eventLoopOnly},
                          {"post_mutation_event_turns", eventLoopOnly ? 3 : 0},
                          {"forced_layout_after_mutation", false}});
    // readSnapshot compares model paths first, then queries public rowCount and cells.
    fixture.readSnapshot(report, eventLoopOnly ? "event-loop-only lookup" : "immediate lookup");
}

int main(int argc, char **argv)
{
    QApplication app(argc, argv);
    if (QApplication::platformName() != "offscreen") {
        readRecord("refused", {{"reason", "cache mapping tests require the offscreen platform"}});
        return 2;
    }
    QAccessible::setActive(true);
    if (!QAccessible::isActive()) {
        readRecord("refused", {{"reason", "cache mapping tests require active accessibility"}});
        return 2;
    }
    QJsonObject runtime{{"qt", qVersion()}, {"platform", QApplication::platformName()},
                        {"accessibility_active", QAccessible::isActive()},
                        {"qt_libraries_path", QLibraryInfo::path(QLibraryInfo::LibrariesPath)},
                        {"scope", "cache mapping reads only; no accessibility selection actions"}};
#ifdef Q_OS_UNIX
    Dl_info provider{};
    const bool foundProvider = dladdr(&QWidget::staticMetaObject, &provider);
    runtime.insert("qtwidgets_symbol", "QWidget::staticMetaObject");
    runtime.insert("qtwidgets_symbol_image", foundProvider && provider.dli_fname
                       ? QString::fromLocal8Bit(provider.dli_fname) : QString("unresolved"));
#endif
    readRecord("started", runtime);
    const QList<QPair<QString, Mutation>> mutations = {
        {"collapse_parent", Mutation::Collapse},
        {"hide_nested_row", Mutation::Hide},
        {"sort_descending", Mutation::Sort},
    };
    int failed = 0;
    for (const auto &mutation : mutations) {
        for (bool eventLoopOnly : {false, true}) {
            ReadReport report{mutation.first + (eventLoopOnly ? "/event-loop-only" : "/immediate")};
            readRecord("case_started", {{"name", report.name}});
            checkTiming(report, mutation.second, eventLoopOnly);
            if (!report.finish())
                ++failed;
        }
    }
    readRecord("completed", {{"cases", mutations.size() * 2}, {"failed_cases", failed},
                             {"status", failed ? "failed" : "passed"}});
    return failed ? 1 : 0;
}
