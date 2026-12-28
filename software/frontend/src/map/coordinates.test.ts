import assert from "node:assert/strict";
import test from "node:test";
import { displayHeadingRadians, displayToWorld, worldToDisplay, worldToImage } from "./coordinates.ts";

const origin = [-12.6, -1.48, 0] as const;
const resolution = 0.05;
const height = 599;

test("places recorded offices on the saved occupancy image", () => {
  const offices = [
    { name: "Office 1", x: 1.124423, y: 2.805858, column: 274.48846, row: 513.28284 },
    { name: "Office 7", x: -8.61722, y: 25.7852, column: 79.6556, row: 53.696 },
  ];
  for (const office of offices) {
    const point = worldToImage(office.x, office.y, origin, resolution, height);
    assert.ok(Math.abs(point.column - office.column) < 1e-3, office.name);
    assert.ok(Math.abs(point.row - office.row) < 1e-3, office.name);
  }
});

test("round-trips rotated display coordinates to ROS map coordinates", () => {
  const offices = [
    { x: 1.124423, y: 2.805858 },
    { x: -8.61722, y: 25.7852 },
  ];
  for (const office of offices) {
    const display = worldToDisplay(office.x, office.y, origin, resolution, height);
    const world = displayToWorld(display.x, display.y, origin, resolution, height);
    assert.ok(Math.abs(world.x - office.x) < 1e-9);
    assert.ok(Math.abs(world.y - office.y) < 1e-9);
  }
  const office1 = worldToDisplay(1.124423, 2.805858, origin, resolution, height);
  const office7 = worldToDisplay(-8.61722, 25.7852, origin, resolution, height);
  assert.ok(office7.x > office1.x);
  assert.ok(Math.abs(office7.x - office1.x) > Math.abs(office7.y - office1.y));
});

test("rotates a zero heading clockwise with the map", () => {
  assert.ok(Math.abs(displayHeadingRadians(0) - Math.PI / 2) < 1e-12);
});
