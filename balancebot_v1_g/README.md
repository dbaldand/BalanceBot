# Balance Bot

Office liquid-delivery software for a TurtleBot 4 (ROS 2 Jazzy, Nav2), with the corridor map, the configurations used on the robot, and the travel times measured on 10 December 2026.

The web application records delivery requests and proposes an order from measured travel times. It does not drive the robot. The nine autonomous runs below were sent on the robot with `NavigateToPose`, then stored as measurements the scheduler can read.

## Implemented and tested

These parts ran on the physical robot in corridor 201a with the doors-closed map.

- Localization used `config/localization.yaml` with `use_sim_time: false` and the saved map. The installed TurtleBot localization file was not changed.
- AMCL was initialized at the recorded office poses after the robot was placed by hand. A live LiDAR overlay, `maps/corridor_201a_doors_closed_lidar_overlay.png`, matched the saved walls before navigation started.
- Nav2 used `config/nav2.yaml`. The planner acknowledgement timeout is 1000 ms. Costmaps still subscribe to `scan`. `use_sim_time` is false. The installed Nav2 file under `/opt/ros` was not changed.
- The velocity smoother was capped at 0.15 m/s forward and backward. An absolute `/speed_limit` of 0.15 m/s was republished at 2 Hz. The monitored command was the final `/cmd_vel`, and a run was cancelled only above 0.16 m/s. Every completed run stayed at or below 0.15 m/s.
- Nine empty `NavigateToPose` goals finished with status SUCCEEDED. Office 5 to Office 6 was repeated with a small obstacle in the corridor: Nav2 made 8 recoveries, left the straight line by up to 1.12 m, and still reached Office 6. It planned around the detected obstacle. It did not drive through it.
- The immediate stop used during the tests is the hidden NavigateToPose cancel service. The collision monitor only slows the robot as the footprint approaches a return. It has no separate stop polygon.

Host ROS sessions needed `source /etc/turtlebot4/setup.bash`, `ROS_DOMAIN_ID=1`, and `FASTDDS_BUILTIN_TRANSPORTS=UDPv4`. The tested launches were:

```bash
ros2 launch turtlebot4_navigation localization.launch.py \
  use_sim_time:=false \
  params:=/home/ubuntu/balancebot_localization.yaml \
  map:=/home/ubuntu/corridor_201a_doors_closed.yaml

ros2 launch turtlebot4_navigation nav2.launch.py \
  use_sim_time:=false \
  params_file:=/home/ubuntu/balancebot_nav2.yaml
```

`config/localization.yaml` and `config/nav2.yaml` are the copies of those robot files.

### Recorded runs

All nine runs were empty. Distance is the path length of the navigation poses. The full poses, goal ids, and the obstacle-run deviation are in `experiments/navigation_runs.json`. The same durations and distances, in the form the scheduler stores, are in `experiments/travel_measurements.json`.

| Origin | Destination | Time (s) | Distance (m) | Max velocity (m/s) | Outcome |
|---|---|---:|---:|---:|---|
| Office 7 | Office 6 | 13.071 | 1.801 | 0.15 | succeeded |
| Office 6 | Office 7 | 71.246 | 2.283 | 0.15 | succeeded |
| Office 7 | Office 5 | 185.549 | 8.933 | 0.15 | succeeded |
| Office 5 | Office 4 | 135.635 | 2.197 | 0.15 | succeeded |
| Office 4 | Office 3 | 171.353 | 7.281 | 0.15 | succeeded |
| Office 3 | Office 2 | 139.518 | 2.780 | 0.15 | succeeded |
| Office 2 | Office 1 | 182.361 | 8.992 | 0.15 | succeeded |
| Office 1 | Office 5 | 166.111 | 18.157 | 0.15 | succeeded |
| Office 5 | Office 6 | 128.494 | 9.362 | 0.15 | succeeded |

The scheduler uses a successful measurement only when the direction and the payload both match. These nine empty legs are available. Every loaded cell, and every other empty pair, stays unavailable. A schedule that needs a missing leg reports insufficient travel data. Travel times are not invented.

## Implemented in software, not connected to the robot

The API and the React interface are covered by their own tests. They were not the process that sent the goals above.

- Sign-in, delivery requests, mission status changes, and administrator edits to the station overlay.
- The travel-time matrix and the proposal that orders queued requests from stored successful measurements.
- The map view for `maps/corridor_201a_doors_closed` and the seven recorded offices in `maps/stations.json`.

An empty database seeds one delivery account and one administrator account. The names and initial passwords are in `backend/auth.py`.

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m unittest test_api.py test_scheduling.py
.venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

```bash
cd frontend
npm install
npm test
npm run dev
```

The interface is at `http://127.0.0.1:5173`.

## Pending integration

- The application does not undock the robot, launch Nav2, send a navigation goal, or cancel one. `backend/robot_status.py` reports the robot as disconnected. Battery, pose, and velocity on that status are empty. The active mission shown there comes from the delivery database.
- No loaded office-to-office run has been measured, so a loaded delivery cannot yet be timed from recorded data.
- The fixed 0.15 m/s cap used on the robot is not the adaptive instability speed limit. That limiter was not part of these experiments.
- `scripts/bb_apply_nav2_fix.sh` and `scripts/bb_scan_restamp.py` were not used. They would raise the planner timeout to 2000 ms, point the costmaps at `/scan_nav`, and restamp LiDAR. On the robot, fresh scans already transformed, so the tested file keeps the 1000 ms timeout and the original `scan` topic.
- Goal progress still requires 0.5 m of motion within 10 s. That checker aborted an earlier 0.10 m/s attempt. It was left unchanged for the successful 0.15 m/s runs.
## License Proposal

To ensure open reproducibility while clearly separating executable software from written reports and diagrams, this project proposes a **dual-licensing model** (subject to final team and advisor confirmation):

* **Software & Scripts (`balancebot_v1_g/backend/`, `balancebot_v1_g/frontend/`, `balancebot_v1_g/scripts/`):** Licensed under the **Apache License 2.0 (`Apache-2.0`)**, permitting permissive reuse, modification, and distribution while providing an explicit patent grant and preserving copyright/notice headers.
* **Documentation, Maps & Experimental Data (`docs/`, `balancebot_v1_g/maps/`, `balancebot_v1_g/experiments/`, `README.md`):** Licensed under **Creative Commons Attribution 4.0 International (`CC-BY-4.0`)**, allowing academic and engineering reuse with proper attribution to the project authors.

## What is not in this folder

Dependencies, caches, the runtime SQLite database, session cookies, and robot credentials are omitted. The measured travel times are in `experiments/`.
