# Included by the pinned SDK's project(uipc). Its CUDA OBJECT targets are
# created in a subdirectory after project(), so wait until configuration ends.
function(pyrrha_tune_cuda)
    # VS checks its CUDA anchor, but misses changes in linked OBJECT libraries.
    # Trigger a fresh device link when applying, updating or disabling the patch.
    if(CMAKE_GENERATOR MATCHES "Visual Studio")
        get_target_property(cuda_dir cuda BINARY_DIR)
        file(TOUCH_NOCREATE "${cuda_dir}/uipc_cuda_device_link_anchor.cu")
    endif()
    if(PYRRHA_STOCK_CUDA)
        return()
    endif()

    find_package(Git REQUIRED)
    set(root "${CMAKE_SOURCE_DIR}/src/backends/cuda")
    set(out "${CMAKE_BINARY_DIR}/pyrrha-cuda")
    set(patch "${CMAKE_CURRENT_FUNCTION_LIST_DIR}/UipcCuda.patch")
    set(fem finite_element/constitutions/discrete_shell_bending.cu
            finite_element/constraints/soft_position_constraint.cu
            finite_element/fem_linear_subsystem.cu
            finite_element/mas_preconditioner_engine.cu)
    set(contact inter_primitive_effect_system/constitutions/soft_vertex_stitch.cu)
    set(linear_system linear_system/global_linear_system.cu)
    set(runtime engine/advance_ipc.cu engine/sim_engine.cu)
    configure_file("${CMAKE_CURRENT_FUNCTION_LIST_DIR}/../Source/CPP/PyrrhaUipc/velocity_prediction.cuh"
                   "${out}/engine/pyrrha_velocity_prediction.cuh" COPYONLY)

    configure_file("${CMAKE_CURRENT_FUNCTION_LIST_DIR}/../Source/CPP/PyrrhaUipc/bend_memory.cuh"
                   "${out}/finite_element/constitutions/pyrrha_bend_memory.cuh" COPYONLY)
    configure_file("${CMAKE_CURRENT_FUNCTION_LIST_DIR}/../Source/CPP/PyrrhaUipc/slide.cuh"
                   "${out}/finite_element/constraints/pyrrha_slide.cuh" COPYONLY)
    configure_file("${CMAKE_CURRENT_FUNCTION_LIST_DIR}/../Source/CPP/PyrrhaUipc/stitch.cuh"
                   "${out}/inter_primitive_effect_system/constitutions/pyrrha_stitch.cuh" COPYONLY)
    # Work on disposable copies. Keep both the submodule and the generated
    # compile inputs unchanged when reconfiguring an up-to-date checkout.
    file(READ "${patch}" diff)
    file(MAKE_DIRECTORY "${out}/apply")
    file(CONFIGURE OUTPUT "${out}/changes.patch" CONTENT "@diff@" @ONLY NEWLINE_STYLE LF)
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${patch}")
    foreach(file IN LISTS fem linear_system runtime contact)
        set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${root}/${file}")
        file(READ "${root}/${file}" contents)
        file(CONFIGURE OUTPUT "${out}/apply/${file}" CONTENT "@contents@" @ONLY NEWLINE_STYLE LF)
    endforeach()
    execute_process(
        COMMAND "${CMAKE_COMMAND}" -E env "GIT_CEILING_DIRECTORIES=${out}"
                "${GIT_EXECUTABLE}" apply --whitespace=error "${out}/changes.patch"
        WORKING_DIRECTORY "${out}/apply"
        COMMAND_ERROR_IS_FATAL ANY)

    foreach(group IN ITEMS fem linear_system runtime contact)
        set(target "cuda_${group}_objects")
        get_target_property(sources "${target}" SOURCES)
        foreach(file IN LISTS ${group})
            set(old "${root}/${file}")
            set(new "${out}/${file}")
            list(FIND sources "${old}" index)
            if(index LESS 0)
                message(FATAL_ERROR "Unexpected libuipc CUDA source list for ${file}")
            endif()
            # VS CUDA can miss edits to copied .cuh dependencies. Include
            # each local header's content digest in its disposable .cu copy.
            # Unchanged kernels then keep their timestamps on reconfigure.
            set(source "${out}/apply/${file}")
            get_filename_component(dir "${file}" DIRECTORY)
            file(STRINGS "${source}" headers REGEX "^#include \"pyrrha_[a-z_]+[.]cuh\"")
            foreach(include_line IN LISTS headers)
                if("${include_line}" MATCHES "\"(pyrrha_[a-z_]+[.]cuh)\"")
                    file(SHA256 "${out}/${dir}/${CMAKE_MATCH_1}" header_key)
                    file(APPEND "${source}" "\n// ${CMAKE_MATCH_1} ${header_key}\n")
                endif()
            endforeach()
            configure_file("${source}" "${new}" COPYONLY)
            get_source_file_property(defs "${old}" TARGET_DIRECTORY "${target}" COMPILE_DEFINITIONS)
            set_property(SOURCE "${new}" TARGET_DIRECTORY "${target}" PROPERTY COMPILE_DEFINITIONS "${defs}")
            list(REMOVE_AT sources ${index})
            list(INSERT sources ${index} "${new}")
        endforeach()
        set_property(TARGET "${target}" PROPERTY SOURCES "${sources}")
    endforeach()
endfunction()

cmake_language(DEFER CALL pyrrha_tune_cuda)
