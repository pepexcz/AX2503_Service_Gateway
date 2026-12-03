cmake_minimum_required(VERSION 3.13)
include(pico_sdk_import.cmake)
project(asg C CXX ASM)
set(CMAKE_C_STANDARD 11)
set(CMAKE_CXX_STANDARD 17)
pico_sdk_init()

add_executable(asg
    src/main.cpp
    src/rs232.cpp
    src/gateway.cpp
    src/cdc_service.cpp
    src/cdc_mgmt.cpp
    src/usb_descriptors.c
)
target_include_directories(asg PRIVATE src)
target_link_libraries(asg PRIVATE
    pico_stdlib
    hardware_uart
    hardware_watchdog
    tinyusb_device
    tinyusb_board
)
# USB stdio is intentionally disabled: both CDC ports belong to ASG.
pico_enable_stdio_usb(asg 0)
pico_enable_stdio_uart(asg 0)
pico_add_extra_outputs(asg)
