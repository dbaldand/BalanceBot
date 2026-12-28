import type { StationFile } from "./stations";

export type RecordedPose = {
  x: number;
  y: number;
  yawRad: number;
};

export type EditableStation = {
  id: string;
  name: string;
  x: number;
  y: number;
  yawRad: number;
  verified: boolean;
  provenance: "recorded" | "added" | "edited";
  recorded?: RecordedPose;
};

export const STATION_STORAGE_KEY = "balancebot.station-edits.v1";

const POSE_EPSILON_M = 1e-4;
const YAW_EPSILON_RAD = 1e-4;

export function fromRecordedFile(file: StationFile): EditableStation[] {
  return file.stations.map((station) => ({
    id: `recorded:${station.name}`,
    name: station.name,
    x: station.position.x,
    y: station.position.y,
    yawRad: station.yaw_rad,
    verified: true,
    provenance: "recorded",
    recorded: {
      x: station.position.x,
      y: station.position.y,
      yawRad: station.yaw_rad,
    },
  }));
}

export function cloneStations(stations: EditableStation[]): EditableStation[] {
  return stations.map((station) => ({
    ...station,
    recorded: station.recorded ? { ...station.recorded } : undefined,
  }));
}

function samePose(station: EditableStation, x: number, y: number, yawRad: number): boolean {
  if (!station.recorded) {
    return false;
  }
  return (
    Math.abs(station.recorded.x - x) <= POSE_EPSILON_M &&
    Math.abs(station.recorded.y - y) <= POSE_EPSILON_M &&
    Math.abs(station.recorded.yawRad - yawRad) <= YAW_EPSILON_RAD
  );
}

export function withPose(station: EditableStation, x: number, y: number, yawRad: number): EditableStation {
  if (station.provenance === "added" || !station.recorded) {
    return { ...station, x, y, yawRad, verified: false, provenance: "added" };
  }
  const matchesRecorded = samePose(station, x, y, yawRad);
  return {
    ...station,
    x,
    y,
    yawRad,
    verified: matchesRecorded,
    provenance: matchesRecorded ? "recorded" : "edited",
  };
}

export function nextStationName(stations: EditableStation[]): string {
  const used = new Set(stations.map((station) => station.name));
  let number = stations.length + 1;
  while (used.has(`Office ${number}`)) {
    number += 1;
  }
  return `Office ${number}`;
}

function isStation(value: unknown): value is EditableStation {
  if (!value || typeof value !== "object") {
    return false;
  }
  const station = value as EditableStation;
  return (
    typeof station.id === "string" &&
    typeof station.name === "string" &&
    typeof station.x === "number" &&
    typeof station.y === "number" &&
    typeof station.yawRad === "number" &&
    typeof station.verified === "boolean" &&
    (station.provenance === "recorded" || station.provenance === "added" || station.provenance === "edited")
  );
}

export function readSavedStations(storage: Pick<Storage, "getItem">): EditableStation[] | null {
  const raw = storage.getItem(STATION_STORAGE_KEY);
  if (!raw) {
    return null;
  }
  try {
    const parsed = JSON.parse(raw) as { stations?: unknown };
    if (!Array.isArray(parsed.stations) || !parsed.stations.every(isStation)) {
      return null;
    }
    return cloneStations(parsed.stations);
  } catch {
    return null;
  }
}

export function writeSavedStations(storage: Pick<Storage, "setItem">, stations: EditableStation[]): void {
  storage.setItem(
    STATION_STORAGE_KEY,
    JSON.stringify({
      map: "corridor_201a_doors_closed.yaml",
      frameId: "map",
      stations,
    }),
  );
}
