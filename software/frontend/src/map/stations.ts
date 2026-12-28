export type Station = {
  name: string;
  position: { x: number; y: number };
  orientation: { x: number; y: number; z: number; w: number };
  yaw_rad: number;
  yaw_deg: number;
};

export type StationFile = {
  map: string;
  frame_id: string;
  stations: Station[];
};

export function officeNumber(name: string, index: number): number {
  const match = name.match(/(\d+)\s*$/);
  return match ? Number(match[1]) : index + 1;
}
