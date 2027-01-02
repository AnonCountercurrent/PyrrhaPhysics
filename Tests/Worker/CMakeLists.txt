add_test(NAME worker.version COMMAND PyrrhaWorker --version)
set_tests_properties(worker.version PROPERTIES
    PASS_REGULAR_EXPRESSION "^PyrrhaWorker ${PROJECT_VERSION}"
    TIMEOUT 10
)
find_package(Python3 3.7 REQUIRED COMPONENTS Interpreter)
set(PYRRHA_TEST_PROJECT "" CACHE PATH "Optional project for isolated test output")
add_test(NAME review.version COMMAND PyrrhaReviewWorker --version)
set_tests_properties(review.version PROPERTIES PASS_REGULAR_EXPRESSION "^PyrrhaReviewWorker ${PROJECT_VERSION}" TIMEOUT 10)
add_test(NAME review.motion
    COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/review_contract.py"
            "$<TARGET_FILE:PyrrhaReviewWorker>" "${PYRRHA_TEST_PROJECT}")
set_tests_properties(review.motion PROPERTIES TIMEOUT 90)

add_executable(RefinementProbe ../Core/refinement.cpp)
target_link_libraries(RefinementProbe PRIVATE PyrrhaCore)
add_test(NAME core.refinement COMMAND RefinementProbe)
add_executable(GripTrackProbe ../Core/grip_track.cpp)
target_link_libraries(GripTrackProbe PRIVATE PyrrhaCore)
add_test(NAME review.grip_track COMMAND GripTrackProbe)
add_executable(GripFixture ../Core/grip_fixture.cpp)
target_link_libraries(GripFixture PRIVATE PyrrhaCore)
add_test(NAME review.grip
    COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/grip_contract.py"
            "$<TARGET_FILE:PyrrhaReviewWorker>" "$<TARGET_FILE:GripFixture>" "${PYRRHA_TEST_PROJECT}")
set_tests_properties(review.grip PROPERTIES TIMEOUT 90)
add_test(NAME review.seam
    COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/seam_contract.py"
            "$<TARGET_FILE:PyrrhaReviewWorker>")
set_tests_properties(review.seam PROPERTIES TIMEOUT 60)

add_executable(ContactFailureProbe ../Core/contact_failure.cpp
    "${PROJECT_SOURCE_DIR}/Source/CPP/PyrrhaWorker/solve.cpp"
    "${PROJECT_SOURCE_DIR}/Source/CPP/PyrrhaWorker/drives.cpp"
    "${PROJECT_SOURCE_DIR}/Source/CPP/PyrrhaWorker/contacts.cpp")
target_link_libraries(ContactFailureProbe PRIVATE PyrrhaCore)
target_include_directories(ContactFailureProbe PRIVATE
    "${PROJECT_SOURCE_DIR}/Source/CPP/PyrrhaWorker" "${PROJECT_SOURCE_DIR}/Source/CPP/PyrrhaUipc")
target_compile_options(ContactFailureProbe PRIVATE /utf-8)
add_test(NAME review.contact_failure
    COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/contact_failure.py"
            "$<TARGET_FILE:ContactFailureProbe>" "$<TARGET_FILE:PyrrhaReviewWorker>" "${PYRRHA_TEST_PROJECT}")
set_tests_properties(review.contact_failure PROPERTIES TIMEOUT 90)

add_executable(ContactSectionProbe ../Core/contact_section.cpp)
target_link_libraries(ContactSectionProbe PRIVATE PyrrhaCore)
target_compile_options(ContactSectionProbe PRIVATE /utf-8)
add_test(NAME review.contact_section COMMAND ContactSectionProbe)

add_executable(ContactGapProbe ../Core/contact_gap.cpp)
target_link_libraries(ContactGapProbe PRIVATE PyrrhaCore)
target_compile_options(ContactGapProbe PRIVATE /utf-8)
add_test(NAME review.contact_gap COMMAND ContactGapProbe)

add_executable(CoreContract ../Core/contract.cpp)
target_link_libraries(CoreContract PRIVATE PyrrhaCore)
add_test(NAME worker.contract
    COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/contract.py"
            "$<TARGET_FILE:PyrrhaWorker>" "$<TARGET_FILE:CoreContract>" "${PYRRHA_TEST_PROJECT}"
)
set_tests_properties(worker.contract PROPERTIES TIMEOUT 90)

add_executable(BakeContract ../Core/bake_contract.cpp)
target_link_libraries(BakeContract PRIVATE PyrrhaPoseIO)
target_include_directories(BakeContract SYSTEM PRIVATE "${PROJECT_SOURCE_DIR}/Source/CPP/ThirdParty")
target_compile_options(BakeContract PRIVATE /utf-8 /bigobj)
add_test(NAME core.bake_contract
    COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/bake_contract.py"
            "$<TARGET_FILE:BakeContract>" "${PYRRHA_TEST_PROJECT}")
set_tests_properties(core.bake_contract PROPERTIES TIMEOUT 90)

add_test(NAME fit.version COMMAND PyrrhaFitWorker --version)
set_tests_properties(fit.version PROPERTIES PASS_REGULAR_EXPRESSION "^PyrrhaFitWorker ${PROJECT_VERSION}" TIMEOUT 10)
add_test(NAME fit.worker
    COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/fit_worker.py"
            "$<TARGET_FILE:PyrrhaFitWorker>" "$<TARGET_FILE:BakeContract>" "${PYRRHA_TEST_PROJECT}")
set_tests_properties(fit.worker PROPERTIES TIMEOUT 100)
add_test(NAME fit.clip
    COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/fit_clip.py"
            "$<TARGET_FILE:PyrrhaFitWorker>" "$<TARGET_FILE:BakeContract>" "${PYRRHA_TEST_PROJECT}")
set_tests_properties(fit.clip PROPERTIES TIMEOUT 100)
add_executable(FitClipRead ../Core/fit_clip_read.cpp)
target_link_libraries(FitClipRead PRIVATE PyrrhaCore)
add_test(NAME fit.path
    COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/fit_path.py"
            "$<TARGET_FILE:PyrrhaFitWorker>" "$<TARGET_FILE:BakeContract>" "$<TARGET_FILE:FitClipRead>"
            "${PYRRHA_TEST_PROJECT}")
set_tests_properties(fit.path PROPERTIES TIMEOUT 100)

add_executable(ClipReceiverProbe ../Core/clip_receiver_probe.cpp)
target_link_libraries(ClipReceiverProbe PRIVATE PyrrhaCore)
target_include_directories(ClipReceiverProbe PRIVATE "${PROJECT_SOURCE_DIR}/Source/CPP/PyrrhaCore")
target_include_directories(ClipReceiverProbe SYSTEM PRIVATE "${PROJECT_SOURCE_DIR}/Source/CPP/ThirdParty")
target_compile_options(ClipReceiverProbe PRIVATE /utf-8 /bigobj)
add_test(NAME core.clip_receiver
    COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/clip_receiver.py"
            "$<TARGET_FILE:PyrrhaFitWorker>" "$<TARGET_FILE:BakeContract>" "$<TARGET_FILE:ClipReceiverProbe>"
            "${PYRRHA_TEST_PROJECT}")
set_tests_properties(core.clip_receiver PROPERTIES TIMEOUT 100)
add_test(NAME bake.motion
    COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/bake_motion.py"
            "$<TARGET_FILE:PyrrhaBakeWorker>" "$<TARGET_FILE:PyrrhaFitWorker>" "$<TARGET_FILE:BakeContract>"
            "$<TARGET_FILE:ClipReceiverProbe>" "${PYRRHA_TEST_PROJECT}")
set_tests_properties(bake.motion PROPERTIES TIMEOUT 110)

add_test(NAME bake.version COMMAND PyrrhaBakeWorker --version)
set_tests_properties(bake.version PROPERTIES PASS_REGULAR_EXPRESSION "^PyrrhaBakeWorker ${PROJECT_VERSION}" TIMEOUT 10)
add_test(NAME bake.worker
    COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/bake_worker.py"
            "$<TARGET_FILE:PyrrhaBakeWorker>" "$<TARGET_FILE:BakeContract>" "${PYRRHA_TEST_PROJECT}")
set_tests_properties(bake.worker PROPERTIES TIMEOUT 120)

add_test(NAME bake.atlas
    COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/atlas_worker.py"
            "$<TARGET_FILE:PyrrhaBakeWorker>" "$<TARGET_FILE:BakeContract>" "${PYRRHA_TEST_PROJECT}")
set_tests_properties(bake.atlas PROPERTIES TIMEOUT 120)
add_test(NAME bake.atlas_delivery
    COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/atlas_delivery.py"
            "$<TARGET_FILE:PyrrhaBakeWorker>" "$<TARGET_FILE:BakeContract>" "${PYRRHA_TEST_PROJECT}")
set_tests_properties(bake.atlas_delivery PROPERTIES TIMEOUT 120)
add_test(NAME bake.atlas_mix
    COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/atlas_mix.py"
            "$<TARGET_FILE:PyrrhaBakeWorker>" "$<TARGET_FILE:BakeContract>" "${PYRRHA_TEST_PROJECT}")
set_tests_properties(bake.atlas_mix PROPERTIES TIMEOUT 150)

add_executable(PoseFileProbe ../Core/pose_io_probe.cpp)
target_link_libraries(PoseFileProbe PRIVATE PyrrhaPoseIO)
add_test(NAME core.pose_files
    COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/../Core/pose_files.py"
            "$<TARGET_FILE:PoseFileProbe>" "${PYRRHA_TEST_PROJECT}")
set_tests_properties(core.pose_files PROPERTIES TIMEOUT 60)

add_executable(BakeProbe ../Core/bake_probe.cpp)
target_link_libraries(BakeProbe PRIVATE PyrrhaCore)

add_executable(CoreNormalArchive ../Core/normal_archive.cpp)
target_link_libraries(CoreNormalArchive PRIVATE PyrrhaCore)
target_include_directories(CoreNormalArchive PRIVATE "${PROJECT_SOURCE_DIR}/Source/CPP/PyrrhaCore")
add_test(NAME core.normal_archive COMMAND CoreNormalArchive)

add_executable(AtlasProbe ../Core/atlas_probe.cpp)
target_link_libraries(AtlasProbe PRIVATE PyrrhaCore)

add_executable(CoreNormalAtlas ../Core/normal_atlas.cpp)
target_link_libraries(CoreNormalAtlas PRIVATE PyrrhaCore)
add_test(NAME core.normal_atlas COMMAND CoreNormalAtlas)

add_executable(RotationProbe ../Core/rotation_probe.cpp)
target_link_libraries(RotationProbe PRIVATE PyrrhaCore)

add_executable(CoreNormalRotation ../Core/normal_rotation.cpp)
target_link_libraries(CoreNormalRotation PRIVATE PyrrhaCore)
add_test(NAME core.normal_rotation COMMAND CoreNormalRotation)

add_executable(CoreBake ../Core/bake.cpp)
target_link_libraries(CoreBake PRIVATE PyrrhaCore)
add_test(NAME core.bake COMMAND CoreBake)

add_executable(RasterProbe ../Core/raster_probe.cpp)
target_link_libraries(RasterProbe PRIVATE PyrrhaCore)

add_executable(CorePadding ../Core/padding.cpp)
target_link_libraries(CorePadding PRIVATE PyrrhaCore)
add_test(NAME core.padding COMMAND CorePadding)

add_executable(CoreSeam ../Core/seam.cpp)
target_link_libraries(CoreSeam PRIVATE PyrrhaCore)
add_test(NAME core.seam COMMAND CoreSeam)

add_executable(CoreRaster ../Core/raster.cpp)
target_link_libraries(CoreRaster PRIVATE PyrrhaCore)
add_test(NAME core.raster COMMAND CoreRaster)

add_executable(MaterialMapProbe ../Core/map_probe.cpp)
target_link_libraries(MaterialMapProbe PRIVATE PyrrhaCore)

add_executable(CoreMaterialMap ../Core/material_map.cpp)
target_link_libraries(CoreMaterialMap PRIVATE PyrrhaCore)
add_test(NAME core.material_map COMMAND CoreMaterialMap)

add_executable(CoreResolution ../Core/resolution.cpp)
target_link_libraries(CoreResolution PRIVATE PyrrhaCore)
add_test(NAME core.resolution COMMAND CoreResolution)

add_executable(CoreBrush ../Core/brush.cpp)
target_link_libraries(CoreBrush PRIVATE PyrrhaCore)
add_test(NAME core.brush COMMAND CoreBrush)

add_executable(CoreDrive ../Core/drive.cpp)
target_link_libraries(CoreDrive PRIVATE PyrrhaCore)
add_test(NAME core.drive COMMAND CoreDrive)

add_executable(DriveContract ../Core/drive_contract.cpp)
target_include_directories(DriveContract PRIVATE "${PROJECT_SOURCE_DIR}/Source/CPP/PyrrhaUipc")
target_link_libraries(DriveContract PRIVATE PyrrhaCore)
add_test(NAME core.drive_contract
    COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/drive_contract.py"
            "$<TARGET_FILE:DriveContract>" "${PYRRHA_TEST_PROJECT}")
if(TARGET PyrrhaCudaWorker)
    add_test(NAME physics.drive_worker
        COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/drive_contract.py"
            "$<TARGET_FILE:DriveContract>" "${PYRRHA_TEST_PROJECT}"
            --worker "$<TARGET_FILE:PyrrhaCudaWorker>" --sdk "${PYRRHA_UIPC_BUILD}")
    set_tests_properties(physics.drive_worker PROPERTIES TIMEOUT 480 LABELS "cuda")
endif()

add_executable(LayerContract ../Physics/layer_contract.cpp)
target_include_directories(LayerContract PRIVATE "${PROJECT_SOURCE_DIR}/Source/CPP/PyrrhaUipc")
target_link_libraries(LayerContract PRIVATE PyrrhaCore)
if(TARGET PyrrhaCudaWorker)
    add_test(NAME physics.layers
        COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/../Physics/layer_run.py"
                "$<TARGET_FILE:LayerContract>" "$<TARGET_FILE:PyrrhaCudaWorker>"
                "${CMAKE_BINARY_DIR}/runtime.txt" "${PYRRHA_TEST_PROJECT}")
    set_tests_properties(physics.layers PROPERTIES TIMEOUT 720 LABELS "cuda")
endif()

add_executable(CoreLayerOutput ../Core/layer_output.cpp)
target_include_directories(CoreLayerOutput PRIVATE "${PROJECT_SOURCE_DIR}/Source/CPP/PyrrhaUipc")
target_link_libraries(CoreLayerOutput PRIVATE PyrrhaCore)
add_test(NAME core.layer_output
    COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/layer_output.py"
            "$<TARGET_FILE:CoreLayerOutput>" "${PYRRHA_TEST_PROJECT}")
set_tests_properties(core.layer_output PROPERTIES TIMEOUT 120)
add_test(NAME review.compare
    COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/compare_contract.py"
            "$<TARGET_FILE:PyrrhaReviewWorker>" "$<TARGET_FILE:CoreLayerOutput>" "${PYRRHA_TEST_PROJECT}")
set_tests_properties(review.compare PROPERTIES TIMEOUT 90)

add_executable(CoreLayers ../Core/layers.cpp)
target_link_libraries(CoreLayers PRIVATE PyrrhaCore)
add_test(NAME core.layers
    COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/../Physics/layer_pair.py"
            "$<TARGET_FILE:CoreLayers>" "${PYRRHA_TEST_PROJECT}")
if(TARGET PyrrhaCudaWorker)
    add_test(NAME physics.layer_worker
        COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/../Physics/layer_worker.py"
                "$<TARGET_FILE:LayerContract>" "$<TARGET_FILE:PyrrhaCudaWorker>"
                "$<TARGET_FILE:PyrrhaWorker>" "${CMAKE_BINARY_DIR}/runtime.txt" "${PYRRHA_TEST_PROJECT}"
                --review "$<TARGET_FILE:PyrrhaReviewWorker>")
    set_tests_properties(physics.layer_worker PROPERTIES TIMEOUT 560 LABELS "cuda")
    add_test(NAME physics.layer_pair
        COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/../Physics/layer_pair.py"
                "$<TARGET_FILE:CoreLayers>" "${PYRRHA_TEST_PROJECT}" --gpu
                "$<TARGET_FILE:LayerContract>" "$<TARGET_FILE:PyrrhaCudaWorker>" "${CMAKE_BINARY_DIR}/runtime.txt")
    set_tests_properties(physics.layer_pair PROPERTIES TIMEOUT 500 LABELS "cuda")
endif()

add_executable(EnvironmentContract ../Core/environment_contract.cpp)
target_include_directories(EnvironmentContract PRIVATE "${PROJECT_SOURCE_DIR}/Source/CPP/PyrrhaUipc")
target_link_libraries(EnvironmentContract PRIVATE PyrrhaCore)
add_test(NAME core.environment_contract
    COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/environment_contract.py"
            "$<TARGET_FILE:EnvironmentContract>" "${PYRRHA_TEST_PROJECT}")
if(TARGET PyrrhaCudaWorker)
    add_test(NAME physics.environment_worker
        COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/environment_contract.py"
                "$<TARGET_FILE:EnvironmentContract>" "${PYRRHA_TEST_PROJECT}"
                --worker "$<TARGET_FILE:PyrrhaCudaWorker>" --sdk "${PYRRHA_UIPC_BUILD}")
    set_tests_properties(physics.environment_worker PROPERTIES TIMEOUT 520 LABELS "cuda")
endif()

add_executable(ClipMapStudy ../Core/clip_map_study.cpp)
target_link_libraries(ClipMapStudy PRIVATE PyrrhaPoseIO)
target_include_directories(ClipMapStudy PRIVATE "${PROJECT_SOURCE_DIR}/Source/CPP/PyrrhaCore")
target_include_directories(ClipMapStudy SYSTEM PRIVATE "${PROJECT_SOURCE_DIR}/Source/CPP/ThirdParty")
target_compile_definitions(ClipMapStudy PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN)
target_compile_options(ClipMapStudy PRIVATE /bigobj)

add_executable(SubstepStudy ../Core/substep_study.cpp)
target_link_libraries(SubstepStudy PRIVATE PyrrhaCore)
target_include_directories(SubstepStudy PRIVATE "${PROJECT_SOURCE_DIR}/Source/CPP/PyrrhaCore")
target_include_directories(SubstepStudy SYSTEM PRIVATE "${PROJECT_SOURCE_DIR}/Source/CPP/ThirdParty")
target_compile_definitions(SubstepStudy PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN)
target_compile_options(SubstepStudy PRIVATE /bigobj)

add_executable(SubstepTest ../Core/substep_test.cpp)
target_link_libraries(SubstepTest PRIVATE PyrrhaCore)
target_include_directories(SubstepTest PRIVATE "${PROJECT_SOURCE_DIR}/Source/CPP/PyrrhaCore")
add_test(NAME core.substep COMMAND SubstepTest)

add_executable(ClipSweep ../Core/clip_sweep.cpp)
target_link_libraries(ClipSweep PRIVATE PyrrhaCore)
target_include_directories(ClipSweep SYSTEM PRIVATE "${PROJECT_SOURCE_DIR}/Source/CPP/ThirdParty")
target_compile_definitions(ClipSweep PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN)
target_compile_options(ClipSweep PRIVATE /bigobj)

add_executable(CoreSweep ../Core/sweep.cpp)
target_link_libraries(CoreSweep PRIVATE PyrrhaCore)
add_test(NAME core.sweep COMMAND CoreSweep)

add_executable(CorePoseFit ../Core/pose_fit.cpp)
target_link_libraries(CorePoseFit PRIVATE PyrrhaCore)
add_test(NAME core.pose_fit COMMAND CorePoseFit)

add_executable(PoseProjection ../Core/pose_projection.cpp)
target_link_libraries(PoseProjection PRIVATE PyrrhaCore)
add_test(NAME core.pose_projection COMMAND PoseProjection)

add_executable(ProximityTest ../Core/proximity_test.cpp)
target_include_directories(ProximityTest PRIVATE "${PROJECT_SOURCE_DIR}/Source/CPP/PyrrhaCore")
target_link_libraries(ProximityTest PRIVATE PyrrhaCore)
add_test(NAME core.proximity COMMAND ProximityTest)

add_executable(MeasureTarget ../Core/measure_target.cpp)
target_include_directories(MeasureTarget PRIVATE "${PROJECT_SOURCE_DIR}/Source/CPP/PyrrhaCore")
target_include_directories(MeasureTarget SYSTEM PRIVATE "${PROJECT_SOURCE_DIR}/Source/CPP/ThirdParty")
target_compile_definitions(MeasureTarget PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN)
target_link_libraries(MeasureTarget PRIVATE PyrrhaCore)
add_test(NAME core.measure_target
    COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/target_probe.py"
            "$<TARGET_FILE:MeasureTarget>" "${PYRRHA_TEST_PROJECT}")

add_executable(FitMotionProbe ../Core/fit_motion_probe.cpp)
target_link_libraries(FitMotionProbe PRIVATE PyrrhaCore)
target_include_directories(FitMotionProbe SYSTEM PRIVATE "${PROJECT_SOURCE_DIR}/Source/CPP/ThirdParty")
target_compile_definitions(FitMotionProbe PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN)

add_executable(FitPoseProbe ../Core/fit_pose_probe.cpp)
target_include_directories(FitPoseProbe PRIVATE "${PROJECT_SOURCE_DIR}/Source/CPP/PyrrhaCore")
target_link_libraries(FitPoseProbe PRIVATE PyrrhaCore)

add_executable(RefineGuard ../Core/guard_refine_test.cpp)
target_include_directories(RefineGuard PRIVATE "${PROJECT_SOURCE_DIR}/Source/CPP/PyrrhaCore")
target_link_libraries(RefineGuard PRIVATE PyrrhaCore)
add_test(NAME core.refine_guard COMMAND RefineGuard)

add_executable(GuardProbe ../Core/guard_probe.cpp)
target_include_directories(GuardProbe PRIVATE "${PROJECT_SOURCE_DIR}/Source/CPP/PyrrhaCore")
target_compile_options(GuardProbe PRIVATE /utf-8)
target_link_libraries(GuardProbe PRIVATE PyrrhaCore)

add_executable(FitProbe ../Core/fit_probe.cpp)
target_include_directories(FitProbe PRIVATE "${PROJECT_SOURCE_DIR}/Source/CPP/PyrrhaCore")
target_compile_options(FitProbe PRIVATE /utf-8)
target_link_libraries(FitProbe PRIVATE PyrrhaCore)

add_test(NAME core.pose_guard
    COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/../Core/guard_fixture.py"
            "$<TARGET_FILE:GuardProbe>" "$<TARGET_FILE:FitProbe>" "${PYRRHA_TEST_PROJECT}")
set_tests_properties(core.pose_guard PROPERTIES TIMEOUT 45)

add_executable(DrapeProbe ../Core/drape_probe.cpp)
target_include_directories(DrapeProbe PRIVATE "${PROJECT_SOURCE_DIR}/Source/CPP/PyrrhaCore")
target_link_libraries(DrapeProbe PRIVATE PyrrhaCore)
add_test(NAME core.drape_probe
    COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/../Core/drape_fixtures.py"
            "$<TARGET_FILE:DrapeProbe>" "${PYRRHA_TEST_PROJECT}")
set_tests_properties(core.drape_probe PROPERTIES TIMEOUT 20)

add_executable(ClearanceProbe ../Core/clearance_perf.cpp)
target_link_libraries(ClearanceProbe PRIVATE PyrrhaCore)

add_executable(WrapProbe ../Core/wrap_perf.cpp)
target_include_directories(WrapProbe SYSTEM PRIVATE "${PROJECT_SOURCE_DIR}/Source/CPP/ThirdParty")
target_link_libraries(WrapProbe PRIVATE PyrrhaCore)

add_executable(CoreWrapCheck ../Core/wrap_check.cpp)
target_link_libraries(CoreWrapCheck PRIVATE PyrrhaCore)
add_test(NAME core.wrap_check COMMAND CoreWrapCheck)
set_tests_properties(core.wrap_check PROPERTIES TIMEOUT 15)

add_executable(CoreWrap ../Core/wrap.cpp)
target_link_libraries(CoreWrap PRIVATE PyrrhaCore)
add_test(NAME core.wrap COMMAND CoreWrap)
set_tests_properties(core.wrap PROPERTIES TIMEOUT 15)

add_executable(CoreReach ../Core/reach.cpp)
target_link_libraries(CoreReach PRIVATE PyrrhaCore)
add_test(NAME core.reach COMMAND CoreReach)
add_executable(CoreGripContact ../Core/grip_contact.cpp)
target_link_libraries(CoreGripContact PRIVATE PyrrhaCore)
add_test(NAME core.grip_contact COMMAND CoreGripContact)
add_executable(CoreDisplay ../Core/display_check.cpp)
target_link_libraries(CoreDisplay PRIVATE PyrrhaCore)
add_test(NAME core.display COMMAND CoreDisplay)
add_executable(CoreClearance ../Core/clearance.cpp)
target_link_libraries(CoreClearance PRIVATE PyrrhaCore)
add_test(NAME core.clearance COMMAND CoreClearance)
set_tests_properties(core.clearance PROPERTIES TIMEOUT 15)

add_executable(CoreSagSupport ../Core/sag_support.cpp)
target_link_libraries(CoreSagSupport PRIVATE PyrrhaCore)
add_test(NAME core.sag_support COMMAND CoreSagSupport)
set_tests_properties(core.sag_support PROPERTIES TIMEOUT 15)

add_executable(SupportContract ../Physics/support_contract.cpp)
target_include_directories(SupportContract PRIVATE "${PROJECT_SOURCE_DIR}/Source/CPP/PyrrhaUipc")
target_link_libraries(SupportContract PRIVATE PyrrhaCore)
add_test(NAME core.moving_support COMMAND SupportContract)
