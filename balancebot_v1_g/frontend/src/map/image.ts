import type { PgmImage } from "./parsePgm";

/** Clockwise quarter-turn. Pixel (column, row) lands at (height - 1 - row, column). */
export function rotateClockwise(image: PgmImage): PgmImage {
  const { width, height, rgba } = image;
  const rotated = new Uint8ClampedArray(rgba.length);
  for (let row = 0; row < height; row += 1) {
    for (let column = 0; column < width; column += 1) {
      const source = (row * width + column) * 4;
      const destX = height - 1 - row;
      const destY = column;
      const dest = (destY * height + destX) * 4;
      rotated[dest] = rgba[source];
      rotated[dest + 1] = rgba[source + 1];
      rotated[dest + 2] = rgba[source + 2];
      rotated[dest + 3] = rgba[source + 3];
    }
  }
  return { width: height, height: width, rgba: rotated };
}
