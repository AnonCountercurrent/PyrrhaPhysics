# Only the standalone C++20 target sees the native solver and its dependencies.
set(PYRRHA_UIPC_BUILD "${CMAKE_SOURCE_DIR}/build/uipc" CACHE PATH "libuipc v1.0.1 build directory")
set(PYRRHA_UIPC_SOURCE "${CMAKE_SOURCE_DIR}/Source/CPP/ThirdParty/libuipc" CACHE PATH "Matching sources")
set(_deps "${PYRRHA_UIPC_BUILD}/vcpkg_installed/x64-windows")
list(PREPEND CMAKE_PREFIX_PATH "${_deps}")
find_package(Eigen3 3.4 CONFIG REQUIRED)
find_package(fmt 10 CONFIG REQUIRED)
find_package(spdlog CONFIG REQUIRED)
find_package(nlohmann_json 3.12 CONFIG REQUIRED)
find_package(cpptrace CONFIG REQUIRED)
find_package(magic_enum CONFIG REQUIRED)
find_package(cppitertools CONFIG REQUIRED)

load_cache("${PYRRHA_UIPC_BUILD}" READ_WITH_PREFIX _uipc_ CMAKE_PROJECT_VERSION)
if(NOT _uipc_CMAKE_PROJECT_VERSION STREQUAL "1.0.1")
    message(FATAL_ERROR "Expected a configured libuipc v1.0.1 build.")
endif()
find_package(CUDAToolkit REQUIRED)

# Keep observations and parameter overrides out of the installed Worker, even
# in a developer build. All consumers of Environment must agree on its layout.
function(pyrrha_physical_libraries backend job)
    add_library(${backend} STATIC Source/CPP/PyrrhaUipc/simulate.cpp
        Source/CPP/PyrrhaUipc/prestress.cpp Source/CPP/PyrrhaUipc/support.cpp
        Source/CPP/PyrrhaUipc/equilibrium_factor.cpp Source/CPP/PyrrhaUipc/shell_order.cpp
        Source/CPP/PyrrhaUipc/startup.cpp Source/CPP/PyrrhaUipc/contact_loads.cpp)
    target_include_directories(${backend} PRIVATE Source/CPP/PyrrhaCore)
    target_include_directories(${backend} PUBLIC Source/CPP/PyrrhaUipc)
    target_include_directories(${backend} SYSTEM PRIVATE "${PYRRHA_UIPC_SOURCE}/include")
    target_compile_features(${backend} PRIVATE cxx_std_20)
    target_compile_definitions(${backend} PRIVATE NOMINMAX UIPC_RUNTIME_CHECK=1)
    target_compile_options(${backend} PRIVATE /utf-8 /bigobj /Zc:preprocessor)
    target_link_libraries(${backend} PUBLIC PyrrhaCore PRIVATE
        Eigen3::Eigen fmt::fmt spdlog::spdlog nlohmann_json::nlohmann_json
        cpptrace::cpptrace magic_enum::magic_enum cppitertools::cppitertools
        "${PYRRHA_UIPC_BUILD}/Release/lib/uipc_core.lib"
        "${PYRRHA_UIPC_BUILD}/Release/lib/uipc_geometry.lib"
        "${PYRRHA_UIPC_BUILD}/Release/lib/uipc_constitution.lib"
    )

    add_library(${job} STATIC Source/CPP/PyrrhaWorker/solve.cpp
        Source/CPP/PyrrhaWorker/contacts.cpp Source/CPP/PyrrhaWorker/drives.cpp)
    target_include_directories(${job} PUBLIC Source/CPP/PyrrhaWorker)
    target_compile_definitions(${job} PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN)
    target_compile_options(${job} PRIVATE /utf-8)
    target_link_libraries(${job} PUBLIC ${backend})
endfunction()

pyrrha_physical_libraries(PyrrhaUipc PyrrhaPhysicalJob)
add_executable(PyrrhaCudaWorker Source/CPP/PyrrhaWorker/main.cpp Source/CPP/PyrrhaWorker/cuda.cpp
    Source/CPP/PyrrhaWorker/layer_worker.cpp Source/CPP/PyrrhaWorker/profile.cpp)
target_include_directories(PyrrhaCudaWorker SYSTEM PRIVATE Source/CPP/ThirdParty Source/CPP/PyrrhaCore)
target_link_libraries(PyrrhaCudaWorker PRIVATE PyrrhaPhysicalJob CUDA::cudart)
target_compile_definitions(PyrrhaCudaWorker PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN
    PYRRHA_UIPC_VERSION="${_uipc_CMAKE_PROJECT_VERSION}")
target_compile_options(PyrrhaCudaWorker PRIVATE /utf-8)

# Developer installation references the existing SDK. Never put its DLLs on the
# host's search path or bundle redistributables in the Maya module.
file(WRITE "${CMAKE_CURRENT_BINARY_DIR}/runtime.txt"
    "${PYRRHA_UIPC_BUILD}/Release/bin\n${_deps}/bin\n${CUDAToolkit_BIN_DIR}\n")
install(TARGETS PyrrhaCudaWorker RUNTIME DESTINATION PyrrhaPhysics/worker/cuda)
install(FILES "${CMAKE_CURRENT_BINARY_DIR}/runtime.txt" DESTINATION PyrrhaPhysics/worker/cuda)

if(BUILD_TESTING)
    pyrrha_physical_libraries(PyrrhaStudyUipc PyrrhaStudyJob)
    target_compile_definitions(PyrrhaStudyUipc PUBLIC PYRRHA_CLOTH_STUDY=1)

    add_executable(PyrrhaCudaProbe Tests/Physics/swatch.cpp)
    add_executable(PyrrhaSagFreeProbe Tests/Physics/sag_free.cpp)
    add_executable(PyrrhaEquilibriumTests Tests/Physics/equilibrium_factor.cpp)
    target_compile_features(PyrrhaEquilibriumTests PRIVATE cxx_std_20)
    target_link_libraries(PyrrhaEquilibriumTests PRIVATE PyrrhaUipc Eigen3::Eigen)
    add_test(NAME core.equilibrium_factor COMMAND PyrrhaEquilibriumTests)
    add_executable(PyrrhaDrapeAudit Tests/Physics/drape_audit.cpp)
    add_executable(PyrrhaKnitRelax Tests/Assets/relax_surface.cpp)
    target_compile_features(PyrrhaKnitRelax PRIVATE cxx_std_17)
    target_link_libraries(PyrrhaDrapeAudit PRIVATE PyrrhaCore)
    target_include_directories(PyrrhaDrapeAudit PRIVATE Source/CPP/PyrrhaCore)
    target_compile_features(PyrrhaSagFreeProbe PRIVATE cxx_std_20)
    target_link_libraries(PyrrhaSagFreeProbe PRIVATE PyrrhaStudyUipc Eigen3::Eigen)
    target_link_libraries(PyrrhaCudaProbe PRIVATE PyrrhaUipc)
    find_package(Python3 3.7 REQUIRED COMPONENTS Interpreter)
    add_test(NAME physics.sag_free
        COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/Tests/Physics/sag_free.py"
                "$<TARGET_FILE:PyrrhaSagFreeProbe>" "${PYRRHA_UIPC_BUILD}" "${PYRRHA_TEST_PROJECT}")
    set_tests_properties(physics.sag_free PROPERTIES TIMEOUT 360 LABELS "cuda")
    add_test(NAME core.drape_audit
        COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/Tests/Physics/drape_audit.py"
                "$<TARGET_FILE:PyrrhaDrapeAudit>" "${PYRRHA_TEST_PROJECT}")
    add_test(NAME core.knit_relax
        COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/Tests/Assets/relax_test.py"
                "$<TARGET_FILE:PyrrhaKnitRelax>")
    add_test(NAME physics.fixed_corners
        COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/Tests/Physics/swatch.py"
                "$<TARGET_FILE:PyrrhaCudaProbe>" "${PYRRHA_UIPC_BUILD}")
    add_test(NAME physics.large_pcg
        COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/Tests/Physics/swatch.py"
                "$<TARGET_FILE:PyrrhaCudaProbe>" "${PYRRHA_UIPC_BUILD}" --large)
    set_tests_properties(physics.fixed_corners physics.large_pcg PROPERTIES TIMEOUT 260 LABELS "cuda")
    add_executable(PyrrhaResolutionProbe Tests/Physics/resolution.cpp)
    target_link_libraries(PyrrhaResolutionProbe PRIVATE PyrrhaUipc)
    add_test(NAME physics.resolution
        COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/Tests/Physics/resolution.py"
                "$<TARGET_FILE:PyrrhaResolutionProbe>" "${PYRRHA_UIPC_BUILD}"
                --project "${PYRRHA_TEST_PROJECT}")
    set_tests_properties(physics.resolution PROPERTIES TIMEOUT 520 LABELS "cuda")
    add_executable(PyrrhaSupportProbe Tests/Physics/support.cpp)
    target_link_libraries(PyrrhaSupportProbe PRIVATE PyrrhaUipc)
    add_test(NAME physics.support
        COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/Tests/Physics/support.py"
                "$<TARGET_FILE:PyrrhaSupportProbe>" "${PYRRHA_UIPC_BUILD}")
    set_tests_properties(physics.support PROPERTIES TIMEOUT 980 LABELS "cuda")
    add_executable(PyrrhaStudyInputs Tests/Physics/cloth_study/study_inputs.cpp)
    target_link_libraries(PyrrhaStudyInputs PRIVATE PyrrhaCore)
    target_compile_features(PyrrhaStudyInputs PRIVATE cxx_std_20)
    add_executable(PyrrhaLayerOrder Tests/Physics/cloth_study/layer_order.cpp)
    target_link_libraries(PyrrhaLayerOrder PRIVATE PyrrhaCore nlohmann_json::nlohmann_json)
    target_compile_features(PyrrhaLayerOrder PRIVATE cxx_std_20)
    add_executable(PyrrhaSeamStudy Tests/Physics/cloth_study/seam_study.cpp)
    target_link_libraries(PyrrhaSeamStudy PRIVATE PyrrhaStudyUipc nlohmann_json::nlohmann_json)
    target_compile_features(PyrrhaSeamStudy PRIVATE cxx_std_20)
    # Link the real job/verification/publication path against a test-only
    # observer. Neither the probe nor its window files are part of the SDK.
    add_library(PyrrhaWindowBackend STATIC Tests/Physics/cloth_study/window_probe.cpp)
    target_compile_features(PyrrhaWindowBackend PRIVATE cxx_std_20)
    target_include_directories(PyrrhaWindowBackend SYSTEM PRIVATE "${PYRRHA_UIPC_SOURCE}/include")
    target_compile_definitions(PyrrhaWindowBackend PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN
        PYRRHA_UIPC_VERSION="${_uipc_CMAKE_PROJECT_VERSION}" UIPC_RUNTIME_CHECK=1)
    target_compile_options(PyrrhaWindowBackend PRIVATE /utf-8 /bigobj /Zc:preprocessor)
    target_link_libraries(PyrrhaWindowBackend PUBLIC PyrrhaStudyJob PRIVATE
        Eigen3::Eigen fmt::fmt spdlog::spdlog nlohmann_json::nlohmann_json
        cpptrace::cpptrace magic_enum::magic_enum cppitertools::cppitertools)
    add_executable(PyrrhaWindowProbe Source/CPP/PyrrhaWorker/main.cpp
        Source/CPP/PyrrhaWorker/layer_worker.cpp Source/CPP/PyrrhaWorker/profile.cpp)
    target_include_directories(PyrrhaWindowProbe SYSTEM PRIVATE Source/CPP/ThirdParty Source/CPP/PyrrhaCore)
    target_link_libraries(PyrrhaWindowProbe PRIVATE PyrrhaWindowBackend)
    target_compile_definitions(PyrrhaWindowProbe PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN
        PYRRHA_UIPC_VERSION="${_uipc_CMAKE_PROJECT_VERSION}")
    target_compile_options(PyrrhaWindowProbe PRIVATE /utf-8)
    add_executable(PyrrhaContactStudy Tests/Physics/cloth_study/replay.cpp)
    target_link_libraries(PyrrhaContactStudy PRIVATE PyrrhaStudyJob nlohmann_json::nlohmann_json Eigen3::Eigen)
    target_compile_features(PyrrhaContactStudy PRIVATE cxx_std_20)
    add_test(NAME physics.cloth_study
        COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/Tests/Physics/cloth_study/smoke.py"
                "${CMAKE_CURRENT_BINARY_DIR}"
        CONFIGURATIONS Release)
    set_tests_properties(physics.cloth_study PROPERTIES SKIP_RETURN_CODE 77 TIMEOUT 180 LABELS "study")
    add_executable(PyrrhaReplayProbe Tests/Physics/replay.cpp)
    target_link_libraries(PyrrhaReplayProbe PRIVATE PyrrhaPhysicalJob)
    add_executable(PyrrhaEnvironmentProbe Tests/Physics/environment.cpp)
    target_link_libraries(PyrrhaEnvironmentProbe PRIVATE PyrrhaUipc)
    add_test(NAME physics.environment
        COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/Tests/Physics/environment.py"
                "$<TARGET_FILE:PyrrhaEnvironmentProbe>" "${PYRRHA_UIPC_BUILD}" "${PYRRHA_TEST_PROJECT}")
    set_tests_properties(physics.environment PROPERTIES TIMEOUT 720 LABELS "cuda")
    add_executable(PyrrhaDriveProbe Tests/Physics/drive.cpp)
    target_link_libraries(PyrrhaDriveProbe PRIVATE PyrrhaUipc)
    add_test(NAME physics.drive
        COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/Tests/Physics/drive.py"
                "$<TARGET_FILE:PyrrhaDriveProbe>" "${PYRRHA_UIPC_BUILD}" "${PYRRHA_TEST_PROJECT}")
    set_tests_properties(physics.drive PROPERTIES TIMEOUT 960 LABELS "cuda")
endif()
