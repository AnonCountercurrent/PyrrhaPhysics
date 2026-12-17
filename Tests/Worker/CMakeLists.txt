add_test(NAME worker.version COMMAND PyrrhaWorker --version)
set_tests_properties(worker.version PROPERTIES
    PASS_REGULAR_EXPRESSION "^PyrrhaWorker ${PROJECT_VERSION}"
    TIMEOUT 10
)
