import assert from "node:assert/strict";
import test from "node:test";
import { emptyDelivery, validateDelivery } from "./request.ts";

const stations = [
  { id: "recorded:Office 1", name: "Office 1" },
  { id: "recorded:Office 2", name: "Office 2" },
];

const now = new Date("2026-12-10T16:00:00");

function draft(overrides: Partial<ReturnType<typeof emptyDelivery>> = {}) {
  return {
    ...emptyDelivery(),
    pickupId: "recorded:Office 1",
    destinationId: "recorded:Office 2",
    liquid: "Ethanol",
    quantity: "250",
    deadline: "2026-12-10T18:30",
    ...overrides,
  };
}

test("accepts a complete delivery request", () => {
  const result = validateDelivery(draft(), stations, now);
  assert.equal(result.ok, true);
  if (!result.ok) {
    return;
  }
  assert.equal(result.delivery.pickupName, "Office 1");
  assert.equal(result.delivery.destinationName, "Office 2");
  assert.equal(result.delivery.liquid, "Ethanol");
  assert.equal(result.delivery.quantityMl, 250);
  assert.equal(result.delivery.priority, "Normal");
});

test("requires distinct offices, a liquid, a future deadline, and a positive whole-number quantity", () => {
  const result = validateDelivery(
    draft({
      pickupId: "recorded:Office 1",
      destinationId: "recorded:Office 1",
      liquid: "   ",
      quantity: "0",
      deadline: "2026-12-10T15:00",
    }),
    stations,
    now,
  );
  assert.equal(result.ok, false);
  if (result.ok) {
    return;
  }
  assert.equal(result.errors.destinationId, "Pickup and destination must be different offices.");
  assert.equal(result.errors.liquid, "Enter the liquid name.");
  assert.equal(result.errors.quantity, "Enter a whole number of millilitres from 1 to 5000.");
  assert.equal(result.errors.deadline, "Choose a deadline in the future.");
});

test("requires a pickup office", () => {
  const result = validateDelivery(draft({ pickupId: "" }), stations, now);
  assert.equal(result.ok, false);
  if (result.ok) {
    return;
  }
  assert.equal(result.errors.pickupId, "Choose a pickup office.");
});

test("rejects a missing deadline and a fractional quantity", () => {
  const result = validateDelivery(draft({ quantity: "12.5", deadline: "" }), stations, now);
  assert.equal(result.ok, false);
  if (result.ok) {
    return;
  }
  assert.match(result.errors.quantity ?? "", /whole number/);
  assert.equal(result.errors.deadline, "Choose a delivery deadline.");
});
