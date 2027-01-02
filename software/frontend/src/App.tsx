import { isReplayOrder, ReplayContext, ReplayStatus, useReplay } from "./map/Replay";
import { Brand } from "./Brand";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import mapPgmUrl from "../../maps/corridor_201a_doors_closed.pgm?url";
import mapYamlText from "../../maps/corridor_201a_doors_closed.yaml?raw";
import stationFile from "../../maps/stations.json";
import {
  cloneStations,
  fromRecordedFile,
  nextStationName,
  withPose,
  type EditableStation,
} from "./map/editableStations";
import { rotateClockwise } from "./map/image";
import { MapView, resetMapView } from "./map/MapView";
import { parseMapYaml } from "./map/parseMapYaml";
import { parsePgm, type PgmImage } from "./map/parsePgm";
import { assessPlacement, gridFromImage, placementMessage } from "./map/placement";
import { StationPanel } from "./map/StationPanel";
import type { StationFile } from "./map/stations";
import { LoginForm } from "./auth/LoginForm";
import { roleLabel, type SessionUser } from "./auth/session";
import { RobotStatus as RobotPanel } from "./robot/RobotStatus";
import { DeliveryForm, ProposedOrder, UserSchedule } from "./delivery/DeliveryForm";
import { DISCONNECTED_ROBOT, robotMapPose, type RobotStatus } from "./robot/status";
import {
  emptyDelivery,
  validateDelivery,
  type DeliveryDraft,
  type DeliveryErrors,
  type DeliveryRecord,
  type MapTarget,
  type ProposedSchedule,
} from "./delivery/request";
import "./App.css";

const recordedStations = fromRecordedFile(stationFile as StationFile);

function sameStations(current: EditableStation[], incoming: EditableStation[]): boolean {
  return stationSignature(current) === stationSignature(incoming);
}

function stationSignature(stations: EditableStation[]): string {
  return stations
    .map((station) =>
      [
        station.id,
        station.name,
        station.x,
        station.y,
        station.yawRad,
        station.verified,
        station.provenance,
        station.recorded?.x ?? "",
        station.recorded?.y ?? "",
        station.recorded?.yawRad ?? "",
      ].join("|"),
    )
    .join("\n");
}

export function App() {
  const meta = useMemo(() => parseMapYaml(mapYamlText), []);
  const [sourceImage, setSourceImage] = useState<PgmImage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [stations, setStations] = useState<EditableStation[]>(() => cloneStations(recordedStations));
  const [baseline, setBaseline] = useState<EditableStation[]>(() => cloneStations(recordedStations));
  const [editing, setEditing] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [confirmRestore, setConfirmRestore] = useState(false);
  const [delivery, setDelivery] = useState<DeliveryDraft>(() => emptyDelivery());
  const [deliveryErrors, setDeliveryErrors] = useState<DeliveryErrors>({});
  const [mapTarget, setMapTarget] = useState<MapTarget>("pickup");
  const [requests, setRequests] = useState<DeliveryRecord[]>([]);
  const [schedule, setSchedule] = useState<ProposedSchedule | null>(null);
  const [mapOpen, setMapOpen] = useState(true);
  const [robot, setRobot] = useState<RobotStatus>(DISCONNECTED_ROBOT);
  const [requestsNote, setRequestsNote] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [deliveryNotice, setDeliveryNotice] = useState<string | null>(null);
  const [pendingAction, setPendingAction] = useState<string | null>(null);
  const pendingActionRef = useRef<string | null>(null);
  const dirtyRef = useRef(false);
  dirtyRef.current = dirty;
  const [user, setUser] = useState<SessionUser | null>(null);
  const [authReady, setAuthReady] = useState(false);
  const dragSnapshot = useRef<EditableStation | null>(null);

  const rotated = useMemo(() => (sourceImage ? rotateClockwise(sourceImage) : null), [sourceImage]);
  const grid = useMemo(
    () =>
      sourceImage
        ? gridFromImage(
            sourceImage,
            meta.origin,
            meta.resolution,
            meta.occupiedThresh,
            meta.freeThresh,
            meta.negate,
          )
        : null,
    [meta.freeThresh, meta.negate, meta.occupiedThresh, meta.origin, meta.resolution, sourceImage],
  );

  useEffect(() => {
    let stopped = false;
    fetch("/api/me", { credentials: "include" })
      .then(async (response) => {
        if (!response.ok) {
          return;
        }
        const account = (await response.json()) as SessionUser;
        if (!stopped) {
          setUser(account);
        }
      })
      .catch(() => undefined)
      .finally(() => {
        if (!stopped) {
          setAuthReady(true);
        }
      });
    return () => {
      stopped = true;
    };
  }, []);

  const loadSharedStations = useCallback(async (isStopped?: () => boolean) => {
    if (dirtyRef.current) {
      return;
    }
    try {
      const response = await fetch("/api/station-edits", { credentials: "include" });
      if (!response.ok) {
        return;
      }
      const payload = (await response.json()) as { edits: { stations: EditableStation[] } | null };
      if (isStopped?.() || dirtyRef.current || !payload.edits?.stations) {
        return;
      }
      const incoming = payload.edits.stations;
      setStations((current) => (sameStations(current, incoming) ? current : cloneStations(incoming)));
      setBaseline((current) => (sameStations(current, incoming) ? current : cloneStations(incoming)));
    } catch {
      return;
    }
  }, []);

  useEffect(() => {
    if (!user) {
      return;
    }
    let stopped = false;
    void loadSharedStations(() => stopped);
    return () => {
      stopped = true;
    };
  }, [user, loadSharedStations]);

  useEffect(() => {
    const controller = new AbortController();
    fetch(mapPgmUrl, { signal: controller.signal })
      .then((response) => {
        if (!response.ok) {
          throw new Error(`Could not load occupancy map (${response.status})`);
        }
        return response.arrayBuffer();
      })
      .then((buffer) => setSourceImage(parsePgm(buffer)))
      .catch((cause: unknown) => {
        if (cause instanceof DOMException && cause.name === "AbortError") {
          return;
        }
        setError(cause instanceof Error ? cause.message : "Could not load occupancy map");
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (user?.role !== "administrator") return;
    let stopped = false;
    let timer: number;
    async function refreshRobot() {
      try {
        const response = await fetch("/api/robot", {
          credentials: "include", cache: "no-store", signal: AbortSignal.timeout(3000),
        });
        const status = response.ok ? await response.json() : DISCONNECTED_ROBOT;
        if (!stopped) setRobot(status);
      } catch {
        if (!stopped) setRobot(DISCONNECTED_ROBOT);
      }
      if (!stopped) timer = window.setTimeout(refreshRobot, 1500);
    }
    void refreshRobot();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, [user]);

  useEffect(() => {
    if (!user) {
      return;
    }
    let stopped = false;

    async function loadQueue() {
      try {
        const response = await fetch("/api/deliveries", { credentials: "include" });
        if (response.status === 401) {
          if (!stopped) {
            setUser(null);
          }
          return;
        }
        if (!response.ok) {
          throw new Error("Could not load saved requests.");
        }
        const payload = (await response.json()) as { requests?: DeliveryRecord[]; schedule?: ProposedSchedule };
        if (!stopped) {
          setRequests(payload.requests ?? []);
          setSchedule(payload.schedule ?? null);
          setRequestsNote(null);
        }

      } catch {
        if (!stopped) {
          setRequestsNote("Could not load saved requests.");
        }
      }
    }

    void loadQueue();
    void loadSharedStations(() => stopped);
    const source = new EventSource("/api/deliveries/events");
    source.onmessage = () => {
      void loadQueue();
      void loadSharedStations(() => stopped);
    };
    const timer = window.setInterval(() => {
      void loadQueue();
      void loadSharedStations(() => stopped);
    }, 5000);
    return () => {
      stopped = true;
      source.close();
      window.clearInterval(timer);
    };
  }, [user, loadSharedStations]);

  useEffect(() => {
    setDelivery((current) => {
      const pickupId = stations.some((station) => station.id === current.pickupId) ? current.pickupId : "";
      const destinationId = stations.some((station) => station.id === current.destinationId)
        ? current.destinationId
        : "";
      if (pickupId === current.pickupId && destinationId === current.destinationId) {
        return current;
      }
      return { ...current, pickupId, destinationId };
    });
  }, [stations]);

  const selected = stations.find((station) => station.id === selectedId) ?? null;

  function changeDelivery(next: DeliveryDraft) {
    if (next.pickupId && next.pickupId === next.destinationId) {
      const field = next.pickupId !== delivery.pickupId ? "pickupId" : "destinationId";
      setMapTarget(field === "pickupId" ? "pickup" : "destination");
      setDeliveryNotice("Pickup and destination must be different offices.");
      return;
    }
    setDelivery(next);
    setDeliveryNotice(null);
    setDeliveryErrors((current) => {
      const errors = { ...current };
      (Object.keys(next) as (keyof DeliveryDraft)[]).forEach((field) => {
        if (next[field] !== delivery[field]) {
          delete errors[field];
        }
      });
      return errors;
    });
    if (next.pickupId && next.pickupId !== delivery.pickupId && !next.destinationId) {
      setMapTarget("destination");
    }
  }

  function assignOffice(id: string, target: MapTarget = mapTarget) {
    const field = target === "pickup" ? "pickupId" : "destinationId";
    const otherField = target === "pickup" ? "destinationId" : "pickupId";
    if (delivery[otherField] === id) {
      setDeliveryNotice("Pickup and destination must be different offices.");
      return;
    }
    setDeliveryNotice(null);
    setDelivery((current) => ({ ...current, [field]: id }));
    setDeliveryErrors((current) => {
      const next = { ...current };
      delete next.pickupId;
      delete next.destinationId;
      return next;
    });
    if (target === "pickup" && delivery.destinationId === "") {
      setMapTarget("destination");
    }
  }

  async function submitDelivery() {
    const result = validateDelivery(delivery, stations, new Date());
    if (!result.ok) {
      setDeliveryErrors(result.errors);
      return;
    }
    setSubmitting(true);
    setDeliveryNotice(null);
    try {
      const response = await fetch("/api/deliveries", {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          pickupId: result.delivery.pickupId,
          destinationId: result.delivery.destinationId,
          liquid: result.delivery.liquid,
          quantityMl: result.delivery.quantityMl,
          priority: result.delivery.priority,
          deadline: result.delivery.deadline,
        }),
      });
      const payload = (await response.json().catch(() => null)) as
        | (DeliveryRecord & { errors?: DeliveryErrors; schedule?: ProposedSchedule })
        | null;
      if (response.status === 422 && payload?.errors) {
        setDeliveryErrors(payload.errors);
        return;
      }
      if (!response.ok || !payload?.id) {
        setDeliveryNotice("Could not save the request.");
        return;
      }
      setDeliveryErrors({});
      setDelivery(emptyDelivery());
      setMapTarget("pickup");
      setRequests((current) => [payload, ...current.filter((item) => item.id !== payload.id)]);
      if (payload.schedule) {
        setSchedule(payload.schedule);
      }
      setRequestsNote(null);
    } catch {
      setDeliveryNotice("Could not save the request.");
    } finally {
      setSubmitting(false);
    }
  }

  async function changeRequest(
    id: string,
    action: "delete" | "cancel" | "confirm-pickup" | "confirm-delivery" | "dispatch" | "pause" | "resume" | "fail",
    reason?: string,
  ) {
    const key = `${id}:${action}`;
    if (pendingActionRef.current === key) {
      return;
    }
    pendingActionRef.current = key;
    setPendingAction(key);
    const failure = {
      delete: "Could not delete the order.",
      cancel: "Could not cancel the request.",
      "confirm-pickup": "Could not confirm pickup.",
      "confirm-delivery": "Could not confirm delivery.",
      dispatch: "Could not dispatch the mission.",
      pause: "Could not pause the mission.",
      resume: "Could not resume the mission.",
      fail: "Could not record the failure.",
    }[action];
    setDeliveryNotice(null);
    try {
      const deleting = action === "delete";
      const response = await fetch(`/api/deliveries/${id}${deleting ? "" : "/" + action}`, {
        method: deleting ? "DELETE" : "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: deleting ? undefined : JSON.stringify(reason === undefined ? {} : { reason }),
      });
      const payload = (await response.json().catch(() => null)) as
        | (DeliveryRecord & { message?: string; errors?: { reason?: string }; schedule?: ProposedSchedule })
        | null;
      if (!response.ok || !payload?.id) {
        setDeliveryNotice(payload?.errors?.reason ?? payload?.message ?? failure);
        return;
      }
      setRequests((current) => deleting
        ? current.filter((item) => item.id !== id)
        : current.map((item) => (item.id === payload.id ? payload : item)));
      if (payload.schedule) {
        setSchedule(payload.schedule);
      }
    } catch {
      setDeliveryNotice(failure);
    } finally {
      pendingActionRef.current = null;
      setPendingAction(null);
    }
  }

  function onMarkerSelect(id: string) {
    if (editing) {
      setSelectedId(id);
      setConfirmDelete(false);
      return;
    }
    assignOffice(id);
  }

  function rejectOrAccept(x: number, y: number): boolean {
    if (!grid) {
      return false;
    }
    const result = assessPlacement(grid, x, y);
    if (!result.ok) {
      setMessage(placementMessage(result.reason));
      return false;
    }
    setMessage(null);
    return true;
  }

  function onPlace(x: number, y: number) {
    if (!editing || !rejectOrAccept(x, y)) {
      return;
    }
    const station: EditableStation = {
      id: `added:${crypto.randomUUID()}`,
      name: nextStationName(stations),
      x,
      y,
      yawRad: 0,
      verified: false,
      provenance: "added",
    };
    setStations((current) => [...current, station]);
    setSelectedId(station.id);
    setDirty(true);
    setConfirmDelete(false);
  }

  function onMove(id: string, x: number, y: number, phase: "start" | "move" | "end") {
    if (phase === "start") {
      dragSnapshot.current = stations.find((station) => station.id === id) ?? null;
      setSelectedId(id);
      return;
    }
    if (phase === "move") {
      setStations((current) =>
        current.map((station) => (station.id === id ? { ...station, x, y } : station)),
      );
      return;
    }
    const snapshot = dragSnapshot.current;
    dragSnapshot.current = null;
    if (!snapshot || (snapshot.x === x && snapshot.y === y)) {
      return;
    }
    if (!rejectOrAccept(x, y)) {
      setStations((current) => current.map((station) => (station.id === id ? snapshot : station)));
      return;
    }
    setStations((current) =>
      current.map((station) => (station.id === id ? withPose(station, x, y, station.yawRad) : station)),
    );
    setDirty(true);
  }

  function onYaw(yawRad: number) {
    if (!selected) {
      return;
    }
    setStations((current) =>
      current.map((station) =>
        station.id === selected.id ? withPose(station, station.x, station.y, yawRad) : station,
      ),
    );
    setDirty(true);
  }

  function onName(name: string) {
    if (!selected) {
      return;
    }
    setStations((current) =>
      current.map((station) => (station.id === selected.id ? { ...station, name } : station)),
    );
    setDirty(true);
  }

  async function onSave() {
    const names = stations.map((station) => station.name.trim());
    if (names.some((name) => name.length === 0)) {
      setMessage("Every station needs a name before saving.");
      return;
    }
    if (new Set(names).size !== names.length) {
      setMessage("Station names need to be unique.");
      return;
    }
    const named = stations.map((station) => ({ ...station, name: station.name.trim() }));
    try {
      const response = await fetch("/api/station-edits", {
        method: "PUT",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ stations: named }),
      });
      if (!response.ok) {
        const payload = (await response.json().catch(() => null)) as { message?: string } | null;
        setMessage(
          response.status === 403
            ? "Only an administrator can edit stations."
            : payload?.message || "Could not save the station edits.",
        );
        return;
      }
    } catch {
      setMessage("Could not save the station edits.");
      return;
    }
    setStations(named);
    setBaseline(cloneStations(named));
    setDirty(false);
    setMessage("Edits saved. The recorded stations file was not changed.");
    setConfirmDelete(false);
    setConfirmRestore(false);
  }

  function onDiscard() {
    setStations(cloneStations(baseline));
    setDirty(false);
    setMessage(null);
    setConfirmDelete(false);
    setSelectedId((current) => (baseline.some((station) => station.id === current) ? current : null));
  }

  async function signOut() {
    await fetch("/api/logout", { method: "POST", credentials: "include" }).catch(() => undefined);
    setUser(null);
    setEditing(false);
    setRequests([]);
    setDelivery(emptyDelivery());
    setDeliveryErrors({});
    setSchedule(null);
    setRobot(DISCONNECTED_ROBOT);
    setDeliveryNotice(null);
  }

  function onRestoreRecorded() {
    setStations(cloneStations(recordedStations));
    setDirty(true);
    setConfirmRestore(false);
    setConfirmDelete(false);
    setSelectedId(null);
    setMessage("Working copy restored to the seven recorded offices. Save to keep that, or discard to undo.");
  }

  function onConfirmDelete() {
    if (!selected) {
      return;
    }
    setStations((current) => current.filter((station) => station.id !== selected.id));
    setSelectedId(null);
    setConfirmDelete(false);
    setDirty(true);
  }

  const eligible = user?.role === "delivery" && !editing && !!rotated && requests.some(r =>
    isReplayOrder(r.id) && r.mine && r.status === "Queued"
    && r.pickupId === "recorded:Office 1" && r.destinationId === "recorded:Office 2");
  const { preview, play, stop } = useReplay(eligible);

  if (!user) {
    return (
      <div className="sign-in-screen">
        {authReady ? (
          <LoginForm onSignedIn={setUser} />
        ) : (
          <p className="sign-in-status">Checking the signed-in account.</p>
        )}
      </div>
    );
  }

  const admin = user.role === "administrator";
  const visibleRequests = admin ? requests : requests.filter((request) => request.mine);

  return (
    <div className="app">
      <header className="topbar">
        <div>
          <Brand /><span className="subtitle">{admin ? "Delivery dashboard" : "My deliveries"}</span>
        </div>
        <div className="topbar-meta">
          {user?.role === "administrator" ? (
            <button
              type="button"
              className={editing ? "primary" : ""}
              onClick={() => {
                setMapOpen(true);
                setEditing((current) => !current);
                setConfirmDelete(false);
                setConfirmRestore(false);
              }}
            >
              {editing ? "Done" : "Edit stations"}
            </button>
          ) : null}
          <span>{user.role === "administrator" ? "Administrator Baldan" : `${user.name} · ${roleLabel(user.role)}`}</span>
          {user ? (
            <button type="button" onClick={() => void signOut()}>
              Log out
            </button>
          ) : null}
        </div>
      </header>
      <ReplayContext.Provider value={preview}>
      <main className={editing ? "workspace editing-layout" : "workspace"}>
        {error ? <p className="load-error">{error}</p> : null}
        <div className="overview">
          {!admin && schedule && <UserSchedule schedule={schedule} requests={visibleRequests} />}
          <section className="map-box">
            <div className="map-tools">
              <h2>Corridor 201A</h2>
              <small>{stations.length} offices{admin && ` · ${meta.resolution.toFixed(2)} m/cell`}</small>
              {mapOpen && <button type="button" onClick={resetMapView}>Reset view</button>}
              <button type="button" aria-expanded={mapOpen} aria-controls="floor-map"
                onClick={() => setMapOpen(!mapOpen)}>{mapOpen ? "Collapse map" : "Expand map"}</button>
            </div>
            {eligible && <div className="replay-controls">
              <strong>Office 1 → Office 2</strong>
              {preview && <ReplayStatus remaining={preview.remaining} />}
              <button type="button" onClick={() => {
                if (preview) stop();
                else { setMapOpen(true); play(); }
              }}>{preview ? "Close" : "View route"}</button>
            </div>}
            <div id="floor-map" hidden={!mapOpen}>
              {rotated && sourceImage ? (
                <MapView
                  image={rotated}
                  sourceHeight={sourceImage.height}
                  meta={meta}
                  stations={stations}
                  frameId="map"
                  robot={admin ? robotMapPose(robot) : null}
                  editing={editing}
                  selectedId={selectedId}
                  pickupId={delivery.pickupId || null}
                  destinationId={delivery.destinationId || null}
                  onSelect={onMarkerSelect}
                  onPlace={onPlace}
                  onMove={onMove}
                />
              ) : (
                <div className="viewport placeholder">{error ? null : "Loading occupancy map"}</div>
              )}
            </div>
          </section>
          {admin && !editing && <RobotPanel status={robot} />}
          {admin && !editing && schedule && <ProposedOrder schedule={schedule} />}
        </div>
        {admin && editing ? (
        <StationPanel
          stations={stations}
          selected={selected}
          frameId="map"
          editing={editing}
          dirty={dirty}
          message={message}
          confirmDelete={confirmDelete}
          onSelect={(id) => {
            setSelectedId(id);
            setConfirmDelete(false);
          }}
          onName={onName}
          onYaw={onYaw}
          onAskDelete={() => setConfirmDelete(true)}
          onCancelDelete={() => setConfirmDelete(false)}
          onConfirmDelete={onConfirmDelete}
          onSave={onSave}
          onDiscard={onDiscard}
          confirmRestore={confirmRestore}
          onAskRestore={() => setConfirmRestore(true)}
          onCancelRestore={() => setConfirmRestore(false)}
          onConfirmRestore={onRestoreRecorded}
          robot={robot}
        />
        ) : (
          <DeliveryForm
            stations={stations}
            draft={delivery}
            errors={deliveryErrors}
            mapTarget={mapTarget}
            requests={visibleRequests}
            requestsNote={requestsNote}
            submitting={submitting}
            notice={deliveryNotice}
            pendingAction={pendingAction}
            requesterName={user.name}
            administrator={user.role === "administrator"}
            onChange={changeDelivery}
            onMapTarget={setMapTarget}
            onSubmit={submitDelivery}
            onDelete={(id) => void changeRequest(id, "delete")}
            onCancel={(id) => void changeRequest(id, "cancel")}
            onConfirmPickup={(id) => void changeRequest(id, "confirm-pickup")}
            onConfirmDelivery={(id) => void changeRequest(id, "confirm-delivery")}
            onDispatch={(id) => void changeRequest(id, "dispatch")}
            onPause={(id) => void changeRequest(id, "pause")}
            onResume={(id) => void changeRequest(id, "resume")}
            onFail={(id, reason) => void changeRequest(id, "fail", reason)}
          />
        )}
      </main>
      </ReplayContext.Provider>
    </div>
  );
}
