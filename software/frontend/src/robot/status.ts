import type { RobotMapPose } from "../map/MapView";

export type RobotPosition = RobotMapPose & { frameId: string };

export type RobotVelocity = {
  linearMps: number;
  angularRadPerSec: number;
};

export type ActiveMission = {
  id: string;
  pickupName: string;
  destinationName: string;
  status: string;
};

export type RobotStatus = {
  connected: boolean;
  hostname?: string | null;
  docked?: boolean | null;
  wheelsEnabled?: boolean | null;
  scansLive?: boolean | null;
  batteryPercent: number | null;
  position: RobotPosition | null;
  velocity: RobotVelocity | null;
  activeMission: ActiveMission | null;
  updatedAt: string | null;
};

export const DISCONNECTED_ROBOT: RobotStatus = {
  connected: false,
  batteryPercent: null,
  position: null,
  velocity: null,
  activeMission: null,
  updatedAt: null,
};

export function robotMapPose(status: RobotStatus): RobotMapPose | null {
  const position = status.position;
  if (!status.connected || position === null) {
    return null;
  }
  if (position.frameId !== "map") {
    return null;
  }
  if (![position.x, position.y, position.yawRad].every(Number.isFinite)) {
    return null;
  }
  return { x: position.x, y: position.y, yawRad: position.yawRad };
}
