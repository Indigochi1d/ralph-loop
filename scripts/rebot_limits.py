#!/usr/bin/env python3
"""Prints the reBot's joint limits in radians, for config/site.toml, from Seeed's LeRobot plugin config. LOCKED.

Run on the robot's computer in the dream environment (after `pip install "dreamlabs[rebot]"`). The example driver
reads raw motor degrees and checks them against these same limits, so radians(limit) is what read() reports.
UNVERIFIED until run on site: compare the output with the arm (and the wizard's drawing) before using it.
"""
import math

from lerobot_robot_seeed_b601.config_seeed_b601_dm_follower import SeeedB601DMFollowerConfig

MOTORS = ("shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_yaw", "wrist_roll")
cfg = SeeedB601DMFollowerConfig(port="unused")
lo = [round(math.radians(cfg.joint_limits[m][0]), 4) for m in MOTORS]
hi = [round(math.radians(cfg.joint_limits[m][1]), 4) for m in MOTORS]
print("joint_min =", lo)
print("joint_max =", hi)
