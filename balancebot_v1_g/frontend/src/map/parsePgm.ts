export type PgmImage = {
  width: number;
  height: number;
  rgba: Uint8ClampedArray;
};

function readToken(bytes: Uint8Array, index: { value: number }): string {
  const { length } = bytes;
  while (index.value < length) {
    const byte = bytes[index.value];
    if (byte === 35) {
      while (index.value < length && bytes[index.value] !== 10) {
        index.value += 1;
      }
      continue;
    }
    if (byte === 32 || byte === 9 || byte === 10 || byte === 13) {
      index.value += 1;
      continue;
    }
    break;
  }
  const start = index.value;
  while (index.value < length) {
    const byte = bytes[index.value];
    if (byte === 32 || byte === 9 || byte === 10 || byte === 13) {
      break;
    }
    index.value += 1;
  }
  return new TextDecoder().decode(bytes.subarray(start, index.value));
}

export function parsePgm(buffer: ArrayBuffer): PgmImage {
  const bytes = new Uint8Array(buffer);
  const index = { value: 0 };
  const magic = readToken(bytes, index);
  if (magic !== "P5") {
    throw new Error(`Expected a binary P5 occupancy map, received ${magic}`);
  }
  const width = Number(readToken(bytes, index));
  const height = Number(readToken(bytes, index));
  const maxValue = Number(readToken(bytes, index));
  if (!Number.isInteger(width) || !Number.isInteger(height) || width < 1 || height < 1) {
    throw new Error("PGM dimensions are invalid");
  }
  if (maxValue !== 255) {
    throw new Error("This map viewer expects an 8-bit PGM");
  }
  if (
    index.value < bytes.length &&
    (bytes[index.value] === 10 ||
      bytes[index.value] === 13 ||
      bytes[index.value] === 32 ||
      bytes[index.value] === 9)
  ) {
    index.value += 1;
  }
  const count = width * height;
  if (bytes.length - index.value < count) {
    throw new Error("PGM pixel data is shorter than its header");
  }
  const rgba = new Uint8ClampedArray(count * 4);
  for (let pixel = 0; pixel < count; pixel += 1) {
    const shade = bytes[index.value + pixel];
    const offset = pixel * 4;
    rgba[offset] = shade;
    rgba[offset + 1] = shade;
    rgba[offset + 2] = shade;
    rgba[offset + 3] = 255;
  }
  return { width, height, rgba };
}
