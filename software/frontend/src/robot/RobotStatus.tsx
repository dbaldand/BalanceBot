import type { RobotStatus as RobotState } from "./status";

export function RobotStatus({ status }: { status: RobotState }) {
  return (
    <section className="detail robot-status" aria-label="Robot status">
      <h3>Robot {status.connected && status.hostname ? `· ${status.hostname}` : ""}</h3>
      <dl>
        <div>
          <dt>Connection</dt>
          <dd className={status.connected ? "online" : ""}>{status.connected ? "Connected" : "Disconnected"}</dd>
        </div>
        <div>
          <dt>Battery</dt>
          <dd>{!status.connected || status.batteryPercent === null ? "Unavailable" : `${status.batteryPercent}%`}</dd>
        </div>
        <div>
          <dt>{status.position?.frameId === "odom" ? "Odometry" : "Position"}</dt>
          <dd>{formatPosition(status)}</dd>
        </div>
        <div>
          <dt>Velocity</dt>
          <dd>{formatVelocity(status)}</dd>
        </div>
        <div>
          <dt>Dock</dt>
          <dd>{status.docked == null ? "Unavailable" : status.docked ? "Docked" : "Undocked"}</dd>
        </div>
        <div>
          <dt>Wheels</dt>
          <dd>{status.wheelsEnabled == null ? "Unavailable" : status.wheelsEnabled ? "Enabled" : "Disabled"}</dd>
        </div>
        <div>
          <dt>LiDAR</dt>
          <dd>{status.scansLive == null ? "Unavailable" : status.scansLive ? "Streaming" : "No scans"}</dd>
        </div>
        <div>
          <dt>Active mission</dt>
          <dd>{formatMission(status)}</dd>
        </div>
        <div>
          <dt>Last update</dt>
          <dd>{status.connected ? formatUpdated(status.updatedAt) : "Unavailable"}</dd>
        </div>
      </dl>
    </section>
  );
}

function formatPosition(status: RobotState): string {
  const position = status.position;
  if (!status.connected || position === null) {
    return "Unavailable";
  }
  const heading = ((position.yawRad * 180) / Math.PI).toFixed(1);
  return `${position.x.toFixed(2)} m, ${position.y.toFixed(2)} m, ${heading}°`;
}

function formatVelocity(status: RobotState): string {
  const velocity = status.velocity;
  if (!status.connected || velocity === null) {
    return "Unavailable";
  }
  return `${velocity.linearMps.toFixed(2)} m/s, ${velocity.angularRadPerSec.toFixed(2)} rad/s`;
}

function formatMission(status: RobotState): string {
  const mission = status.activeMission;
  if (mission === null) {
    return "None";
  }
  return `${mission.pickupName} to ${mission.destinationName}, ${mission.status}`;
}

function formatUpdated(updatedAt: string | null): string {
  if (updatedAt === null) {
    return "Unavailable";
  }
  const time = new Date(updatedAt);
  if (Number.isNaN(time.getTime())) {
    return "Unavailable";
  }
  return time.toLocaleTimeString();
}
