# A separate preset, SDK cache and install root for each host.
if(PYRRHA_MAYA_YEAR STREQUAL "2025" AND CMAKE_VERSION VERSION_LESS 3.27.3)
    message(FATAL_ERROR "The Maya 2025 devkit requires CMake 3.27.3 or newer.")
endif()
set(default_maya "$ENV{MAYA_LOCATION_${PYRRHA_MAYA_YEAR}}")
if(NOT default_maya AND PYRRHA_MAYA_YEAR STREQUAL "2022")
    set(default_maya "$ENV{MAYA_LOCATION}")
endif()
if(NOT default_maya)
    set(default_maya "$ENV{ProgramFiles}/Autodesk/Maya${PYRRHA_MAYA_YEAR}")
endif()
set(MAYA_LOCATION "${default_maya}" CACHE PATH "Maya installation with SDK")
if(NOT MAYA_LOCATION)
    # Older 2022 builds cached an empty path when using the default install.
    set(MAYA_LOCATION "${default_maya}")
endif()
file(TO_CMAKE_PATH "${MAYA_LOCATION}" MAYA_LOCATION)

foreach(file IN ITEMS include/maya/MFnPlugin.h include/maya/MTypes.h
        lib/Foundation.lib lib/OpenMaya.lib lib/OpenMayaAnim.lib lib/OpenMayaUI.lib lib/OpenMayaRender.lib)
    if(NOT EXISTS "${MAYA_LOCATION}/${file}")
        message(FATAL_ERROR "Missing ${file}. Set MAYA_LOCATION to Maya ${PYRRHA_MAYA_YEAR} with its SDK.")
    endif()
endforeach()
file(STRINGS "${MAYA_LOCATION}/include/maya/MTypes.h" api_version
     REGEX "^#[ 	]*define[ 	]+MAYA_API_VERSION[ 	]+[0-9]+")
if(NOT api_version MATCHES "MAYA_API_VERSION[ 	]+${PYRRHA_MAYA_YEAR}[0-9][0-9][0-9][0-9]")
    message(FATAL_ERROR "Expected Maya ${PYRRHA_MAYA_YEAR} SDK at ${MAYA_LOCATION}, found ${api_version}")
endif()

add_library(PyrrhaMaya MODULE Source/CPP/PyrrhaMaya/plugin.cpp
    Source/CPP/PyrrhaMaya/nodes.cpp
    Source/CPP/PyrrhaMaya/create.cpp
    Source/CPP/PyrrhaMaya/mesh_utils.cpp
    Source/CPP/PyrrhaMaya/wrap_node.cpp
    Source/CPP/PyrrhaMaya/wrap_command.cpp
    Source/CPP/PyrrhaMaya/wrap_remove.cpp
    Source/CPP/PyrrhaMaya/wrap_contacts.cpp
    Source/CPP/PyrrhaMaya/wrap_review.cpp
    Source/CPP/PyrrhaMaya/input.cpp
    Source/CPP/PyrrhaMaya/binding.cpp
    Source/CPP/PyrrhaMaya/material.cpp
    Source/CPP/PyrrhaMaya/constraints.cpp
    Source/CPP/PyrrhaMaya/constraint_display.cpp
    Source/CPP/PyrrhaMaya/rebind_constraint.cpp
    Source/CPP/PyrrhaMaya/weights.cpp
    Source/CPP/PyrrhaMaya/grip.cpp
    Source/CPP/PyrrhaMaya/preview_mesh.cpp
    Source/CPP/PyrrhaMaya/display_mesh.cpp
    Source/CPP/PyrrhaMaya/display_scan.cpp
    Source/CPP/PyrrhaMaya/display_playback.cpp
    Source/CPP/PyrrhaMaya/shape_hold.cpp
    Source/CPP/PyrrhaMaya/weight_geometry.cpp
    Source/CPP/PyrrhaMaya/brush.cpp
    Source/CPP/PyrrhaMaya/paint.cpp
    Source/CPP/PyrrhaMaya/review.cpp
    Source/CPP/PyrrhaMaya/drive_input.cpp
    Source/CPP/PyrrhaMaya/stitches.cpp
    Source/CPP/PyrrhaMaya/collider.cpp
    Source/CPP/PyrrhaMaya/mounted.cpp
    Source/CPP/PyrrhaMaya/pose.cpp
    Source/CPP/PyrrhaMaya/pose_fit.cpp
    Source/CPP/PyrrhaMaya/clip_audit.cpp
    Source/CPP/PyrrhaMaya/clip_capture.cpp
    Source/CPP/PyrrhaMaya/clip_node.cpp
    Source/CPP/PyrrhaMaya/clip_preview.cpp
    Source/CPP/PyrrhaMaya/sequence.cpp
    Source/CPP/PyrrhaMaya/sequence_mesh.cpp
    Source/CPP/PyrrhaMaya/held_output.cpp
    Source/CPP/PyrrhaMaya/capture.cpp
    Source/CPP/PyrrhaMaya/layer_start.cpp
    Source/CPP/PyrrhaMaya/layer_order.cpp
    Source/CPP/PyrrhaMaya/probe_commands.cpp
    Source/CPP/PyrrhaMaya/sag_support.cpp
    Source/CPP/PyrrhaMaya/cache_layers.cpp
    Source/CPP/PyrrhaMaya/playback.cpp)
set_target_properties(PyrrhaMaya PROPERTIES PREFIX "" SUFFIX ".mll")
target_compile_definitions(PyrrhaMaya PRIVATE NT_PLUGIN REQUIRE_IOSTREAM NOMINMAX
    PYRRHA_MAYA_YEAR=${PYRRHA_MAYA_YEAR})
target_compile_options(PyrrhaMaya PRIVATE /utf-8)
target_include_directories(PyrrhaMaya SYSTEM PRIVATE "${MAYA_LOCATION}/include" Source/CPP/ThirdParty)
target_link_libraries(PyrrhaMaya PRIVATE
    PyrrhaCore
    "${MAYA_LOCATION}/lib/Foundation.lib"
    "${MAYA_LOCATION}/lib/OpenMaya.lib"
    "${MAYA_LOCATION}/lib/OpenMayaAnim.lib"
    "${MAYA_LOCATION}/lib/OpenMayaUI.lib"
    "${MAYA_LOCATION}/lib/OpenMayaRender.lib"
)
target_link_options(PyrrhaMaya PRIVATE /export:initializePlugin /export:uninitializePlugin)

# Development installs have separate roots. A distribution can install
# several MayaPlugin components side by side with one set of shared files.
option(PYRRHA_MAYA_PACKAGE "Use year-specific plug-in folders for distribution" OFF)
set(maya_plugin_dir "plug-ins")
if(PYRRHA_MAYA_PACKAGE)
    string(APPEND maya_plugin_dir "/${PYRRHA_MAYA_YEAR}")
endif()
configure_file(Packaging/PyrrhaPhysics.mod.in PyrrhaPhysics.mod @ONLY)
install(FILES "${CMAKE_CURRENT_BINARY_DIR}/PyrrhaPhysics.mod" DESTINATION .)
install(TARGETS PyrrhaMaya LIBRARY DESTINATION "PyrrhaPhysics/${maya_plugin_dir}" COMPONENT MayaPlugin)
install(DIRECTORY Source/Python/pyrrha_physics Source/Python/pyrrha_sequence DESTINATION PyrrhaPhysics/scripts
        COMPONENT MayaScripts
        FILES_MATCHING PATTERN "*.py" PATTERN "__pycache__" EXCLUDE)
install(DIRECTORY Source/MEL/ DESTINATION PyrrhaPhysics/scripts
        COMPONENT MayaScripts
        FILES_MATCHING PATTERN "*.mel")
install(FILES Source/Icons/pyrrhaPhysics.png Source/Icons/pyrrhaPhysics.svg
        DESTINATION PyrrhaPhysics/icons)

if(BUILD_TESTING)
    add_subdirectory(Tests/Maya)
endif()
