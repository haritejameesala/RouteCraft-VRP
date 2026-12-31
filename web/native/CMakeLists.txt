cmake_minimum_required(VERSION 3.16)
project(routecraft_native LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

set(ROUTECRAFT_ROOT "${CMAKE_CURRENT_LIST_DIR}/../..")

add_library(routecraft SHARED
    "${ROUTECRAFT_ROOT}/Source/DSA/RouteObjects.cpp"
    "${ROUTECRAFT_ROOT}/Source/DSA/RoadNetworkAlgorithms.cpp"
    "${ROUTECRAFT_ROOT}/Source/DSA/RouteConstructionAlgorithms.cpp"
    "${ROUTECRAFT_ROOT}/Source/DSA/RouteImprovementAlgorithms.cpp"
    src/routecraft_c.cpp
)

target_compile_definitions(routecraft PRIVATE ROUTECRAFT_BUILD)
target_include_directories(routecraft
    PUBLIC "${CMAKE_CURRENT_LIST_DIR}/include"
    PRIVATE "${ROUTECRAFT_ROOT}/include/DSA"
)

if(MSVC)
    target_compile_options(routecraft PRIVATE /W4 /permissive-)
else()
    target_compile_options(routecraft PRIVATE -Wall -Wextra -Wpedantic)
endif()

set_target_properties(routecraft PROPERTIES
    OUTPUT_NAME routecraft
    CXX_VISIBILITY_PRESET hidden
    VISIBILITY_INLINES_HIDDEN YES
)

enable_testing()
add_executable(routecraft_dsa_tests
    "${ROUTECRAFT_ROOT}/Source/DSA/RouteCraftDsaTests.cpp"
    "${ROUTECRAFT_ROOT}/Source/DSA/RouteObjects.cpp"
    "${ROUTECRAFT_ROOT}/Source/DSA/RoadNetworkAlgorithms.cpp"
    "${ROUTECRAFT_ROOT}/Source/DSA/RouteConstructionAlgorithms.cpp"
    "${ROUTECRAFT_ROOT}/Source/DSA/RouteImprovementAlgorithms.cpp"
)
target_include_directories(routecraft_dsa_tests PRIVATE "${ROUTECRAFT_ROOT}/include/DSA")
if(MSVC)
    target_compile_options(routecraft_dsa_tests PRIVATE /W4 /permissive-)
else()
    target_compile_options(routecraft_dsa_tests PRIVATE -Wall -Wextra -Wpedantic)
endif()
add_test(NAME routecraft_dsa_tests COMMAND routecraft_dsa_tests)
