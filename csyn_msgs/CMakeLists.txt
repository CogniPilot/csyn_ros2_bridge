cmake_minimum_required(VERSION 3.16)
project(csyn_msgs VERSION 0.1.0 LANGUAGES C CXX)

find_package(ament_cmake REQUIRED)
find_package(Python3 REQUIRED COMPONENTS Interpreter)
find_package(rosidl_default_generators REQUIRED)

set(CSYN_SYNAPSE_FBS_DEFAULT_DIR
    "${CMAKE_CURRENT_SOURCE_DIR}/../third_party/synapse_fbs/fbs")
if(DEFINED ENV{CSYN_SYNAPSE_FBS_DIR})
  set(CSYN_SYNAPSE_FBS_DEFAULT_DIR "$ENV{CSYN_SYNAPSE_FBS_DIR}")
endif()
set(CSYN_SYNAPSE_FBS_DIR "${CSYN_SYNAPSE_FBS_DEFAULT_DIR}"
    CACHE PATH "Directory containing the synapse_fbs schemas")

if(NOT EXISTS "${CSYN_SYNAPSE_FBS_DIR}/all.fbs")
  message(FATAL_ERROR
    "synapse_fbs schemas not found at ${CSYN_SYNAPSE_FBS_DIR}. "
    "Clone with --recurse-submodules or set CSYN_SYNAPSE_FBS_DIR.")
endif()

file(GLOB SYNAPSE_FBS_SCHEMAS CONFIGURE_DEPENDS
  "${CSYN_SYNAPSE_FBS_DIR}/*.fbs")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS
  "${CMAKE_CURRENT_SOURCE_DIR}/cmake/generate_idl.py"
  ${SYNAPSE_FBS_SCHEMAS})
set(GENERATED_INTERFACE_ROOT "${CMAKE_CURRENT_BINARY_DIR}/generated")
set(GENERATED_MSG_DIR "${GENERATED_INTERFACE_ROOT}/msg")

# rosidl needs the complete interface list during CMake configuration. The
# generated files remain in the build tree and are never source artifacts.
execute_process(
  COMMAND "${Python3_EXECUTABLE}"
          "${CMAKE_CURRENT_SOURCE_DIR}/cmake/generate_idl.py"
          --schema-dir "${CSYN_SYNAPSE_FBS_DIR}"
          --output-dir "${GENERATED_MSG_DIR}"
          --package "${PROJECT_NAME}"
  RESULT_VARIABLE GENERATE_IDL_RESULT
  OUTPUT_VARIABLE GENERATE_IDL_OUTPUT
  ERROR_VARIABLE GENERATE_IDL_ERROR)
if(NOT GENERATE_IDL_RESULT EQUAL 0)
  message(FATAL_ERROR "csyn IDL generation failed:\n${GENERATE_IDL_ERROR}")
endif()
message(STATUS "${GENERATE_IDL_OUTPUT}")

file(GLOB GENERATED_IDL RELATIVE "${GENERATED_INTERFACE_ROOT}"
  "${GENERATED_MSG_DIR}/*.idl")
list(SORT GENERATED_IDL)
list(TRANSFORM GENERATED_IDL
  PREPEND "${GENERATED_INTERFACE_ROOT}:")

rosidl_generate_interfaces(${PROJECT_NAME}
  ${GENERATED_IDL})

ament_export_dependencies(rosidl_default_runtime)

if(BUILD_TESTING)
  find_package(ament_cmake_pytest REQUIRED)
  ament_add_pytest_test(test_generate_idl test/test_generate_idl.py)
endif()

ament_package()
