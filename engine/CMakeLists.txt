cmake_minimum_required(VERSION 3.16)
project(zphone_engine C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)

set(LINPHONE_SDK_DIR "" CACHE PATH "Path to extracted liblinphone-sdk (containing include/ and lib/)")
option(ZPHONE_OPUS_DRED "Built against custom liblinphone-sdk with libopus 1.6.1 + DRED" OFF)

add_library(zphone_engine SHARED zphone_engine.c zphone_engine.h)
target_compile_definitions(zphone_engine PRIVATE ZPHONE_ENGINE_EXPORTS)
if(ZPHONE_OPUS_DRED)
    target_compile_definitions(zphone_engine PRIVATE ZPHONE_OPUS_DRED=1)
endif()

if(WIN32)
    target_compile_definitions(zphone_engine PRIVATE _CRT_SECURE_NO_WARNINGS)
    if(NOT LINPHONE_SDK_DIR)
        message(FATAL_ERROR "Set -DLINPHONE_SDK_DIR=<path to linphone-sdk-win64>")
    endif()
    target_include_directories(zphone_engine PRIVATE "${LINPHONE_SDK_DIR}/include")
    find_library(LINPHONE_LIB NAMES linphone liblinphone PATHS "${LINPHONE_SDK_DIR}/lib" NO_DEFAULT_PATH REQUIRED)
    find_library(MEDIASTREAMER_LIB NAMES mediastreamer libmediastreamer mediastreamer2 PATHS "${LINPHONE_SDK_DIR}/lib" NO_DEFAULT_PATH REQUIRED)
    find_library(BCTOOLBOX_LIB NAMES bctoolbox libbctoolbox PATHS "${LINPHONE_SDK_DIR}/lib" NO_DEFAULT_PATH REQUIRED)
    find_library(ORTP_LIB NAMES ortp libortp PATHS "${LINPHONE_SDK_DIR}/lib" NO_DEFAULT_PATH REQUIRED)
    target_link_libraries(zphone_engine PRIVATE
        "${LINPHONE_LIB}"
        "${MEDIASTREAMER_LIB}"
        "${BCTOOLBOX_LIB}"
        "${ORTP_LIB}"
    )
    set_target_properties(zphone_engine PROPERTIES PREFIX "")
else()
    if(LINPHONE_SDK_DIR)
        target_include_directories(zphone_engine PRIVATE "${LINPHONE_SDK_DIR}/include")
        target_link_directories(zphone_engine PRIVATE "${LINPHONE_SDK_DIR}/lib")
    endif()
    target_link_libraries(zphone_engine PRIVATE linphone mediastreamer bctoolbox ortp pthread)
endif()
