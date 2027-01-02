export const PRIORITIES = ["Low", "Normal", "High", "Urgent"] as const;

export type Priority = (typeof PRIORITIES)[number];

export type MapTarget = "pickup" | "destination";

export type DeliveryDraft = {
  pickupId: string;
  destinationId: string;
  liquid: string;
  quantity: string;
  priority: Priority;
  deadline: string;
};

export type DeliveryField = keyof DeliveryDraft;

export type AcceptedDelivery = {
  pickupId: string;
  pickupName: string;
  destinationId: string;
  destinationName: string;
  liquid: string;
  quantityMl: number;
  priority: Priority;
  deadline: string;
};

export type DeliveryStatus =
  | "Queued"
  | "Dispatched"
  | "Moving to Pickup"
  | "Awaiting Loading"
  | "In Transit"
  | "Awaiting Unloading"
  | "Completed"
  | "Paused"
  | "Failed"
  | "Cancelled";

export type MissionTransition = {
  from: DeliveryStatus | null;
  to: DeliveryStatus;
  at: string;
  reason: string | null;
};

export type DeliveryRecord = AcceptedDelivery & {
  id: string;
  createdAt: string;
  status: DeliveryStatus;
  requesterName: string;
  mine: boolean;
  resumeConfirmationRequired: boolean;
  resumesTo: DeliveryStatus | null;
  transitions: MissionTransition[];
};

export type ProposedStop = {
  position: number;
  requestId: string;
  requesterName: string;
  pickupName: string;
  destinationName: string;
  priority: Priority;
  travelSeconds: number;
  travelStatus: string;
  pickupStatus: string;
  deliveryStatus: string;
  estimatedDelivery: string | null;
  reason: string;
};

export type ProposedSchedule = {
  available: boolean;
  message: string | null;
  entries: ProposedStop[];
  reasons: string[];
};

export type DeliveryErrors = Partial<Record<DeliveryField | "requester", string>>;

const MAX_QUANTITY_ML = 5000;
const MAX_LIQUID_LENGTH = 80;

export function emptyDelivery(): DeliveryDraft {
  return {
    pickupId: "",
    destinationId: "",
    liquid: "",
    quantity: "",
    priority: "Normal",
    deadline: "",
  };
}

export function validateDelivery(
  draft: DeliveryDraft,
  stations: { id: string; name: string }[],
  now: Date,
): { ok: true; delivery: AcceptedDelivery } | { ok: false; errors: DeliveryErrors } {
  const errors: DeliveryErrors = {};
  const pickup = stations.find((station) => station.id === draft.pickupId);
  const destination = stations.find((station) => station.id === draft.destinationId);

  if (!pickup) {
    errors.pickupId = "Choose a pickup office.";
  }
  if (!destination) {
    errors.destinationId = "Choose a destination office.";
  }
  if (pickup && destination && pickup.id === destination.id) {
    errors.destinationId = "Pickup and destination must be different offices.";
  }

  const liquid = draft.liquid.trim();
  if (!liquid) {
    errors.liquid = "Enter the liquid name.";
  } else if (liquid.length > MAX_LIQUID_LENGTH) {
    errors.liquid = `Use a liquid name of ${MAX_LIQUID_LENGTH} characters or fewer.`;
  }

  if (!/^\d+$/.test(draft.quantity.trim())) {
    errors.quantity = `Enter a whole number of millilitres from 1 to ${MAX_QUANTITY_ML}.`;
  } else {
    const quantity = Number(draft.quantity.trim());
    if (quantity < 1 || quantity > MAX_QUANTITY_ML) {
      errors.quantity = `Enter a whole number of millilitres from 1 to ${MAX_QUANTITY_ML}.`;
    }
  }

  if (!PRIORITIES.includes(draft.priority)) {
    errors.priority = "Choose a priority.";
  }

  if (!draft.deadline) {
    errors.deadline = "Choose a delivery deadline.";
  } else {
    const deadline = new Date(draft.deadline);
    if (Number.isNaN(deadline.getTime())) {
      errors.deadline = "Choose a delivery deadline.";
    } else if (deadline.getTime() <= now.getTime()) {
      errors.deadline = "Choose a deadline in the future.";
    }
  }

  if (Object.keys(errors).length > 0 || !pickup || !destination) {
    return { ok: false, errors };
  }

  return {
    ok: true,
    delivery: {
      pickupId: pickup.id,
      pickupName: pickup.name,
      destinationId: destination.id,
      destinationName: destination.name,
      liquid,
      quantityMl: Number(draft.quantity.trim()),
      priority: draft.priority,
      deadline: draft.deadline,
    },
  };
}
