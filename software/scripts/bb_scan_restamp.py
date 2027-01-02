#!/usr/bin/env python3
"""Republish /scan with a stamp the costmaps can transform.

Raw RPLIDAR stamps are earlier than the newest rplidar_link TF, so both
Nav2 costmaps drop every scan. This node stamps each scan at the newest
odom/base TF time (or this node's clock when that is later) and publishes
/scan_nav. It does not command the robot.
"""
import rclpy
from rclpy.node import Node
from rclpy.qos import (
    QoSProfile,
    DurabilityPolicy,
    ReliabilityPolicy,
    qos_profile_sensor_data,
)
from sensor_msgs.msg import LaserScan
from tf2_msgs.msg import TFMessage


def stamp_sec(stamp):
    return stamp.sec + stamp.nanosec * 1e-9


class ScanRestamp(Node):
    def __init__(self):
        super().__init__("bb_scan_restamp")
        self.latest_tf = 0.0
        self.count = 0
        self.pub = self.create_publisher(LaserScan, "/scan_nav", qos_profile_sensor_data)
        self.create_subscription(LaserScan, "/scan", self.on_scan, qos_profile_sensor_data)
        self.create_subscription(TFMessage, "/tf", self.on_tf, 50)
        static_qos = QoSProfile(
            depth=20,
            durability=DurabilityPolicy.TRANSIENT_LOCAL,
            reliability=ReliabilityPolicy.RELIABLE,
        )
        self.create_subscription(TFMessage, "/tf_static", self.on_tf, static_qos)
        self.create_timer(5.0, self.log_rate)
        self.window = 0

    def on_tf(self, msg):
        for transform in msg.transforms:
            self.latest_tf = max(self.latest_tf, stamp_sec(transform.header.stamp))

    def on_scan(self, msg):
        now = self.get_clock().now().nanoseconds * 1e-9
        target = max(now, self.latest_tf)
        msg.header.stamp.sec = int(target)
        msg.header.stamp.nanosec = int((target - int(target)) * 1e9)
        self.pub.publish(msg)
        self.count += 1
        self.window += 1

    def log_rate(self):
        self.get_logger().info(
            f"republished {self.window} scans in 5s (total {self.count}), latest_tf={self.latest_tf:.3f}"
        )
        self.window = 0


def main():
    rclpy.init()
    node = ScanRestamp()
    try:
        rclpy.spin(node)
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
