# BalanceBot Backend REST API Specification

**Base URL:** `http://127.0.0.1:8000`  
**Content-Type:** `application/json`  
**Authentication:** Cookie-based session token (`balancebot_session`, `HttpOnly`, `SameSite=Lax`)  

---

## 1. Roles & Permissions

| Role | Default Account | Permissions |
| :--- | :--- | :--- |
| **`delivery`** | `delivery` / `delivery` (`Ada`) | View map, robot status, deliveries, travel matrix, and scheduling proposals; create new delivery requests (`Queued`). |
| **`administrator`** | `admin` / `admin` (`Administrator`) | All `delivery` permissions, plus transition mission states (`dispatch`, `arrived_pickup`, `loaded`, `delivered`, `cancel`, `hold`, `resume`, `fail`, `abort`, `fault`), edit station coordinates/metadata, and record travel-time measurements. |

### Common Error Responses
All error responses return a JSON object with a human-readable `detail` message:
```json
{
  "detail": "Sign in required."
}
```
* **`401 Unauthorized`**: Missing or invalid `balancebot_session` cookie (`"Sign in required."`), or invalid login credentials (`"Those credentials are not recognized."`).
* **`403 Forbidden`**: Authenticated user lacks the required role (`"You do not have permission to do that."`).
* **`404 Not Found`**: Target delivery ID or resource does not exist.
* **`409 Conflict`**: Invalid state transition or attempting to delete a station referenced by an active/queued delivery.
* **`422 Unprocessable Entity`**: Validation failure (e.g., identical pickup and destination, invalid liquid volume, malformed station list, or invalid travel measurement).

---

## 2. Authentication & Session Endpoints

### `POST /api/auth/login`
Authenticate a user and set the `balancebot_session` cookie.
* **Access:** Public
* **Request Body:**
  ```json
  {
    "username": "delivery",
    "password": "delivery"
  }
  ```
* **Response (`200 OK`):**
  ```json
  {
    "user": {
      "id": "11111111-1111-4111-8111-111111111111",
      "username": "delivery",
      "role": "delivery",
      "name": "Ada"
    }
  }
  ```
* **Errors:** `401` (`"Those credentials are not recognized."`)

### `POST /api/auth/logout`
Invalidate the active session token and clear the `balancebot_session` cookie.
* **Access:** Public / Authenticated
* **Response (`200 OK`):**
  ```json
  {
    "ok": true
  }
  ```

### `GET /api/auth/me`
Return the currently authenticated user profile.
* **Access:** Authenticated (`delivery` or `administrator`)
* **Response (`200 OK`):**
  ```json
  {
    "user": {
      "id": "11111111-1111-4111-8111-111111111111",
      "username": "delivery",
      "role": "delivery",
      "name": "Ada"
    }
  }
  ```
* **Errors:** `401`

---

## 3. Map & Station Overlay Endpoints

### `GET /api/map`
Return the corridor map metadata (`corridor_201a_doors_closed.yaml`), map dimensions, and effective office stations (merging base recorded coordinates with any saved administrator edits).
* **Access:** Authenticated (`delivery` or `administrator`)
* **Response (`200 OK`):**
  ```json
  {
    "map": "corridor_201a_doors_closed.yaml",
    "frameId": "map",
    "image": "/api/map/image",
    "resolution": 0.05,
    "origin": [-12.4, -8.2, 0.0],
    "stations": [
      {
        "id": "office_1",
        "name": "Office 1",
        "x": 1.25,
        "y": -0.40,
        "yawRad": 0.0,
        "verified": true,
        "provenance": "recorded"
      }
    ]
  }
  ```

### `GET /api/map/image`
Serve the rendered corridor map PNG (`maps/corridor_201a_doors_closed.png`).
* **Access:** Authenticated (`delivery` or `administrator`)
* **Response (`200 OK`):** Binary `image/png`

### `PUT /api/stations`
Save updated station names, coordinates, or added/edited station markers to `station_edits`. Blocks deletion of stations currently referenced by queued or active deliveries.
* **Access:** `administrator` only
* **Request Body:**
  ```json
  {
    "stations": [
      {
        "id": "office_1",
        "name": "Office 1",
        "x": 1.25,
        "y": -0.40,
        "yawRad": 0.0,
        "verified": true,
        "provenance": "edited",
        "recorded": {
          "x": 1.20,
          "y": -0.40,
          "yawRad": 0.0
        }
      }
    ]
  }
  ```
* **Response (`200 OK`):** Updated map & stations payload.
* **Errors:** `401`, `403`, `409` (station in use by an open delivery), `422` (duplicate names/IDs or invalid fields).

---

## 4. Robot Status & Telemetry Endpoints

### `GET /api/robot/status`
Return current robot connection status, pose, velocity, battery state, and active mission summary. *(Currently reports disconnected hardware telemetry until live ROS 2 bridge integration is enabled.)*
* **Access:** Authenticated (`delivery` or `administrator`)
* **Response (`200 OK`):**
  ```json
  {
    "connected": false,
    "status": "disconnected",
    "battery": null,
    "pose": null,
    "velocity": null,
    "activeMission": null
  }
  ```

---

## 5. Delivery Request & Mission Lifecycle Endpoints

### `GET /api/deliveries`
List all recorded delivery requests ordered by creation time, including their state transition history.
* **Access:** Authenticated (`delivery` or `administrator`)
* **Response (`200 OK`):**
  ```json
  {
    "deliveries": [
      {
        "id": "d3b07384-d9a0-4f5c-a3dd-9b37e9381101",
        "createdAt": "2026-12-10T14:20:00+03:00",
        "status": "Queued",
        "pickupId": "office_7",
        "pickupName": "Office 7",
        "destinationId": "office_5",
        "destinationName": "Office 5",
        "liquid": "Water",
        "quantityMl": 250,
        "priority": "normal",
        "deadline": "2026-12-10T15:00:00+03:00",
        "requesterId": "11111111-1111-4111-8111-111111111111",
        "requesterName": "Ada",
        "resumeConfirmationRequired": false,
        "transitions": [
          {
            "id": "t-001",
            "fromStatus": null,
            "toStatus": "Queued",
            "at": "2026-12-10T14:20:00+03:00",
            "reason": "Request created"
          }
        ]
      }
    ]
  }
  ```

### `POST /api/deliveries`
Submit a new liquid delivery request into the `Queued` state.
* **Access:** Authenticated (`delivery` or `administrator`)
* **Request Body:**
  ```json
  {
    "pickupId": "office_7",
    "destinationId": "office_5",
    "liquid": "Water",
    "quantityMl": 250,
    "priority": "normal",
    "deadline": "2026-12-10T15:00:00+03:00"
  }
  ```
* **Response (`201 Created`):** Created delivery object.
* **Errors:** `401`, `422` (unknown station, identical pickup/destination, invalid liquid quantity, or malformed deadline).

### `GET /api/deliveries/{delivery_id}`
Retrieve a single delivery record and its full transition audit log.
* **Access:** Authenticated (`delivery` or `administrator`)
* **Response (`200 OK`):** Delivery object.
* **Errors:** `401`, `404`

### Mission State Transition Endpoints
All mission transition endpoints accept an optional JSON body (`{"reason": "..."}`) and append an immutable record to `delivery_transitions`.
* **Access:** `administrator` only
* **Errors:** `401`, `403`, `404`, `409` (transition not allowed from current state)

| Endpoint | Allowed From State(s) | Target State | Notes |
| :--- | :--- | :--- | :--- |
| `POST /api/deliveries/{id}/dispatch` | `Queued` | `Dispatched` | Starts mission dispatch (only one active mission allowed at a time). |
| `POST /api/deliveries/{id}/arrived-pickup` | `Dispatched` | `AtPickup` | Robot reached pickup station. |
| `POST /api/deliveries/{id}/loaded` | `AtPickup` | `InTransit` | Liquid container loaded onto platform. |
| `POST /api/deliveries/{id}/delivered` | `InTransit` | `Delivered` | Terminal success state. |
| `POST /api/deliveries/{id}/cancel` | `Queued`, `Dispatched`, `AtPickup`, `Held` | `Cancelled` | Terminal cancelled state. |
| `POST /api/deliveries/{id}/hold` | `Dispatched`, `AtPickup`, `InTransit` | `Held` | Pauses mission; sets `resumeConfirmationRequired = true`. |
| `POST /api/deliveries/{id}/resume` | `Held` | Previous active state | Requires explicit operator confirmation (`{"confirmed": true}`). |
| `POST /api/deliveries/{id}/fail` | `Dispatched`, `AtPickup`, `InTransit`, `Held` | `Failed` | Terminal failure state. |
| `POST /api/deliveries/{id}/abort` | `Dispatched`, `AtPickup`, `InTransit`, `Held` | `Aborted` | Terminal operator-aborted state. |
| `POST /api/deliveries/{id}/fault` | `Dispatched`, `AtPickup`, `InTransit`, `Held` | `Faulted` | Terminal hardware/safety fault state. |

---

## 6. Travel Measurements & Scheduling Endpoints

### `GET /api/travel-measurements`
Return the $N \times N$ office-to-office travel-time matrix for both `empty` and `loaded` payload states. Unmeasured pairs return `seconds: null` and `measuredAt: null` (travel times are never invented).
* **Access:** Authenticated (`delivery` or `administrator`)
* **Response (`200 OK`):**
  ```json
  {
    "offices": [
      {"id": "office_1", "name": "Office 1"},
      {"id": "office_2", "name": "Office 2"}
    ],
    "cells": [
      {
        "originId": "office_7",
        "destinationId": "office_6",
        "payload": "empty",
        "seconds": 13.071,
        "measuredAt": "2026-12-10T11:04:12+03:00"
      },
      {
        "originId": "office_7",
        "destinationId": "office_6",
        "payload": "loaded",
        "seconds": null,
        "measuredAt": null
      }
    ]
  }
  ```

### `POST /api/travel-measurements`
Record a new station-to-station navigation run measurement.
* **Access:** `administrator` only
* **Request Body:**
  ```json
  {
    "originId": "office_7",
    "destinationId": "office_6",
    "durationSeconds": 13.071,
    "distanceM": 1.801,
    "payloadStatus": "empty",
    "measuredAt": "2026-12-10T11:04:12+03:00",
    "outcome": "succeeded"
  }
  ```
* **Response (`201 Created`):** Saved measurement object with generated `id`.
* **Errors:** `401`, `403`, `422`

### `GET /api/schedule/proposal`
Compute a proposed execution order for currently `Queued` deliveries using only successful (`outcome = 'succeeded'`) stored travel measurements matching exact direction and payload status. If any required leg lacks recorded data, the response reports insufficient travel data instead of estimating.
* **Access:** Authenticated (`delivery` or `administrator`)
* **Response (`200 OK`):**
  ```json
  {
    "available": false,
    "reason": "Insufficient measured travel data for one or more required legs.",
    "orderedDeliveries": [],
    "missingLegs": [
      {
        "originId": "office_7",
        "destinationId": "office_5",
        "payload": "loaded"
      }
    ]
  }
  ```