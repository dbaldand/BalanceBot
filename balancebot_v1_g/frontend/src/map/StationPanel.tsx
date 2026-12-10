import { useState } from "react";
import type { EditableStation } from "./editableStations";
import { stationNavigationLabel } from "./stationStatus";
import { RobotStatus } from "../robot/RobotStatus";
import type { RobotStatus as RobotState } from "../robot/status";

type StationPanelProps = {
  stations: EditableStation[];
  selected: EditableStation | null;
  frameId: string;
  editing: boolean;
  dirty: boolean;
  message: string | null;
  confirmDelete: boolean;
  onSelect: (id: string) => void;
  onName: (name: string) => void;
  onYaw: (yawRad: number) => void;
  onAskDelete: () => void;
  onCancelDelete: () => void;
  onConfirmDelete: () => void;
  onSave: () => void;
  onDiscard: () => void;
  confirmRestore: boolean;
  onAskRestore: () => void;
  onCancelRestore: () => void;
  onConfirmRestore: () => void;
  robot: RobotState;
};

function formatMeters(value: number): string {
  return `${value.toFixed(3)} m`;
}

function formatYaw(yawRad: number): string {
  return `${((yawRad * 180) / Math.PI).toFixed(2)}°`;
}

function toYawRad(degrees: number, recordedYaw?: number): number {
  const yawRad = (degrees * Math.PI) / 180;
  if (recordedYaw !== undefined && Math.abs(recordedYaw - yawRad) <= (0.5 * Math.PI) / 180) {
    return recordedYaw;
  }
  return yawRad;
}

export function StationPanel({
  stations,
  selected,
  frameId,
  editing,
  dirty,
  message,
  confirmDelete,
  onSelect,
  onName,
  onYaw,
  onAskDelete,
  onCancelDelete,
  onConfirmDelete,
  onSave,
  onDiscard,
  confirmRestore,
  onAskRestore,
  onCancelRestore,
  onConfirmRestore,
  robot,
}: StationPanelProps) {
  const yawDeg = selected ? (selected.yawRad * 180) / Math.PI : 0;
  const [headingDraft, setHeadingDraft] = useState<{ id: string; text: string } | null>(null);
  const headingText =
    selected && headingDraft?.id === selected.id ? headingDraft.text : yawDeg.toFixed(2);

  return (
    <aside className="panel">
      <div className="panel-heading">
        <h2>Offices</h2>
        {editing ? <p className="hint">Click free space to add a station. Drag a marker to move it.</p> : null}
      </div>
      <RobotStatus status={robot} />
      {dirty ? <p className="banner">Unsaved changes. The recorded stations file is unchanged.</p> : null}
      {message ? <p className="placement-message">{message}</p> : null}
      <div className="detail">
        {selected ? (
          <>
            {editing ? (
              <input
                className="name-input"
                aria-label="Station name"
                value={selected.name}
                onChange={(event) => onName(event.target.value)}
              />
            ) : (
              <h3>{selected.name}</h3>
            )}
            <p className={selected.verified ? "status recorded" : "status unverified"}>
              {stationNavigationLabel(selected)}
            </p>
            <dl>
              <div>
                <dt>x</dt>
                <dd>{formatMeters(selected.x)}</dd>
              </div>
              <div>
                <dt>y</dt>
                <dd>{formatMeters(selected.y)}</dd>
              </div>
              <div>
                <dt>yaw</dt>
                <dd>{formatYaw(selected.yawRad)}</dd>
              </div>
              <div>
                <dt>frame</dt>
                <dd>{frameId}</dd>
              </div>
            </dl>
            {editing ? (
              <label className="yaw-control">
                <span className="yaw-label">
                  Heading
                  <input
                    type="number"
                    aria-label="Heading degrees"
                    min={-180}
                    max={180}
                    step={0.01}
                    value={headingText}
                    onChange={(event) => {
                      setHeadingDraft({ id: selected.id, text: event.target.value });
                      const degrees = Number(event.target.value);
                      if (Number.isFinite(degrees)) {
                        onYaw(toYawRad(degrees, selected.recorded?.yawRad));
                      }
                    }}
                    onBlur={() => setHeadingDraft(null)}
                  />
                </span>
                <input
                  type="range"
                  min={-180}
                  max={180}
                  step={0.5}
                  aria-label="Station heading"
                  value={yawDeg}
                  onChange={(event) => onYaw(toYawRad(Number(event.target.value), selected.recorded?.yawRad))}
                />
              </label>
            ) : null}
            {editing ? (
              confirmDelete ? (
                <div className="confirm">
                  <p>Delete {selected.name}? This does not change the recorded stations file.</p>
                  <div className="row">
                    <button type="button" className="danger" onClick={onConfirmDelete}>
                      Delete
                    </button>
                    <button type="button" onClick={onCancelDelete}>
                      Cancel
                    </button>
                  </div>
                </div>
              ) : (
                <button type="button" className="danger quiet" onClick={onAskDelete}>
                  Delete station
                </button>
              )
            ) : null}
          </>
        ) : (
          <p>Select an office to see its pose.</p>
        )}
      </div>
      <ol className="office-list">
        {stations.map((station, index) => {
          const active = selected?.id === station.id;
          return (
            <li key={station.id}>
              <button
                type="button"
                className={active ? "office active" : "office"}
                aria-pressed={active}
                onClick={() => onSelect(station.id)}
              >
                <span className={station.verified ? "office-index" : "office-index unverified"}>
                  {index + 1}
                </span>
                <span className="office-name">{station.name}</span>
                <span className={station.verified ? "tag pending" : "tag"}>
                  {station.verified ? "Pending navigation validation" : "Unverified"}
                </span>
              </button>
            </li>
          );
        })}
      </ol>
      {editing ? (
        <div className="edit-actions">
          <button type="button" className="primary" onClick={onSave} disabled={!dirty}>
            Save edits
          </button>
          <button type="button" onClick={onDiscard} disabled={!dirty}>
            Discard
          </button>
          {confirmRestore ? (
            <div className="confirm">
              <p>Replace the working stations with the seven recorded offices?</p>
              <div className="row">
                <button type="button" onClick={onConfirmRestore}>
                  Restore
                </button>
                <button type="button" onClick={onCancelRestore}>
                  Cancel
                </button>
              </div>
            </div>
          ) : (
            <button type="button" onClick={onAskRestore}>
              Restore recorded
            </button>
          )}
        </div>
      ) : null}
    </aside>
  );
}
