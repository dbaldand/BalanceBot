export type MapOrigin = readonly [number, number, number];

export type ImagePoint = {
  column: number;
  row: number;
};

/** ROS map origin is the lower-left corner of the image. Image row 0 is the top. */
export function worldToImage(
  x: number,
  y: number,
  origin: MapOrigin,
  resolution: number,
  height: number,
): ImagePoint {
  if (!(resolution > 0) || !Number.isFinite(height)) {
    throw new Error("Map resolution and height must be positive");
  }
  return {
    column: (x - origin[0]) / resolution,
    row: height - (y - origin[1]) / resolution,
  };
}

export type DisplayPoint = {
  x: number;
  y: number;
};

/**
 * Clockwise quarter-turn of an image point. The rotated corridor is wider than it is tall.
 * display x = sourceHeight - row, display y = column.
 */
export function worldToDisplay(
  x: number,
  y: number,
  origin: MapOrigin,
  resolution: number,
  sourceHeight: number,
): DisplayPoint {
  const image = worldToImage(x, y, origin, resolution, sourceHeight);
  return {
    x: sourceHeight - image.row,
    y: image.column,
  };
}

export function displayToWorld(
  displayX: number,
  displayY: number,
  origin: MapOrigin,
  resolution: number,
  sourceHeight: number,
): { x: number; y: number } {
  const column = displayY;
  const row = sourceHeight - displayX;
  return {
    x: origin[0] + column * resolution,
    y: origin[1] + (sourceHeight - row) * resolution,
  };
}

/** Screen rotation of a right-pointing arrow after the map's clockwise quarter-turn. */
export function displayHeadingRadians(yawRad: number): number {
  return Math.PI / 2 - yawRad;
}
