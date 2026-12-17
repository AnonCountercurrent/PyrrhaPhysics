set(PYRRHA_TEST_PROJECT "" CACHE PATH "Optional Maya project for integration tests")
set(maya_app_dir "${CMAKE_CURRENT_BINARY_DIR}/maya-app")
file(MAKE_DIRECTORY "${maya_app_dir}")

add_test(NAME maya.module
    COMMAND "${MAYA_LOCATION}/bin/mayapy.exe" -B
            "${CMAKE_CURRENT_SOURCE_DIR}/smoke.py"
            "${CMAKE_INSTALL_PREFIX}/PyrrhaPhysics" "${PROJECT_VERSION}"
)
set_tests_properties(maya.module PROPERTIES
    TIMEOUT 90
    ENVIRONMENT "MAYA_APP_DIR=${maya_app_dir};MAYA_MODULE_PATH=${CMAKE_INSTALL_PREFIX};MAYA_SKIP_USERSETUP_PY=1;PYTHONNOUSERSITE=1;PYRRHA_TEST_PROJECT=${PYRRHA_TEST_PROJECT}"
)
