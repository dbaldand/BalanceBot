import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { fromRecordedFile, withPose } from "./editableStations.ts";
import { parsePgm } from "./parsePgm.ts";
import { assessPlacement, cellKind, gridFromImage } from "./placement.ts";
import type { StationFile } from "./stations.ts";

function readBytes(url: URL): ArrayBuffer {
  const bytes = readFileSync(fileURLToPath(url));
  return bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength) as ArrayBuffer;
}

const pgm = parsePgm(readBytes(new URL("../../../maps/corridor_201a_doors_closed.pgm", import.meta.url)));
const stations = JSON.parse(
  readFileSync(fileURLToPath(new URL("../../../maps/stations.json", import.meta.url)), "utf8"),
) as StationFile;
const grid = gridFromImage(pgm, [-12.6, -1.48, 0], 0.05, 0.65, 0.25, 0);

test("classifies the saved trinary pixels", () => {
  assert.equal(cellKind(0, 0.65, 0.25, 0), "occupied");
  assert.equal(cellKind(254, 0.65, 0.25, 0), "free");
  assert.equal(cellKind(205, 0.65, 0.25, 0), "unknown");
});

test("accepts the seven recorded offices and rejects unknown, occupied, and outside poses", () => {
  for (const station of fromRecordedFile(stations)) {
    assert.deepEqual(assessPlacement(grid, station.x, station.y), { ok: true }, station.name);
  }
  assert.equal(assessPlacement(grid, -12.575, 28.445).ok, false);
  assert.equal(assessPlacement(grid, -12.575, 28.445).reason, "unknown");
  const occupied = grid.shades.indexOf(0);
  const column = occupied % grid.width;
  const row = Math.floor(occupied / grid.width);
  const occupiedX = grid.origin[0] + (column + 0.5) * grid.resolution;
  const occupiedY = grid.origin[1] + (grid.height - row - 0.5) * grid.resolution;
  assert.equal(assessPlacement(grid, occupiedX, occupiedY).reason, "occupied");
  assert.equal(assessPlacement(grid, -100, 0).reason, "outside");
});

test("rejects a free cell whose robot footprint hits a wall", () => {
  let found = false;
  for (let row = 1; row < grid.height - 1 && !found; row += 1) {
    for (let column = 1; column < grid.width - 1 && !found; column += 1) {
      const shade = grid.shades[row * grid.width + column];
      const neighbor = grid.shades[row * grid.width + column + 1];
      if (cellKind(shade, 0.65, 0.25, 0) !== "free" || cellKind(neighbor, 0.65, 0.25, 0) !== "occupied") {
        continue;
      }
      const x = grid.origin[0] + (column + 0.5) * grid.resolution;
      const y = grid.origin[1] + (grid.height - row - 0.5) * grid.resolution;
      assert.equal(assessPlacement(grid, x, y).reason, "clearance");
      found = true;
    }
  }
  assert.equal(found, true);
});

test("marks a moved recorded station unverified and restores it when the pose matches", () => {
  const office = fromRecordedFile(stations)[0];
  const moved = withPose(office, office.x + 0.2, office.y, office.yawRad);
  assert.equal(moved.verified, false);
  assert.equal(moved.provenance, "edited");
  const restored = withPose(moved, office.x, office.y, office.yawRad);
  assert.equal(restored.verified, true);
  assert.equal(restored.provenance, "recorded");
});
