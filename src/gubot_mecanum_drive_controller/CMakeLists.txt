# Copied and adapted from diff_drive_controller (https://github.com/ros-controls/ros2_controllers)

cmake_minimum_required(VERSION 3.5)
project(gubot_mecanum_drive_controller)

# Default to C++17
if(NOT CMAKE_CXX_STANDARD)
  set(CMAKE_CXX_STANDARD 17)
  set(CMAKE_CXX_STANDARD_REQUIRED ON)
endif()

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra)
endif()

set(THIS_PACKAGE_INCLUDE_DEPENDS
    controller_interface
    generate_parameter_library
    geometry_msgs
    hardware_interface
    nav_msgs
    pluginlib
    rclcpp
    rclcpp_lifecycle
    rcpputils
    realtime_tools
    std_msgs
    std_srvs
    tf2
    tf2_msgs
)

find_package(ament_cmake REQUIRED)
foreach(Dependency IN ITEMS ${THIS_PACKAGE_INCLUDE_DEPENDS})
  find_package(${Dependency} REQUIRED)
endforeach()

generate_parameter_library(mecanum_drive_controller_parameters
  src/mecanum_drive_controller_parameter.yaml
)

add_library(gubot_mecanum_drive_controller SHARED
  src/mecanum_drive_controller.cpp
  src/odometry.cpp
  src/speed_limiter.cpp
)
target_include_directories(gubot_mecanum_drive_controller PUBLIC
  $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
  $<INSTALL_INTERFACE:include/gubot_mecanum_drive_controller>
)
target_link_libraries(gubot_mecanum_drive_controller PUBLIC mecanum_drive_controller_parameters)
ament_target_dependencies(gubot_mecanum_drive_controller PUBLIC ${THIS_PACKAGE_INCLUDE_DEPENDS})
# Causes the visibility macros to use dllexport rather than dllimport,
# which is appropriate when building the dll but not consuming it.
target_compile_definitions(gubot_mecanum_drive_controller PRIVATE "MECANUM_DRIVE_CONTROLLER_BUILDING_DLL")
pluginlib_export_plugin_description_file(controller_interface mecanum_drive_plugin.xml)

install(
  DIRECTORY include/
  DESTINATION include/gubot_mecanum_drive_controller
)

install(TARGETS gubot_mecanum_drive_controller mecanum_drive_controller_parameters
  EXPORT export_gubot_mecanum_drive_controller
  RUNTIME DESTINATION bin
  ARCHIVE DESTINATION lib
  LIBRARY DESTINATION lib
)

ament_export_targets(export_gubot_mecanum_drive_controller HAS_LIBRARY_TARGET)
ament_export_dependencies(${THIS_PACKAGE_INCLUDE_DEPENDS})

if(BUILD_TESTING)
  find_package(ament_lint_auto REQUIRED)
  ament_lint_auto_find_test_dependencies()

  find_package(ament_cmake_gmock REQUIRED)

  ament_add_gmock(test_speed_limiter test/test_speed_limiter.cpp)
  target_link_libraries(test_speed_limiter gubot_mecanum_drive_controller)

  ament_add_gmock(test_odometry test/test_odometry.cpp)
  target_link_libraries(test_odometry gubot_mecanum_drive_controller)

  ament_add_gmock(test_mecanum_drive_controller test/test_mecanum_drive_controller.cpp)
  target_link_libraries(test_mecanum_drive_controller gubot_mecanum_drive_controller)
  ament_target_dependencies(
    test_mecanum_drive_controller
    geometry_msgs hardware_interface lifecycle_msgs rclcpp)
endif()

ament_package()
