cmake_minimum_required(VERSION 3.21)
project(PyrrhaPhysics VERSION 0.1.0 LANGUAGES CXX)

include(CTest)

set(PYRRHA_COMPONENT "worker" CACHE STRING "Component to build")
set_property(CACHE PYRRHA_COMPONENT PROPERTY STRINGS worker maya2022)

# Each toolchain builds its own copy. Only files cross the process boundary.
add_library(PyrrhaCore STATIC Source/CPP/PyrrhaCore/version.cpp)
target_compile_features(PyrrhaCore PUBLIC cxx_std_17)
target_include_directories(PyrrhaCore PUBLIC Source/CPP/PyrrhaCore/include)
target_compile_definitions(PyrrhaCore PRIVATE PYRRHA_VERSION="${PROJECT_VERSION}")

if(PYRRHA_COMPONENT STREQUAL "worker")
    add_executable(PyrrhaWorker Source/CPP/PyrrhaWorker/main.cpp)
    target_link_libraries(PyrrhaWorker PRIVATE PyrrhaCore)
    install(TARGETS PyrrhaWorker RUNTIME DESTINATION PyrrhaPhysics/worker)
    if(BUILD_TESTING)
        add_subdirectory(Tests/Worker)
    endif()
elseif(PYRRHA_COMPONENT STREQUAL "maya2022")
    include(cmake/Maya2022.cmake)
else()
    message(FATAL_ERROR "PYRRHA_COMPONENT must be worker or maya2022")
endif()

install(FILES LICENSE DESTINATION PyrrhaPhysics)
