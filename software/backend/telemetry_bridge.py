"""Run locally with python telemetry_bridge.py ubuntu@HOST [--host-key-alias SAVED_HOST]."""
import argparse
import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile

# Sent in memory over SSH. No files, commands to the base, or ROS publishers.
READER = """
import json, math, socket, time
import rclpy
from rclpy.qos import qos_profile_sensor_data
from irobot_create_msgs.msg import DockStatus, WheelStatus
from sensor_msgs.msg import BatteryState, LaserScan
from nav_msgs.msg import Odometry
from tf2_ros import Buffer, TransformListener

rclpy.init()
node = rclpy.create_node('balancebot_dashboard', enable_rosout=False, start_parameter_services=False)
tf = Buffer()
listener = TransformListener(tf, node)
latest = {}
def listen(topic, kind):
    node.create_subscription(kind, topic, lambda msg: latest.update({topic: (time.monotonic(), msg)}), qos_profile_sensor_data)

def recent(topic, ttl=3):
    stamp, msg = latest.get(topic, (0, None))
    return msg if time.monotonic() - stamp < ttl else None

def position(p, q, frame):
    yaw = math.atan2(2*(q.w*q.z+q.x*q.y), 1-2*(q.y*q.y+q.z*q.z))
    return dict(x=p.x, y=p.y, yawRad=yaw, frameId=frame)

def emit():
    odom = recent('/odom', 2)
    if odom is None:
        return
    pose = odom.pose.pose
    pos = position(pose.position, pose.orientation, odom.header.frame_id)
    if tf.can_transform('map','base_link',rclpy.time.Time()):
        tr = tf.lookup_transform('map','base_link',rclpy.time.Time())
        if abs(node.get_clock().now().nanoseconds-rclpy.time.Time.from_msg(tr.header.stamp).nanoseconds)<2e9:
            pos = position(tr.transform.translation, tr.transform.rotation, 'map')
    battery = recent('/battery_state', 12)
    dock = recent('/dock_status', 5)
    wheels = recent('/wheel_status')
    twist = odom.twist.twist
    data = dict(hostname=socket.gethostname(), position=pos,
        velocity=dict(linearMps=twist.linear.x, angularRadPerSec=twist.angular.z),
        batteryPercent=round(battery.percentage*100) if battery and 0 <= battery.percentage <= 1 else None,
        docked=dock.is_docked if dock else None, wheelsEnabled=wheels.wheels_enabled if wheels else None,
        scansLive=recent('/scan') is not None)
    try:
        print(json.dumps(data, allow_nan=False), flush=True)
    except ValueError:
        pass

for topic, kind in [('/odom', Odometry), ('/battery_state', BatteryState), ('/dock_status', DockStatus),
                    ('/wheel_status', WheelStatus), ('/scan', LaserScan)]:
    listen(topic, kind)
node.create_timer(1.0, emit)
rclpy.spin(node)
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host")
    parser.add_argument("--host-key-alias")
    args = parser.parse_args()
    ssh = ["ssh", "-T", "-o", "StrictHostKeyChecking=yes", "-o", "UpdateHostKeys=no",
           "-o", "ConnectTimeout=8", "-o", "ServerAliveInterval=5", "-o", "ServerAliveCountMax=2"]
    if args.host_key_alias:
        ssh += ["-o", "HostKeyAlias=" + args.host_key_alias]
    command = ("source /etc/turtlebot4/setup.bash && export ROS_DOMAIN_ID=1 "
               "FASTDDS_BUILTIN_TRANSPORTS=UDPv4 && exec python3 -B -u -c " + shlex.quote(READER))
    target = Path(__file__).with_name(".telemetry.json")
    with subprocess.Popen([*ssh, "--", args.host, command], stdout=subprocess.PIPE, text=True) as proc:
        try:
            first = True
            for line in proc.stdout:
                if not line.startswith("{"):
                    continue
                sample = json.loads(line)
                with tempfile.NamedTemporaryFile(mode="w", dir=target.parent, delete=False) as output:
                    json.dump(sample, output, allow_nan=False)
                os.replace(output.name, target)
                if first:
                    print("Receiving ROS telemetry from", sample["hostname"], flush=True)
                    first = False
        finally:
            proc.terminate()
            target.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
