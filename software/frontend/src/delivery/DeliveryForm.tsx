import { isReplayOrder, ReplayContext, ReplayStatus, useRequestReplay } from "../map/Replay";
import { useContext } from "react";
import { useState, type FormEvent } from "react";
import type { EditableStation } from "../map/editableStations";
import { stationNavigationLabel } from "../map/stationStatus";
import {
  PRIORITIES,
  type DeliveryDraft,
  type DeliveryErrors,
  type DeliveryRecord,
  type DeliveryStatus,
  type MapTarget,
  type ProposedSchedule,
} from "./request";

type DeliveryFormProps = {
  stations: EditableStation[];
  draft: DeliveryDraft;
  errors: DeliveryErrors;
  mapTarget: MapTarget;
  requests: DeliveryRecord[];
  requestsNote: string | null;
  submitting: boolean;
  notice: string | null;
  requesterName: string;
  administrator: boolean;
  onChange: (draft: DeliveryDraft) => void;
  onMapTarget: (target: MapTarget) => void;
  onSubmit: () => void;
  pendingAction: string | null;
  onDelete: (id: string) => void;
  onCancel: (id: string) => void;
  onConfirmPickup: (id: string) => void;
  onConfirmDelivery: (id: string) => void;
  onDispatch: (id: string) => void;
  onPause: (id: string) => void;
  onResume: (id: string) => void;
  onFail: (id: string, reason: string) => void;
};

function formatDeadline(value: string): string {
  const deadline = new Date(value);
  if (Number.isNaN(deadline.getTime())) {
    return value;
  }
  return deadline.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function DeliveryForm({
  stations,
  draft,
  errors,
  mapTarget,
  requests,
  requestsNote,
  submitting,
  notice,
  requesterName,
  administrator,
  onChange,
  onMapTarget,
  onSubmit,
  pendingAction,
  onDelete,
  onCancel,
  onConfirmPickup,
  onConfirmDelivery,
  onDispatch,
  onPause,
  onResume,
  onFail,
}: DeliveryFormProps) {
  const pickup = stations.find((station) => station.id === draft.pickupId) ?? null;
  const destination = stations.find((station) => station.id === draft.destinationId) ?? null;

  function update(patch: Partial<DeliveryDraft>) {
    onChange({ ...draft, ...patch });
  }

  return (
    <div className="dashboard-content">
      <aside className="panel order-form">
      <div className="panel-heading">
        <h2>New delivery</h2>
        <p className="hint">
          {mapTarget === "pickup"
            ? "Click an office on the map to set the pickup, or choose it below."
            : "Click an office on the map to set the destination, or choose it below."}
        </p>
      </div>

      <div className="legend" aria-hidden="true">
        <span>
          <i className="swatch pickup" /> Pickup
        </span>
        <span>
          <i className="swatch destination" /> Destination
        </span>
      </div>
      {notice ? <p className="placement-message">{notice}</p> : null}
      <form
        className="delivery-form"
        onSubmit={(event) => {
          event.preventDefault();
          onSubmit();
        }}
      >
        <p className="hint">Requesting as {requesterName}</p>
        <div className="map-target" role="group" aria-label="Office set by the next map click">
          <button
            type="button"
            aria-pressed={mapTarget === "pickup"}
            onClick={() => onMapTarget("pickup")}
          >
            Set pickup
          </button>
          <button
            type="button"
            aria-pressed={mapTarget === "destination"}
            onClick={() => onMapTarget("destination")}
          >
            Set destination
          </button>
        </div>
        <OfficeField
          label="Pickup office"
          value={draft.pickupId}
          stations={stations}
          error={errors.pickupId}
          station={pickup}
          onFocus={() => onMapTarget("pickup")}
          onChange={(pickupId) => update({ pickupId })}
        />
        <OfficeField
          label="Destination office"
          value={draft.destinationId}
          stations={stations}
          error={errors.destinationId}
          station={destination}
          onFocus={() => onMapTarget("destination")}
          onChange={(destinationId) => update({ destinationId })}
        />
        <label className={errors.liquid ? "field has-error" : "field"}>
          Liquid
          <input
            aria-label="Liquid name"
            value={draft.liquid}
            maxLength={80}
            onChange={(event) => update({ liquid: event.target.value })}
          />
          {errors.liquid ? <span className="field-error">{errors.liquid}</span> : null}
        </label>
        <label className={errors.quantity ? "field has-error" : "field"}>
          Quantity (mL)
          <input
            aria-label="Quantity in millilitres"
            type="number"
            inputMode="numeric"
            min={1}
            max={5000}
            step={1}
            value={draft.quantity}
            onChange={(event) => update({ quantity: event.target.value })}
          />
          {errors.quantity ? <span className="field-error">{errors.quantity}</span> : null}
        </label>
        <label className={errors.priority ? "field has-error" : "field"}>
          Priority
          <select
            aria-label="Priority"
            value={draft.priority}
            onChange={(event) => update({ priority: event.target.value as DeliveryDraft["priority"] })}
          >
            {PRIORITIES.map((priority) => (
              <option key={priority} value={priority}>
                {priority}
              </option>
            ))}
          </select>
          {errors.priority ? <span className="field-error">{errors.priority}</span> : null}
        </label>
        <label className={errors.deadline ? "field has-error" : "field"}>
          Delivery deadline
          <input
            aria-label="Delivery deadline"
            type="datetime-local"
            value={draft.deadline}
            onChange={(event) => update({ deadline: event.target.value })}
          />
          {errors.deadline ? <span className="field-error">{errors.deadline}</span> : null}
        </label>
        <button type="submit" className="primary" disabled={submitting}>
          Submit request
        </button>
      </form>
      </aside>
      <section className="request-list queue" aria-label={administrator ? "Shared request queue" : "My orders"}>
        <h3>{administrator ? "Orders" : "My orders"} <span className="count">{requests.length}</span></h3>
        {requestsNote ? <p className="placement-message">{requestsNote}</p> : null}
        {requests.length === 0 ? (
          <p className="hint">No delivery requests yet.</p>
        ) : (
          <ol>
            {requests.map((request) => (
              <RequestCard
                key={request.id}
                request={request}
                pendingAction={pendingAction}
                onDelete={onDelete}
                onCancel={onCancel}
                onConfirmPickup={onConfirmPickup}
                onConfirmDelivery={onConfirmDelivery}
                onDispatch={onDispatch}
                onPause={onPause}
                onResume={onResume}
                onFail={onFail}
                administrator={administrator}
              />
            ))}
          </ol>
        )}
      </section>
    </div>
  );
}

export function UserSchedule({ schedule, requests }: { schedule: ProposedSchedule; requests: DeliveryRecord[] }) {
  const preview = useContext(ReplayContext);
  const mine = new Map(requests.map((request) => [request.id, request]));
  const entries = schedule.entries.filter((entry) => mine.has(entry.requestId));
  return (
    <section className="request-list personal-schedule" aria-label="My schedule">
      <h3>My schedule <span className="count">{entries.length}</span></h3>
      {!schedule.available ? (
        <p className="hint">Delivery estimates are unavailable right now. Check My orders for status updates.</p>
      ) : entries.length === 0 ? (
        <p className="hint">Submit a request to see your queue position and estimated delivery time.</p>
      ) : (
        <ol>
          {entries.map((entry) => {
            const order = mine.get(entry.requestId)!;
            const replay = isReplayOrder(entry.requestId) ? preview : null;
            const paused = order.status === "Paused";
            return (
              <li key={entry.requestId} className="request-card">
                <p className="request-meta">
                  {replay ? <ReplayStatus remaining={replay.remaining} /> : <span className={statusClass(order.status)}>{order.status}</span>}
                  <span>Position {entry.position} of {schedule.entries.length}</span>
                  <span>{entry.priority}</span>
                </p>
                <p className="request-route">{entry.pickupName} → {entry.destinationName}</p>
                <p>{order.quantityMl} mL · {order.liquid}</p>
                {!replay && <p className="personal-eta">{paused ? "Delivery paused" : entry.estimatedDelivery
                  ? `Estimated delivery · ${formatDeadline(entry.estimatedDelivery)}` : "Awaiting estimate"}</p>}
                <p className="hint">Requested by {formatDeadline(order.deadline)}</p>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}

export function ProposedOrder({ schedule }: { schedule: ProposedSchedule }) {
  const preview = useContext(ReplayContext);
  const summary = schedule.reasons.filter((reason) => schedule.entries.every((entry) => entry.reason !== reason));
  return (
    <section className="request-list" aria-label="Proposed order">
      <h3>Proposed order <span className="count">{schedule.entries.length}</span></h3>
      {!schedule.available ? (
        <p className="hint">{schedule.message}</p>
      ) : schedule.entries.length === 0 ? (
        <p className="hint">{summary[0] ?? "No delivery requests to schedule."}</p>
      ) : (
        <>
          <ol className="proposed-order">
            {schedule.entries.map((entry) => (
              <li key={entry.requestId} className="request-card">
                <p className="request-route">{entry.requesterName || "Unknown"}</p>
                <p>
                  {entry.pickupName} to {entry.destinationName}
                </p>
                <p className="request-meta">
                  <span>{entry.priority}</span>
                  <span>{entry.travelSeconds} s travel · {entry.travelStatus}</span>
                  {preview && isReplayOrder(entry.requestId) ? <ReplayStatus remaining={preview.remaining} /> : entry.estimatedDelivery ? <span>ETA {formatDeadline(entry.estimatedDelivery)}</span> : null}
                </p>
                <details><summary>Timing details</summary><p className="hint">{entry.reason}</p></details>
              </li>
            ))}
          </ol>
          {summary.length > 0 ? (
            <details><summary>Scheduling logic</summary><ul className="schedule-reasons">
              {summary.map((reason) => (
                <li key={reason}>{reason}</li>
              ))}
            </ul></details>
          ) : null}
        </>
      )}
    </section>
  );
}

const PAUSABLE = new Set<DeliveryStatus>([
  "Dispatched",
  "Moving to Pickup",
  "Awaiting Loading",
  "In Transit",
  "Awaiting Unloading",
]);

function RequestCard({
  request,
  pendingAction,
  onDelete,
  onCancel,
  onConfirmPickup,
  onConfirmDelivery,
  onDispatch,
  onPause,
  onResume,
  onFail,
  administrator,
}: {
  request: DeliveryRecord;
  pendingAction: string | null;
  onDelete: (id: string) => void;
  onCancel: (id: string) => void;
  onConfirmPickup: (id: string) => void;
  onConfirmDelivery: (id: string) => void;
  onDispatch: (id: string) => void;
  onPause: (id: string) => void;
  onResume: (id: string) => void;
  onFail: (id: string, reason: string) => void;
  administrator: boolean;
}) {
  const [reason, setReason] = useState("");
  const [reasonError, setReasonError] = useState<string | null>(null);
  const busy = pendingAction?.startsWith(`${request.id}:`) ?? false;
  const replay = useRequestReplay(request.id);
  const canOperate = !isTerminal(request.status);

  function submitFailure(event: FormEvent) {
    event.preventDefault();
    const failureReason = reason.trim();
    if (!failureReason) {
      setReasonError("Enter a failure reason.");
      return;
    }
    setReasonError(null);
    onFail(request.id, failureReason);
  }

  return (
    <li className="request-card">
      <p className="request-route">{request.requesterName || "Unknown"}</p>
      <p>
        {request.pickupName} to {request.destinationName}
      </p>
      <p className="request-meta">
        <span>{request.priority}</span>
        <span>Deadline {formatDeadline(request.deadline)}</span>
      </p>
      <p className="request-meta">
        {replay ? <ReplayStatus remaining={replay.remaining} /> : <span className={statusClass(request.status)}>{request.status}</span>}
        <span>
          {request.quantityMl} mL {request.liquid}
        </span>
      </p>
      {administrator && request.resumeConfirmationRequired ? (
        <p className="placement-message">
          The backend restarted during {request.resumesTo}. Confirm before this mission continues.
        </p>
      ) : null}
      <MissionHistory transitions={request.transitions} />
      {administrator && (request.status === "Queued" || isTerminal(request.status)) ? (
        <button type="button" className="delete-order" disabled={busy}
          onClick={() => {
            if (window.confirm(`Delete ${request.requesterName}'s order from ${request.pickupName} to ${request.destinationName}? This permanently removes the order and its history.`)) {
              onDelete(request.id);
            }
          }}>Delete</button>
      ) : null}
      {request.mine && (request.status === "Queued" || request.status === "Awaiting Loading" || request.status === "Awaiting Unloading") ? (
        <div className="request-actions">
          {request.status === "Queued" ? (
            <button type="button" className="danger quiet" disabled={busy} onClick={() => onCancel(request.id)}>
              Cancel
            </button>
          ) : null}
          {request.status === "Awaiting Loading" ? (
            <button type="button" className="quiet" disabled={busy} onClick={() => onConfirmPickup(request.id)}>
              Confirm pickup
            </button>
          ) : null}
          {request.status === "Awaiting Unloading" ? (
            <button type="button" className="quiet" disabled={busy} onClick={() => onConfirmDelivery(request.id)}>
              Confirm delivery
            </button>
          ) : null}
        </div>
      ) : null}
      {administrator && canOperate ? (
        <div className="request-actions">
          {request.status === "Queued" ? (
            <button type="button" className="quiet" disabled={busy} onClick={() => onDispatch(request.id)}>
              Dispatch
            </button>
          ) : null}
          {PAUSABLE.has(request.status) ? (
            <button type="button" className="quiet" disabled={busy} onClick={() => onPause(request.id)}>
              Pause
            </button>
          ) : null}
          {request.status === "Paused" ? (
            <button type="button" className="quiet" disabled={busy} onClick={() => onResume(request.id)}>
              {request.resumeConfirmationRequired ? "Confirm resume" : "Resume"}
            </button>
          ) : null}
        </div>
      ) : null}
      {administrator && canOperate && (PAUSABLE.has(request.status) || request.status === "Paused") ? (
        <form className="failure-reason" onSubmit={submitFailure}>
          <label>
            Failure reason
            <input
              aria-label={`Failure reason for ${request.pickupName} to ${request.destinationName}`}
              value={reason}
              disabled={busy}
              onChange={(event) => {
                setReason(event.target.value);
                setReasonError(null);
              }}
            />
          </label>
          {reasonError ? <span className="field-error">{reasonError}</span> : null}
          <button type="submit" className="danger quiet" disabled={busy}>
            Fail
          </button>
        </form>
      ) : null}
    </li>
  );
}

function MissionHistory({ transitions }: { transitions: DeliveryRecord["transitions"] }) {
  if (!transitions?.length) {
    return null;
  }
  return (
    <details className="mission-history"><summary>History</summary>
      <ol>
        {transitions.map((transition) => (
          <li key={`${transition.at}:${transition.from ?? ""}:${transition.to}`}>
            <time dateTime={transition.at}>{formatDeadline(transition.at)}</time>
            <span>{transition.from ? `${transition.from} → ${transition.to}` : transition.to}</span>
            {transition.reason ? <span className="history-reason">{transition.reason}</span> : null}
          </li>
        ))}
      </ol>
    </details>
  );
}

function isTerminal(status: DeliveryStatus): boolean {
  return status === "Completed" || status === "Failed" || status === "Cancelled";
}

function statusClass(status: DeliveryStatus): string {
  if (status === "Completed") {
    return "tag completed";
  }
  if (status === "Failed" || status === "Cancelled") {
    return "tag cancelled";
  }
  return status === "Queued" ? "tag pending" : status === "Paused" ? "tag delayed" : "tag active";
}

function OfficeField({
  label,
  value,
  stations,
  error,
  station,
  onFocus,
  onChange,
}: {
  label: string;
  value: string;
  stations: EditableStation[];
  error?: string;
  station: EditableStation | null;
  onFocus: () => void;
  onChange: (id: string) => void;
}) {
  return (
    <label className={error ? "field has-error" : "field"}>
      {label}
      <select aria-label={label} value={value} onFocus={onFocus} onChange={(event) => onChange(event.target.value)}>
        <option value="">Choose an office</option>
        {stations.map((item) => (
          <option key={item.id} value={item.id}>
            {item.name}
          </option>
        ))}
      </select>
      {station ? <span className={station.verified ? "status recorded" : "status unverified"}>{stationNavigationLabel(station)}</span> : null}
      {error ? <span className="field-error">{error}</span> : null}
    </label>
  );
}
