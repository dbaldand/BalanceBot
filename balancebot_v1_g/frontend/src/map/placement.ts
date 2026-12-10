import type { MapOrigin } from "./coordinates";
import type { PgmImage } from "./parsePgm";

/** TurtleBot 4 radius from the project's Nav2 configuration. */
export const ROBOT_RADIUS_M = 0.175;

export type CellKind = "occupied" | "free" | "unknown";

export type PlacementRejection = "outside" | "occupied" | "unknown" | "clearance";

export type OccupancyGrid = {
  width: number;
  height: number;
  shades: Uint8Array;
  resolution: number;
  origin: MapOrigin;
  occupiedThresh: number;
  freeThresh: number;
  negate: number;
};

export function gridFromImage(
  image: PgmImage,
  origin: MapOrigin,
  resolution: number,
  occupiedThresh: number,
  freeThresh: number,
  negate: number,
): OccupancyGrid {
  const shades = new Uint8Array(image.width * image.height);
  for (let index = 0; index < shades.length; index += 1) {
    shades[index] = image.rgba[index * 4];
  }
  return {
    width: image.width,
    height: image.height,
    shades,
    resolution,
    origin,
    occupiedThresh,
    freeThresh,
    negate,
  };
}

export function occupancyProbability(shade: number, negate: number): number {
  return (negate ? shade : 255 - shade) / 255;
}

/**
 * Trinary map_saver writes unknown cells as 205. With free_thresh 0.25 that gray
 * is numerically just below the free threshold, but it is still unscanned space.
 */
export function cellKind(
  shade: number,
  occupiedThresh: number,
  freeThresh: number,
  negate: number,
): CellKind {
  if (shade === 205) {
    return "unknown";
  }
  const occupancy = occupancyProbability(shade, negate);
  if (occupancy > occupiedThresh) {
    return "occupied";
  }
  if (occupancy < freeThresh) {
    return "free";
  }
  return "unknown";
}

export function placementMessage(reason: PlacementRejection): string {
  switch (reason) {
    case "outside":
      return "That position is outside the map.";
    case "occupied":
      return "That position is on an occupied cell.";
    case "unknown":
      return "That position is in an unknown area.";
    case "clearance":
      return "The 0.175 m robot footprint does not fit in free space there.";
  }
}

function cellBounds(grid: OccupancyGrid, column: number, row: number) {
  const x0 = grid.origin[0] + column * grid.resolution;
  const y1 = grid.origin[1] + (grid.height - row) * grid.resolution;
  return { x0, x1: x0 + grid.resolution, y0: y1 - grid.resolution, y1 };
}

function circleHitsRect(
  x: number,
  y: number,
  radius: number,
  x0: number,
  x1: number,
  y0: number,
  y1: number,
): boolean {
  const closestX = Math.max(x0, Math.min(x, x1));
  const closestY = Math.max(y0, Math.min(y, y1));
  const dx = x - closestX;
  const dy = y - closestY;
  return dx * dx + dy * dy <= radius * radius;
}

export function assessPlacement(
  grid: OccupancyGrid,
  x: number,
  y: number,
  radius = ROBOT_RADIUS_M,
): { ok: true } | { ok: false; reason: PlacementRejection } {
  const minX = grid.origin[0];
  const maxX = grid.origin[0] + grid.width * grid.resolution;
  const minY = grid.origin[1];
  const maxY = grid.origin[1] + grid.height * grid.resolution;
  if (x < minX || x >= maxX || y < minY || y >= maxY) {
    return { ok: false, reason: "outside" };
  }

  const column = Math.floor((x - grid.origin[0]) / grid.resolution);
  const row = Math.floor(grid.height - (y - grid.origin[1]) / grid.resolution);
  if (column < 0 || row < 0 || column >= grid.width || row >= grid.height) {
    return { ok: false, reason: "outside" };
  }
  const centerKind = cellKind(
    grid.shades[row * grid.width + column],
    grid.occupiedThresh,
    grid.freeThresh,
    grid.negate,
  );
  if (centerKind === "occupied") {
    return { ok: false, reason: "occupied" };
  }
  if (centerKind === "unknown") {
    return { ok: false, reason: "unknown" };
  }

  if (x - radius < minX || x + radius > maxX || y - radius < minY || y + radius > maxY) {
    return { ok: false, reason: "clearance" };
  }

  const span = Math.ceil(radius / grid.resolution) + 1;
  for (let rr = row - span; rr <= row + span; rr += 1) {
    for (let cc = column - span; cc <= column + span; cc += 1) {
      if (cc < 0 || rr < 0 || cc >= grid.width || rr >= grid.height) {
        continue;
      }
      const bounds = cellBounds(grid, cc, rr);
      if (!circleHitsRect(x, y, radius, bounds.x0, bounds.x1, bounds.y0, bounds.y1)) {
        continue;
      }
      const kind = cellKind(
        grid.shades[rr * grid.width + cc],
        grid.occupiedThresh,
        grid.freeThresh,
        grid.negate,
      );
      if (kind !== "free") {
        return { ok: false, reason: "clearance" };
      }
    }
  }
  return { ok: true };
}
