#!/bin/bash
# Apply the project Nav2 fixes and restart only the Nav2 launch.
# Does not touch /opt/ros, does not command motion, does not restart turtlebot4.service.
set -u
source /etc/turtlebot4/setup.bash
export ROS_DOMAIN_ID=1
export FASTDDS_BUILTIN_TRANSPORTS=UDPv4
export PYTHONUNBUFFERED=1

YAML=/home/ubuntu/balancebot_nav2.yaml
cp -a "$YAML" /home/ubuntu/balancebot_nav2.yaml.bak.$(date +%Y%m%d%H%M%S)

python3 - << 'PY'
from pathlib import Path
path = Path("/home/ubuntu/balancebot_nav2.yaml")
text = path.read_text()
old_timeout = "    default_server_timeout: 20\n"
new_timeout = "    default_server_timeout: 2000\n"
if old_timeout not in text:
    raise SystemExit("default_server_timeout: 20 not found; file changed, aborting")
text = text.replace(old_timeout, new_timeout, 1)
text = text.replace("          topic: scan\n", "          topic: /scan_nav\n")
# Costmap TF tolerance. Declared by nav2_costmap_2d; covers the short wait
# while a restamped scan lines up with map->odom.
needle = "      robot_base_frame: base_link\n"
insert = needle + "      transform_tolerance: 1.0\n"
if text.count(needle) < 2:
    raise SystemExit(f"expected costmap robot_base_frame entries, found {text.count(needle)}")
text = text.replace(needle, insert)
header = """# balancebot project Nav2 parameters.
# The installed file /opt/ros/jazzy/share/turtlebot4_navigation/config/nav2.yaml is unchanged.
# use_sim_time is false because this is the physical robot.
# default_server_timeout is 2000 ms. The stock 20 ms expires before the planner
# action server acknowledges a goal while the Pi is busy.
# Costmaps subscribe to /scan_nav. Raw /scan stamps are earlier than the
# rplidar_link TF cache, so both costmaps were dropping every scan.
# transform_tolerance is 1.0 s on both costmaps so a fresh scan can wait briefly
# for map->odom.

"""
if not text.startswith("# balancebot project Nav2"):
    text = header + text
path.write_text(text)
print("YAML_PATCHED")
print("timeout", "2000" in text)
print("scan_nav", text.count("topic: /scan_nav"))
print("tolerance", text.count("transform_tolerance: 1.0"))
PY

echo ===DECLARED===
grep -n "transform_tolerance\|tf_buffer_duration\|default_server_timeout" /opt/ros/jazzy/include/nav2_costmap_2d/costmap_2d_ros.hpp /opt/ros/jazzy/include/nav2_bt_navigator/bt_navigator.hpp 2>/dev/null | head -20 || true

echo ===STOP_NAV2===
# Only the navigation launch we started. Leave AMCL, the base driver, and the speed publisher.
if pgrep -af "turtlebot4_navigation nav2.launch.py" >/dev/null; then
  pkill -f "turtlebot4_navigation nav2.launch.py" || true
  sleep 2
  pkill -9 -f "turtlebot4_navigation nav2.launch.py" || true
fi
# Child servers can outlive the launch if it was interrupted.
for name in bt_navigator controller_server planner_server behavior_server smoother_server waypoint_follower velocity_smoother collision_monitor dock_pose_publisher; do
  pkill -f "/opt/ros/jazzy/lib/nav2_${name#nav2_}/${name}" 2>/dev/null || true
done
pkill -f "/opt/ros/jazzy/lib/nav2_bt_navigator/bt_navigator" || true
pkill -f "/opt/ros/jazzy/lib/nav2_controller/controller_server" || true
pkill -f "/opt/ros/jazzy/lib/nav2_planner/planner_server" || true
pkill -f "/opt/ros/jazzy/lib/nav2_behaviors/behavior_server" || true
pkill -f "/opt/ros/jazzy/lib/nav2_smoother/smoother_server" || true
pkill -f "/opt/ros/jazzy/lib/nav2_waypoint_follower/waypoint_follower" || true
pkill -f "/opt/ros/jazzy/lib/nav2_velocity_smoother/velocity_smoother" || true
pkill -f "/opt/ros/jazzy/lib/nav2_collision_monitor/collision_monitor" || true
pkill -f "/home/ubuntu/bb_scan_restamp.py" || true
sleep 2
echo REMAINING
pgrep -af "nav2_|bb_scan_restamp|amcl|speed_limit" | grep -v pgrep || true

echo ===START===
nohup python3 /home/ubuntu/bb_scan_restamp.py > /tmp/bb_scan_restamp.log 2>&1 &
echo $! > /tmp/bb_scan_restamp.pid
nohup ros2 launch turtlebot4_navigation nav2.launch.py \
  use_sim_time:=false \
  params_file:=/home/ubuntu/balancebot_nav2.yaml \
  > /tmp/nav2_balancebot.log 2>&1 &
echo $! > /tmp/nav2_balancebot.pid
sleep 1
echo NAV2_PID $(cat /tmp/nav2_balancebot.pid)
echo RESTAMP_PID $(cat /tmp/bb_scan_restamp.pid)
echo STARTED
