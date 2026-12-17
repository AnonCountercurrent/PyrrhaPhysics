set(MAYA_LOCATION "$ENV{MAYA_LOCATION}" CACHE PATH "Maya 2022 installation with SDK")
if(NOT MAYA_LOCATION)
    set(MAYA_LOCATION "$ENV{ProgramFiles}/Autodesk/Maya2022")
endif()

foreach(file IN ITEMS include/maya/MFnPlugin.h lib/Foundation.lib lib/OpenMaya.lib)
    if(NOT EXISTS "${MAYA_LOCATION}/${file}")
        message(FATAL_ERROR "Missing ${file}. Set MAYA_LOCATION to Maya 2022 with its SDK.")
    endif()
endforeach()

add_library(PyrrhaMaya MODULE Source/CPP/PyrrhaMaya/plugin.cpp)
set_target_properties(PyrrhaMaya PROPERTIES PREFIX "" SUFFIX ".mll")
target_compile_definitions(PyrrhaMaya PRIVATE NT_PLUGIN REQUIRE_IOSTREAM)
target_include_directories(PyrrhaMaya SYSTEM PRIVATE "${MAYA_LOCATION}/include")
target_link_libraries(PyrrhaMaya PRIVATE
    PyrrhaCore
    "${MAYA_LOCATION}/lib/Foundation.lib"
    "${MAYA_LOCATION}/lib/OpenMaya.lib"
)
target_link_options(PyrrhaMaya PRIVATE /export:initializePlugin /export:uninitializePlugin)

configure_file(Packaging/PyrrhaPhysics.mod.in PyrrhaPhysics.mod @ONLY)
install(FILES "${CMAKE_CURRENT_BINARY_DIR}/PyrrhaPhysics.mod" DESTINATION .)
install(TARGETS PyrrhaMaya LIBRARY DESTINATION PyrrhaPhysics/plug-ins)
install(DIRECTORY Source/Python/pyrrha_physics DESTINATION PyrrhaPhysics/scripts
        FILES_MATCHING PATTERN "*.py" PATTERN "__pycache__" EXCLUDE)
install(DIRECTORY Source/MEL/ DESTINATION PyrrhaPhysics/scripts
        FILES_MATCHING PATTERN "*.mel")

if(BUILD_TESTING)
    add_subdirectory(Tests/Maya)
endif()
