cmake_minimum_required(VERSION 3.20)
project(xefg-rdna2-gui VERSION 0.2.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)

find_package(Qt6 6.5 REQUIRED COMPONENTS Core Gui Qml Quick QuickControls2)

qt_add_executable(xefg-rdna2-gui
    src/main.cpp
    src/backend.cpp
    src/backend.h
)

qt_add_resources(xefg-rdna2-gui "gui_qml"
    PREFIX "/"
    BASE qml
    FILES qml/Main.qml
)

target_link_libraries(xefg-rdna2-gui PRIVATE
    Qt6::Core
    Qt6::Gui
    Qt6::Qml
    Qt6::Quick
    Qt6::QuickControls2
)

find_package(KF6Kirigami QUIET)
if(TARGET KF6::Kirigami)
    target_link_libraries(xefg-rdna2-gui PRIVATE KF6::Kirigami)
endif()

target_compile_definitions(xefg-rdna2-gui PRIVATE
    XEFG_SOURCE_ROOT="${CMAKE_CURRENT_SOURCE_DIR}/.."
)

install(TARGETS xefg-rdna2-gui RUNTIME DESTINATION bin)
