FROM ros:humble-ros-base-jammy@sha256:c9216ad36f6d7c69994cb192df28f6d325766dc2e0851f0c2809f438d7e5c221 AS base
SHELL ["/bin/bash", "-eo", "pipefail", "-c"]
# Explicit physical base profile. The package manifests also list Gazebo and GUI tools.
RUN test "$(dpkg --print-architecture)" = arm64 && \
    apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      libserial1 ros-humble-controller-manager ros-humble-diagnostic-updater \
      ros-humble-imu-sensor-broadcaster ros-humble-joint-state-broadcaster \
      ros-humble-rmw-cyclonedds-cpp ros-humble-robot-localization \
      ros-humble-robot-state-publisher ros-humble-ros2controlcli \
      ros-humble-teleop-twist-joy ros-humble-twist-mux ros-humble-xacro && \
    rm -rf /var/lib/apt/lists/*

FROM base AS build
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    build-essential pkg-config libserial-dev python3-colcon-common-extensions \
    ros-humble-generate-parameter-library ros-humble-realtime-tools
WORKDIR /ws
ENV CMAKE_BUILD_PARALLEL_LEVEL=2
COPY src/ src/
RUN source /opt/ros/humble/setup.bash && \
    colcon build --merge-install --executor sequential \
      --cmake-args -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF

FROM base AS runtime
RUN useradd --uid 10001 --create-home gubot
COPY --from=build /ws/install /ws/install
COPY --chmod=755 docker/pi4/entrypoint.sh /entrypoint
COPY docker/pi4/health.py /health.py
ENV RMW_IMPLEMENTATION=rmw_cyclonedds_cpp PYTHONDONTWRITEBYTECODE=1
USER gubot
WORKDIR /home/gubot
RUN /entrypoint smoke
ARG REVISION=local
LABEL org.opencontainers.image.revision=$REVISION
STOPSIGNAL SIGINT
ENTRYPOINT ["/entrypoint"]
CMD ["smoke"]
