export type OccupancyMapMeta = {
  image: string;
  mode: string;
  resolution: number;
  origin: [number, number, number];
  negate: number;
  occupiedThresh: number;
  freeThresh: number;
};

function field(text: string, key: string): string {
  const match = text.match(new RegExp(`^${key}:\\s*(.+)$`, "m"));
  if (!match) {
    throw new Error(`Map YAML is missing ${key}`);
  }
  return match[1].trim();
}

export function parseMapYaml(text: string): OccupancyMapMeta {
  const originParts = field(text, "origin")
    .replace(/[\[\]]/g, "")
    .split(",")
    .map((part) => Number(part.trim()));
  if (originParts.length !== 3 || originParts.some((value) => Number.isNaN(value))) {
    throw new Error("Map YAML origin must be [x, y, yaw]");
  }
  const resolution = Number(field(text, "resolution"));
  if (!(resolution > 0)) {
    throw new Error("Map resolution must be positive");
  }
  return {
    image: field(text, "image"),
    mode: field(text, "mode"),
    resolution,
    origin: [originParts[0], originParts[1], originParts[2]],
    negate: Number(field(text, "negate")),
    occupiedThresh: Number(field(text, "occupied_thresh")),
    freeThresh: Number(field(text, "free_thresh")),
  };
}
