# BalanceBot Logging Format Specification

This document defines the standardized logging schema used across the **BalanceBot** software stack, hardware experiments, and benchmark trials. All team members (software, navigation, embedded control, and mechanical testing) must follow this format so logs remain comparable, reproducible, and machine-parseable.

---

## 1. Core Principles

1. **No Silent Imputation:** Missing, `null`, `NaN`, or out-of-range fields must be explicitly rejected or flagged as invalid. Never backfill missing timestamps, battery readings, or travel times with defaults or averages.
2. **UTC ISO-8601 Timestamps:** All wall-clock timestamps must use ISO-8601 format with explicit timezone offsets (e.g., `2026-12-14T12:00:00+00:00` or `Z`), paired with monotonic ROS 2 clock timestamps (`stamp_sec`, `stamp_nanosec`) where applicable.
3. **Self-Contained Trial Metadata:** Every trial log must include sufficient hardware, software, payload, and configuration metadata to reproduce the run without external guesswork.

---

## 2. Directory & File Naming Convention

Store all experimental and benchmark logs under `experiments/` using the following naming pattern:

```text
experiments/<category>/<YYYY-MM-DD>_<trial_id>_<short_descriptor>.<ext>
```

* **`<category>`:** `travel_times`, `imu_noise`, `kinematics`, `stability_trials`, or `concurrency`.
* **`<YYYY-MM-DD>`:** Date of execution in UTC or local ISO date.
* **`<trial_id>`:** Unique trial identifier (e.g., `TRIAL-20261214-001`).
* **`<ext>`:** `.json` for structured trial summaries/metadata, `.csv` for high-frequency time-series telemetry (IMU, odometry, velocity limits).

**Example:**
`experiments/travel_times/2026-12-16_TRIAL-20261216-001_office7_to_office6_empty.json`

---

## 3. Required Trial Metadata Schema (JSON)

Every trial record (`.json`) must contain the following top-level fields:

```json
{
  "trial_id": "TRIAL-20261216-001",
  "code_version": {
    "git_commit": "a1b2c3d4",
    "branch": "main",
    "dirty_working_tree": false
  },
  "timestamps": {
    "started_at": "2026-12-16T10:15:00+03:00",
    "ended_at": "2026-12-16T10:15:13.071+03:00",
    "duration_s": 13.071
  },
  "payload": {
    "status": "empty",
    "container_type": "none",
    "liquid_label": "none",
    "initial_mass_g": 0.0,
    "final_mass_g": 0.0,
    "retained_ratio": null
  },
  "battery": {
    "start_pct": 88.5,
    "end_pct": 87.9,
    "start_voltage_v": 15.8
  },
  "settings": {
    "map_file": "maps/corridor_201a_doors_closed.yaml",
    "nav2_config": "config/nav2.yaml",
    "localization_config": "config/localization.yaml",
    "max_linear_vel_mps": 0.15,
    "max_angular_vel_rps": 0.50,
    "active_stabilization_enabled": false,
    "adaptive_speed_limiter_enabled": false
  },
  "environment": {
    "location": "Corridor 201A",
    "surface": "flat_tile",
    "obstacles_present": false
  },
  "outcome": "succeeded",
  "operator_notes": "Clean run from Office 7 to Office 6; AMCL covariance nominal."
}
```

### Field Specifications & Validation Rules

| Field | Type | Required | Validation Rule / Allowed Values |
| :--- | :--- | :--- | :--- |
| `trial_id` | `string` | Yes | Non-empty unique identifier (`TRIAL-YYYYMMDD-NNN`). |
| `code_version.git_commit` | `string` | Yes | Short or full SHA from `git rev-parse HEAD` (7–40 hex chars). |
| `code_version.dirty_working_tree` | `boolean` | Yes | `true` if uncommitted changes existed during the run; `false` otherwise. |
| `timestamps.started_at` | `string` | Yes | Valid ISO-8601 timestamp with timezone. |
| `timestamps.ended_at` | `string` | Yes | Valid ISO-8601 timestamp; must be $\ge$ `started_at`. |
| `timestamps.duration_s` | `number` | Yes | Finite float $\ge 0.0$. |
| `payload.status` | `string` | Yes | Enum: `"empty"` or `"loaded"`. |
| `payload.initial_mass_g` | `number` | Yes | Finite float $\ge 0.0$ (`0.0` when `status == "empty"`). |
| `payload.final_mass_g` | `number` | Yes | Finite float $\ge 0.0$ (`0.0` when `status == "empty"`). |
| `payload.retained_ratio` | `number \| null` | Yes | `null` when `empty`; `final_mass_g / initial_mass_g` in $[0.0, 1.0]$ when `loaded`. |
| `battery.start_pct` | `number` | Yes | Finite float in $[0.0, 100.0]$ read from `/battery_state`. |
| `battery.end_pct` | `number` | Yes | Finite float in $[0.0, 100.0]$ read from `/battery_state`. |
| `settings` | `object` | Yes | Must record active map, YAML config paths, velocity caps, and controller flags. |
| `outcome` | `string` | Yes | Enum: `"succeeded"`, `"failed"`, `"cancelled"`, or `"aborted"`. |
| `operator_notes` | `string` | Yes | Non-empty string describing test conditions, anomalies, or manual interventions. |

---

## 4. High-Frequency Time-Series Log Schema (CSV)

When recording continuous sensor or kinematics streams (IMU noise characterization, acceleration/braking profiles, or closed-loop stability runs), export a companion `.csv` file with the exact header below:

```csv
trial_id,timestamp_iso,ros_stamp_sec,ros_stamp_nanosec,pose_x_m,pose_y_m,pose_yaw_rad,vel_linear_mps,vel_angular_rps,cmd_linear_mps,cmd_angular_rps,base_accel_x_mps2,base_accel_y_mps2,base_accel_z_mps2,base_gyro_z_rps,payload_roll_deg,payload_pitch_deg,payload_accel_x_mps2,payload_accel_y_mps2,payload_accel_z_mps2,stability_score,speed_limit_mps,fault_flags
```

* **Unavailable Sensors:** If a sensor is intentionally disconnected during a baseline test (e.g., payload IMU detached during empty kinematics tests), leave its numeric cell empty (``) rather than writing `0.0` so zero readings are never confused with missing sensors.
* **Encoding & Delimiter:** UTF-8 encoding, comma-delimited (`,`), `\n` line endings, no trailing commas.

---

## 5. Strict Rejection Policy

Any log ingestion script, parser, or analysis notebook must **reject** a log file and raise an explicit validation error if:
1. Any required key in Section 3 is missing, empty, `NaN`, or `Infinity`.
2. `ended_at < started_at` or `duration_s < 0`.
3. `payload.status == "loaded"` but `initial_mass_g <= 0` or `final_mass_g > initial_mass_g`.
4. `battery.start_pct` or `battery.end_pct` is outside $[0.0, 100.0]$ or missing.
5. `outcome` or `payload.status` is outside the allowed enum sets.