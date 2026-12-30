set(MAYA_LOCATION "$ENV{MAYA_LOCATION}" CACHE PATH "Maya 2022 installation with SDK")
if(NOT MAYA_LOCATION)
    set(MAYA_LOCATION "$ENV{ProgramFiles}/Autodesk/Maya2022")
endif()

foreach(file IN ITEMS include/maya/MFnPlugin.h lib/Foundation.lib lib/OpenMaya.lib)
    if(NOT EXISTS "${MAYA_LOCATION}/${file}")
        message(FATAL_ERROR "Missing ${file}. Set MAYA_LOCATION to Maya 2022 with its SDK.")
    endif()
endforeach()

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
    Source/CPP/PyrrhaMaya/probe_commands.cpp
    Source/CPP/PyrrhaMaya/sag_support.cpp
    Source/CPP/PyrrhaMaya/cache_layers.cpp
    Source/CPP/PyrrhaMaya/playback.cpp)
set_target_properties(PyrrhaMaya PROPERTIES PREFIX "" SUFFIX ".mll")
target_compile_definitions(PyrrhaMaya PRIVATE NT_PLUGIN REQUIRE_IOSTREAM NOMINMAX)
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

configure_file(Packaging/PyrrhaPhysics.mod.in PyrrhaPhysics.mod @ONLY)
install(FILES "${CMAKE_CURRENT_BINARY_DIR}/PyrrhaPhysics.mod" DESTINATION .)
install(TARGETS PyrrhaMaya LIBRARY DESTINATION PyrrhaPhysics/plug-ins)
install(DIRECTORY Source/Python/pyrrha_physics Source/Python/pyrrha_sequence DESTINATION PyrrhaPhysics/scripts
        FILES_MATCHING PATTERN "*.py" PATTERN "__pycache__" EXCLUDE)
install(DIRECTORY Source/MEL/ DESTINATION PyrrhaPhysics/scripts
        FILES_MATCHING PATTERN "*.mel")
install(FILES Source/Icons/pyrrhaPhysics.png Source/Icons/pyrrhaPhysics.svg
        DESTINATION PyrrhaPhysics/icons)

if(BUILD_TESTING)
    add_subdirectory(Tests/Maya)
endif()
