# BalanceBot

## Office delivery software

The [BalanceBot web app](software/) helps operators plan drink deliveries for a TurtleBot 4. Operators select pickup and drop-off stations on the corridor 201a map, review the proposed delivery order, and track each request through completion.

- **Delivery planning.** The scheduler uses [office travel times](software/experiments/office_travel_times.csv) to compare routes. It distinguishes measured times from estimates.
- **Map and replay.** The React and TypeScript interface shows office locations and can replay a recorded trip from Office 1 to Office 2. Administrators can adjust station positions.
- **Robot status.** The optional [telemetry bridge](software/backend/telemetry_bridge.py) reads robot data over SSH. The dashboard and replay work independently of navigation. The app sends no motion commands.

The [FastAPI backend](software/backend/) stores requests and mission updates in SQLite. The [software guide](software/README.md) covers the ROS 2 Jazzy and Nav2 setup, localization, and physical robot trials.

### Run the web app locally

Install Python 3 and Node.js with npm. From the repository root, run the command for your system.

| System | Command |
| --- | --- |
| macOS, Linux, or WSL2 | `bash software/start.sh` |
| Windows PowerShell | `.\software\start.ps1` |

The launcher installs dependencies on the first run and starts both servers. Open the [dashboard](http://127.0.0.1:5173) or the [API documentation](http://127.0.0.1:8000/docs).

## Repository guide

| Directory | Contents |
| --- | --- |
| [software](software/) | Delivery dashboard, API, scheduler, maps, ROS 2 configuration and tests |
| [firmware](firmware/) | [ESP-IDF project](firmware/esp-idf/) and Arduino sketches |
| [hardware](hardware/) | Mechanical designs and wiring diagrams |
| [data](data/) | Servo test measurements |
| [docs](docs/) | [System diagrams](docs/diagrams/), [packet formats](docs/packets/), [RTOS tasks](docs/rtos-tasks/), specifications and project plans |

### Updating existing checkouts

Update saved commands that use `balancebot_v1_g/` to use `software/`. Run ESP-IDF commands from `firmware/esp-idf/` (formerly `balancebot_firmware/`). If you have a cached ESP-IDF build, use a fresh build directory after moving the project.

The [DDS profiles and domain bridge configuration](software/config/dds/) moved from the repository root. Update any external launch commands or environment variables that point to `bridge_dds.xml`, `fastdds_pc.xml` or `pc_bridge.yaml`.

## NOMA balancing platform (hardware side)

NOMA is the two-axis (roll and pitch) platform that sits on the TurtleBot 4 and keeps an open cup level.
Two DS5160 servos tilt it, and an ESP32-S3 with an MPU6050 IMU controls them.

### CAD: `hardware/cad/`

| File | What it is |
|---|---|
| `original/Part_Studio_1.stl` | Latest CAD export of the mechanism before optimization, with the two M3 servo holes realigned (13 December 2026). |
| `optimized/NOMA_optimized_v4.step` / `.stl` | Newest lightweighted version (v4): windows in the base plate and pockets under the top platform rim. |
| `optimized/NOMA_v4_base.stl`, `NOMA_v4_top.stl` | The base plate and the top platform as separate files, for printing. |
| `optimized/NOTES.md` | Changes and checks for v4. |

The base plate goes from 773 to 689 cm³ and the top platform from 149 to 142 cm³.
Compared with the earlier design, two M3 servo holes are moved 10 mm in -x (in both the original and v4).
The optimization is a 2D approximation with assumed loads and has **not** been checked with 3D FEA or a test print.

### Firmware: `firmware/`

Arduino sketches for the ESP32-S3. Servo 1 is on GPIO4, servo 2 on GPIO5, IMU SDA on GPIO8 and SCL on GPIO9.
They use the `ESP32Servo` library, and the Serial Monitor runs at 115200 baud.

| Sketch | What it does |
|---|---|
| `servo_test` | Sweeps both servos in a narrow range as a first check. |
| `servo_free` | Moves each servo by hand from the Serial Monitor. |
| `servo_neutral` | Finds and saves the level position of both servos. |
| `servo_angle_test` | Steps the servos from neutral and records the platform tilt from the IMU. |
| `level_pid` | Keeps the platform level with two PID loops (roll and pitch). First version for bench tests; control starts off. |

### Test data: `data/servo_tests/`

Servo angle tests from 11 December 2026, transcribed from screenshots of the Serial Monitor.

- **Use `run4` (servo 1) and `run5` (servo 2).** At 800 µs above neutral the measured tilt was about 9° in roll and 11° in pitch.
- `run1` is not valid (the IMU orientation was different). `run2` and `run3` are replaced by `run4` and `run5`.

### Wiring: `hardware/wiring/`

First version of the wiring diagram (battery, converters, servos, ESP32 and IMU) as PDF, PNG and SVG.
The PDF also has the checks to do before first power.

### Documents: `docs/`

- `team_plan/`: team plan and deadlines, 8 December 2026 to 5 January 2027.
- `mech411/`: MECH 411 proposal on vibration analysis and topology optimization of the platform (full, one-page and plain versions).
