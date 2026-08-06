cmake_minimum_required(VERSION 3.22)
project(CryoOptCocoaRepair LANGUAGES CXX OBJCXX)

if(NOT APPLE OR NOT CMAKE_OSX_ARCHITECTURES STREQUAL "arm64")
    message(FATAL_ERROR "This diagnostic build requires macOS ARM64")
endif()
if(NOT QTBASE_SOURCE OR NOT EXISTS "${QTBASE_SOURCE}/.cmake.conf")
    message(FATAL_ERROR "Provide the separately patched Qt 6.11.2 source tree")
endif()
if(CMAKE_OSX_DEPLOYMENT_TARGET VERSION_GREATER_EQUAL 15)
    message(FATAL_ERROR "Qt Cocoa requires a deployment target below macOS 15")
endif()

find_package(Qt6 6.11.2 EXACT REQUIRED COMPONENTS Core Gui Widgets CorePrivate GuiPrivate)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_OBJCXX_STANDARD 17)
set(CMAKE_AUTOMOC ON)

set(cocoa "${QTBASE_SOURCE}/src/plugins/platforms/cocoa")
set(CRYOOPT_COCOA_REPAIR "ownership" CACHE STRING "Pinned Cocoa repair: ownership or tree-parent")
if(CRYOOPT_COCOA_REPAIR STREQUAL "ownership")
    set(expected_cocoa_hash "cb04a15fe87dc64f51530369d55ddf582674993945c9f523805706bd089b4c6e")
elseif(CRYOOPT_COCOA_REPAIR STREQUAL "tree-parent")
    set(expected_cocoa_hash "8732e1c0da969908c529de6a332aae0229254dc5e8b2b10d009da1d6ad9b9aaf")
else()
    message(FATAL_ERROR "Unknown Cocoa repair profile")
endif()
file(SHA256 "${cocoa}/qcocoaaccessibilityelement.mm" cocoa_source_hash)
if(NOT cocoa_source_hash STREQUAL expected_cocoa_hash)
    message(FATAL_ERROR "The source does not match the selected pinned Cocoa repair")
endif()
file(GLOB cocoa_sources CONFIGURE_DEPENDS "${cocoa}/*.mm" "${cocoa}/*.cpp" "${cocoa}/*.h")
# These fragments are included by qnsview.mm, not compiled independently.
list(FILTER cocoa_sources EXCLUDE REGEX "/qnsview_[^/]+\\.mm$")
if(NOT QT_FEATURE_opengl)
    list(FILTER cocoa_sources EXCLUDE REGEX "/qcocoaglcontext\\.(h|mm)$")
endif()
if(NOT QT_FEATURE_vulkan)
    list(FILTER cocoa_sources EXCLUDE REGEX "/qcocoavulkaninstance\\.(h|mm)$")
endif()
if(NOT QT_FEATURE_sessionmanager)
    list(FILTER cocoa_sources EXCLUDE REGEX "/qcocoasessionmanager\\.(h|cpp)$")
endif()
if(NOT QT_FEATURE_accessibility)
    message(FATAL_ERROR "Accessibility must remain enabled")
endif()

qt_add_plugin(CryoOptCocoaPlugin SHARED CLASS_NAME QCocoaIntegrationPlugin PLUGIN_TYPE platforms)
target_sources(CryoOptCocoaPlugin PRIVATE ${cocoa_sources})
target_compile_definitions(CryoOptCocoaPlugin PRIVATE QT_LEAN_HEADERS=1 QT_NO_SINGLE_ARGUMENT_QHASH_OVERLOAD=1)
target_include_directories(CryoOptCocoaPlugin PRIVATE "${cocoa}")
target_link_libraries(CryoOptCocoaPlugin PRIVATE Qt6::Core Qt6::CorePrivate Qt6::Gui Qt6::GuiPrivate)
foreach(framework Foundation AppKit Carbon CoreServices CoreVideo IOKit IOSurface Metal QuartzCore UniformTypeIdentifiers)
    find_library(FW_${framework} ${framework} REQUIRED)
    target_link_libraries(CryoOptCocoaPlugin PRIVATE "${FW_${framework}}")
endforeach()
set_target_properties(CryoOptCocoaPlugin PROPERTIES
    OUTPUT_NAME qcocoa
    LIBRARY_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/plugins/platforms"
    CXX_VISIBILITY_PRESET hidden
    OBJCXX_VISIBILITY_PRESET hidden
    VISIBILITY_INLINES_HIDDEN ON
)
qt_add_resources(CryoOptCocoaPlugin "qcocoaresources"
    PREFIX "/qt-project.org/mac/cursors"
    BASE "${cocoa}"
    FILES "${cocoa}/images/sizeallcursor.png" "${cocoa}/images/spincursor.png" "${cocoa}/images/waitcursor.png"
)

add_executable(test_cocoa_ownership test_cocoa_ownership.mm)
target_link_libraries(test_cocoa_ownership PRIVATE Qt6::Core Qt6::Gui Qt6::Widgets "${FW_AppKit}")

add_executable(test_cocoa_tree_cache test_cocoa_tree_cache.mm cocoa_tree_fixture.mm)
target_link_libraries(test_cocoa_tree_cache PRIVATE Qt6::Core Qt6::Gui Qt6::Widgets "${FW_AppKit}")

add_executable(test_tree_read_mapping test_tree_read_mapping.cpp tree_read_fixture.cpp)
target_link_libraries(test_tree_read_mapping PRIVATE Qt6::Core Qt6::Gui Qt6::Widgets)

add_executable(test_tree_cache_mapping test_tree_cache_mapping.cpp tree_read_fixture.cpp)
target_link_libraries(test_tree_cache_mapping PRIVATE Qt6::Core Qt6::Gui Qt6::Widgets)

add_executable(test_tree_cache_lifetime test_tree_cache_lifetime.cpp tree_cache_lifetime.cpp
    tree_cache_boundaries.cpp tree_read_fixture.cpp)
target_link_libraries(test_tree_cache_lifetime PRIVATE Qt6::Core Qt6::Gui Qt6::Widgets)

add_executable(test_tree_selection_actions test_tree_selection_actions.cpp
    tree_read_fixture.cpp tree_selection_fixture.cpp tree_selection_rows.cpp
    tree_selection_cells.cpp tree_selection_columns.cpp tree_selection_boundaries.cpp
    tree_selection_callbacks.cpp)
target_link_libraries(test_tree_selection_actions PRIVATE Qt6::Core Qt6::Gui Qt6::Widgets)

add_executable(test_tree_selection_events test_tree_selection_events.cpp
    tree_event_fixture.cpp tree_selection_events.cpp tree_selection_event_limits.cpp
    tree_read_fixture.cpp)
target_link_libraries(test_tree_selection_events PRIVATE Qt6::Core Qt6::Gui Qt6::Widgets)

add_executable(test_table_cache_lifetime test_table_cache_lifetime.cpp
    table_cache_boundaries.cpp tree_read_fixture.cpp)
target_link_libraries(test_table_cache_lifetime PRIVATE Qt6::Core Qt6::Gui Qt6::Widgets)
