#!/usr/bin/env bash
# Build the Windows checkout in a Linux-only cache and keep ROS isolated.
set -eo pipefail
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cache="$HOME/.local/share/gubot/windows-sim"
source /opt/ros/humble/setup.bash
export ROS_LOCALHOST_ONLY=1 ROS_DOMAIN_ID=181 IGN_PARTITION=gubot_windows_181 GZ_PARTITION=gubot_windows_181
export LP_NUM_THREADS=4 OMP_NUM_THREADS=2
export CMAKE_BUILD_PARALLEL_LEVEL=3 MAKEFLAGS=-j3
mkdir -p "$cache"
cd "$cache"
# Keep a second launch from registering another manager on the same ROS domain.
exec 9>simulation.lock
flock -n 9 || { echo "Gubot läuft bereits. Bitte zuerst die Simulation beenden." >&2; exit 1; }
case "${1:-run}" in
  build|start)
    mkdir -p sources
    # Only the generated mirror is refreshed. Never sync back into the checkout.
    if [[ -L sources || ! -f "$repo/src/gubot_gazebo/package.xml" ]]; then exit 1; fi
    rsync -rt --delete --exclude=.git --exclude=__pycache__ --exclude=.pio --exclude=.cache --exclude=build --exclude=install --exclude=log --exclude=.pytest_cache --exclude=.venv --exclude=.idea --exclude=.vscode "$repo/src/" sources/
    colcon build --base-paths sources --parallel-workers 3 --packages-up-to gubot_gazebo gubot_navigation
    if [[ $1 == build ]]; then exit 0; fi
    shift ;;
  run) if (( $# )); then shift; fi ;;
  *) echo 'Usage: bash scripts/sim_wsl.sh {build|start|run} [name:=value ...]' >&2; exit 2 ;;
esac
source install/setup.bash
exec ros2 launch gubot_gazebo simulation.launch.py use_camera:=true dashboard:=true navigation:=slam "$@"
