cmake_minimum_required(VERSION 3.21)
project(PyrrhaPhysics VERSION 1.1.0 LANGUAGES CXX)

include(CTest)

set(PYRRHA_COMPONENT "worker" CACHE STRING "Component to build")
set_property(CACHE PYRRHA_COMPONENT PROPERTY STRINGS worker maya2022 maya2025)

# Each toolchain builds its own copy. Only files cross the process boundary.
add_library(PyrrhaCore STATIC Source/CPP/PyrrhaCore/version.cpp
    Source/CPP/PyrrhaCore/digest.cpp
    Source/CPP/PyrrhaCore/surface.cpp
    Source/CPP/PyrrhaCore/material_map.cpp
    Source/CPP/PyrrhaCore/pose_fit.cpp
    Source/CPP/PyrrhaCore/fit_package.cpp
    Source/CPP/PyrrhaCore/fit_clip.cpp
    Source/CPP/PyrrhaCore/clip_io.cpp
    Source/CPP/PyrrhaCore/clip_receiver.cpp
    Source/CPP/PyrrhaCore/pose_guard.cpp
    Source/CPP/PyrrhaCore/pose_refine.cpp
    Source/CPP/PyrrhaCore/pose_projection.cpp
    Source/CPP/PyrrhaCore/material_raster.cpp
    Source/CPP/PyrrhaCore/padding.cpp
    Source/CPP/PyrrhaCore/seam.cpp
    Source/CPP/PyrrhaCore/normal_rotation.cpp
    Source/CPP/PyrrhaCore/normal_atlas.cpp
    Source/CPP/PyrrhaCore/normal_archive.cpp
    Source/CPP/PyrrhaCore/bake.cpp
    Source/CPP/PyrrhaCore/bake_job.cpp
    Source/CPP/PyrrhaCore/brush.cpp
    Source/CPP/PyrrhaCore/clearance.cpp
    Source/CPP/PyrrhaCore/reach.cpp
    Source/CPP/PyrrhaCore/grip_contact.cpp
    Source/CPP/PyrrhaCore/grip_track.cpp
    Source/CPP/PyrrhaCore/refinement.cpp
    Source/CPP/PyrrhaCore/display_check.cpp
    Source/CPP/PyrrhaCore/sag_support.cpp
    Source/CPP/PyrrhaCore/sweep.cpp
    Source/CPP/PyrrhaCore/substep.cpp
    Source/CPP/PyrrhaCore/wrap.cpp
    Source/CPP/PyrrhaCore/wrap_check.cpp
    Source/CPP/PyrrhaCore/wrap_codec.cpp
    Source/CPP/PyrrhaCore/layers.cpp
    Source/CPP/PyrrhaCore/layer_order.cpp
    Source/CPP/PyrrhaCore/layer_output.cpp
    Source/CPP/PyrrhaCore/layer_probe.cpp
    Source/CPP/PyrrhaCore/layer_request.cpp
    Source/CPP/PyrrhaCore/motion.cpp
    Source/CPP/PyrrhaCore/contact_cache.cpp
    Source/CPP/PyrrhaCore/substep_cache.cpp
    Source/CPP/PyrrhaCore/contact_failure.cpp
    Source/CPP/PyrrhaCore/contact_section.cpp
    Source/CPP/PyrrhaCore/contact_gap.cpp
    Source/CPP/PyrrhaCore/drives.cpp
    Source/CPP/PyrrhaCore/sequence.cpp
    Source/CPP/PyrrhaCore/stability.cpp
    Source/CPP/PyrrhaCore/stitch.cpp
    Source/CPP/PyrrhaCore/stitch_preview.cpp
    Source/CPP/PyrrhaCore/input_change.cpp
    Source/CPP/PyrrhaCore/job.cpp)
target_compile_options(PyrrhaCore PRIVATE /utf-8 /bigobj)
target_compile_definitions(PyrrhaCore PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN)
target_include_directories(PyrrhaCore SYSTEM PRIVATE Source/CPP/ThirdParty)
target_link_libraries(PyrrhaCore PRIVATE bcrypt)
install(FILES Source/CPP/ThirdParty/nlohmann/LICENSE.MIT
        DESTINATION PyrrhaPhysics/licenses RENAME nlohmann-json.LICENSE.MIT)
target_compile_features(PyrrhaCore PUBLIC cxx_std_17)
target_include_directories(PyrrhaCore PUBLIC Source/CPP/PyrrhaCore/include)
target_compile_definitions(PyrrhaCore PRIVATE PYRRHA_VERSION="${PROJECT_VERSION}")

if(PYRRHA_COMPONENT STREQUAL "worker")
    option(PYRRHA_WITH_UIPC "Build the native CUDA backend and tests" OFF)
    if(PYRRHA_WITH_UIPC)
        include(cmake/Uipc.cmake)
    endif()
    add_library(PyrrhaPoseIO STATIC Source/CPP/PyrrhaBake/png.cpp Source/CPP/PyrrhaBake/files.cpp)
    target_link_libraries(PyrrhaPoseIO PUBLIC PyrrhaCore PRIVATE ole32 windowscodecs)
    target_include_directories(PyrrhaPoseIO PUBLIC Source/CPP/PyrrhaBake PRIVATE Source/CPP/PyrrhaCore)
    target_include_directories(PyrrhaPoseIO SYSTEM PRIVATE Source/CPP/ThirdParty)
    target_compile_definitions(PyrrhaPoseIO PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN)
    target_compile_options(PyrrhaPoseIO PRIVATE /utf-8 /bigobj)
    add_executable(PyrrhaBakeWorker Source/CPP/PyrrhaBake/main.cpp Source/CPP/PyrrhaBake/batch.cpp
        Source/CPP/PyrrhaBake/atlas_selection.cpp Source/CPP/PyrrhaBake/atlas_sample.cpp
        Source/CPP/PyrrhaBake/atlas.cpp Source/CPP/PyrrhaBake/package.cpp
        Source/CPP/PyrrhaBake/atlas_package.cpp Source/CPP/PyrrhaBake/mix.cpp
        Source/CPP/PyrrhaBake/mix_request.cpp Source/CPP/PyrrhaBake/motion_bake.cpp
        Source/CPP/PyrrhaBake/motion_frame.cpp)
    target_include_directories(PyrrhaBakeWorker PRIVATE Source/CPP/PyrrhaCore)
    target_link_libraries(PyrrhaBakeWorker PRIVATE PyrrhaPoseIO)
    target_include_directories(PyrrhaBakeWorker SYSTEM PRIVATE Source/CPP/ThirdParty)
    target_compile_definitions(PyrrhaBakeWorker PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN)
    target_compile_options(PyrrhaBakeWorker PRIVATE /utf-8 /bigobj)
    install(TARGETS PyrrhaBakeWorker RUNTIME DESTINATION PyrrhaPhysics/worker)
    add_library(PyrrhaFitComputation STATIC Source/CPP/PyrrhaFit/compute.cpp
        Source/CPP/PyrrhaFit/clip.cpp Source/CPP/PyrrhaFit/trajectory.cpp)
    target_link_libraries(PyrrhaFitComputation PUBLIC PyrrhaCore)
    target_include_directories(PyrrhaFitComputation PUBLIC Source/CPP/PyrrhaFit)
    target_include_directories(PyrrhaFitComputation SYSTEM PRIVATE Source/CPP/ThirdParty Source/CPP/PyrrhaCore)
    target_compile_definitions(PyrrhaFitComputation PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN)
    target_compile_options(PyrrhaFitComputation PRIVATE /utf-8 /bigobj)
    target_link_libraries(PyrrhaBakeWorker PRIVATE PyrrhaFitComputation)
    add_executable(PyrrhaFitWorker Source/CPP/PyrrhaFit/main.cpp Source/CPP/PyrrhaFit/summary.cpp)
    target_link_libraries(PyrrhaFitWorker PRIVATE PyrrhaFitComputation)
    target_include_directories(PyrrhaFitWorker SYSTEM PRIVATE Source/CPP/ThirdParty Source/CPP/PyrrhaCore)
    target_compile_definitions(PyrrhaFitWorker PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN)
    target_compile_options(PyrrhaFitWorker PRIVATE /utf-8 /bigobj)
    install(TARGETS PyrrhaFitWorker RUNTIME DESTINATION PyrrhaPhysics/worker)

    add_executable(PyrrhaReviewWorker Source/CPP/PyrrhaReview/main.cpp
        Source/CPP/PyrrhaReview/layer_review.cpp Source/CPP/PyrrhaReview/compare.cpp
        Source/CPP/PyrrhaReview/grip.cpp Source/CPP/PyrrhaReview/preview.cpp
        Source/CPP/PyrrhaReview/mesh.cpp Source/CPP/PyrrhaReview/seam.cpp
        Source/CPP/PyrrhaReview/seam_gaps.cpp Source/CPP/PyrrhaReview/seam_locks.cpp)
    target_link_libraries(PyrrhaReviewWorker PRIVATE PyrrhaCore)
    target_include_directories(PyrrhaReviewWorker SYSTEM PRIVATE Source/CPP/ThirdParty Source/CPP/PyrrhaCore)
    target_compile_definitions(PyrrhaReviewWorker PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN)
    target_compile_options(PyrrhaReviewWorker PRIVATE /utf-8 /bigobj)
    install(TARGETS PyrrhaReviewWorker RUNTIME DESTINATION PyrrhaPhysics/worker)


    add_executable(PyrrhaWorker Source/CPP/PyrrhaWorker/main.cpp Source/CPP/PyrrhaWorker/diagnostic.cpp)
    target_link_libraries(PyrrhaWorker PRIVATE PyrrhaCore)
    target_compile_definitions(PyrrhaWorker PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN)
    target_compile_options(PyrrhaWorker PRIVATE /utf-8)
    install(TARGETS PyrrhaWorker RUNTIME DESTINATION PyrrhaPhysics/worker)
    if(BUILD_TESTING)
        add_subdirectory(Tests/Worker)
    endif()
elseif(PYRRHA_COMPONENT MATCHES "^maya(2022|2025)$")
    set(PYRRHA_MAYA_YEAR "${CMAKE_MATCH_1}")
    include(cmake/Maya.cmake)
else()
    message(FATAL_ERROR "PYRRHA_COMPONENT must be worker, maya2022 or maya2025")
endif()

install(FILES LICENSE DESTINATION PyrrhaPhysics)
