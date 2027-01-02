import { ReplayMarker } from "./Replay";
import { useEffect, useRef } from "react";
import { displayHeadingRadians, displayToWorld, worldToDisplay } from "./coordinates";
import type { EditableStation } from "./editableStations";
import type { OccupancyMapMeta } from "./parseMapYaml";
import type { PgmImage } from "./parsePgm";

export type RobotMapPose = {
  x: number;
  y: number;
  yawRad: number;
};

type MapViewProps = {
  image: PgmImage;
  sourceHeight: number;
  meta: OccupancyMapMeta;
  stations: EditableStation[];
  frameId: string;
  robot: RobotMapPose | null;
  editing: boolean;
  selectedId: string | null;
  pickupId: string | null;
  destinationId: string | null;
  onSelect: (id: string) => void;
  onPlace: (x: number, y: number) => void;
  onMove: (id: string, x: number, y: number, phase: "start" | "move" | "end") => void;
};

export function MapView({
  image,
  sourceHeight,
  meta,
  stations,
  frameId,
  robot,
  editing,
  selectedId,
  pickupId,
  destinationId,
  onSelect,
  onPlace,
  onMove,
}: MapViewProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const viewportRef = useRef<HTMLDivElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const viewRef = useRef({ x: 0, y: 0, zoom: 1 });
  const gestureRef = useRef<{
    pointerId: number;
    x: number;
    y: number;
    originX: number;
    originY: number;
    moved: boolean;
  } | null>(null);
  const markerDragRef = useRef<{
    id: string;
    pointerId: number;
    moved: boolean;
    clientX: number;
    clientY: number;
  } | null>(null);
  const onPlaceRef = useRef(onPlace);
  const editingRef = useRef(editing);
  onPlaceRef.current = onPlace;
  editingRef.current = editing;

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) {
      return;
    }
    canvas.width = image.width;
    canvas.height = image.height;
    const context = canvas.getContext("2d");
    if (!context) {
      return;
    }
    // Tint only the display copy. Keep occupancy and placement data untouched.
    const pixels = new Uint8ClampedArray(image.rgba);
    const walls = [67, 47, 85];
    const unknown = [233, 223, 207];
    const floor = [255, 252, 246];
    for (let i = 0; i < pixels.length; i += 4) {
      const shade = pixels[i];
      if (shade === 0) pixels.set(walls, i);
      else if (shade === 205) pixels.set(unknown, i);
      else if (shade >= 254) pixels.set(floor, i);
    }
    context.putImageData(new ImageData(pixels, image.width, image.height), 0, 0);
  }, [image]);

  const clientToWorld = (clientX: number, clientY: number) => {
    const stage = stageRef.current;
    if (!stage) {
      return null;
    }
    const rect = stage.getBoundingClientRect();
    if (rect.width === 0 || rect.height === 0) {
      return null;
    }
    const displayX = ((clientX - rect.left) / rect.width) * image.width;
    const displayY = ((clientY - rect.top) / rect.height) * image.height;
    return displayToWorld(displayX, displayY, meta.origin, meta.resolution, sourceHeight);
  };

  useEffect(() => {
    const viewport = viewportRef.current;
    const stage = stageRef.current;
    if (!viewport || !stage) {
      return;
    }

    const apply = () => {
      const { x, y, zoom } = viewRef.current;
      stage.style.transform = `translate(${x}px, ${y}px) scale(${zoom})`;
    };

    const fit = () => {
      const bounds = viewport.getBoundingClientRect();
      const padding = 8;
      const zoom = Math.min(
        Math.max(bounds.width - padding * 2, 1) / image.width,
        Math.max(bounds.height - padding * 2, 1) / image.height,
      );
      viewRef.current = {
        zoom,
        x: (bounds.width - image.width * zoom) / 2,
        y: (bounds.height - image.height * zoom) / 2,
      };
      apply();
    };

    const onWheel = (event: WheelEvent) => {
      event.preventDefault();
      const bounds = viewport.getBoundingClientRect();
      const cursorX = event.clientX - bounds.left;
      const cursorY = event.clientY - bounds.top;
      const { x, y, zoom } = viewRef.current;
      const nextZoom = Math.min(12, Math.max(0.35, zoom * (event.deltaY < 0 ? 1.12 : 1 / 1.12)));
      const worldX = (cursorX - x) / zoom;
      const worldY = (cursorY - y) / zoom;
      viewRef.current = {
        zoom: nextZoom,
        x: cursorX - worldX * nextZoom,
        y: cursorY - worldY * nextZoom,
      };
      apply();
    };

    const onPointerDown = (event: PointerEvent) => {
      if (event.button !== 0 || (event.target as HTMLElement | null)?.closest("button")) {
        return;
      }
      gestureRef.current = {
        pointerId: event.pointerId,
        x: event.clientX,
        y: event.clientY,
        originX: viewRef.current.x,
        originY: viewRef.current.y,
        moved: false,
      };
      viewport.setPointerCapture(event.pointerId);
    };

    const onPointerMove = (event: PointerEvent) => {
      const gesture = gestureRef.current;
      if (!gesture || gesture.pointerId !== event.pointerId) {
        return;
      }
      const dx = event.clientX - gesture.x;
      const dy = event.clientY - gesture.y;
      if (Math.hypot(dx, dy) > 3) {
        gesture.moved = true;
      }
      if (!gesture.moved) {
        return;
      }
      viewRef.current.x = gesture.originX + dx;
      viewRef.current.y = gesture.originY + dy;
      apply();
    };

    const endGesture = (event: PointerEvent) => {
      const gesture = gestureRef.current;
      if (!gesture || gesture.pointerId !== event.pointerId) {
        return;
      }
      gestureRef.current = null;
      if (!gesture.moved && editingRef.current) {
        const world = clientToWorld(event.clientX, event.clientY);
        if (world) {
          onPlaceRef.current(world.x, world.y);
        }
      }
    };

    const onReset = () => fit();
    viewport.addEventListener("wheel", onWheel, { passive: false });
    viewport.addEventListener("pointerdown", onPointerDown);
    viewport.addEventListener("pointermove", onPointerMove);
    viewport.addEventListener("pointerup", endGesture);
    viewport.addEventListener("pointercancel", endGesture);
    viewport.addEventListener("balancebot-reset-view", onReset);
    const resize = new ResizeObserver(fit);
    resize.observe(viewport);
    fit();

    return () => {
      resize.disconnect();
      viewport.removeEventListener("wheel", onWheel);
      viewport.removeEventListener("pointerdown", onPointerDown);
      viewport.removeEventListener("pointermove", onPointerMove);
      viewport.removeEventListener("pointerup", endGesture);
      viewport.removeEventListener("pointercancel", endGesture);
      viewport.removeEventListener("balancebot-reset-view", onReset);
    };
  }, [image.height, image.width, meta.origin, meta.resolution, sourceHeight]);

  return (
    <div className={editing ? "viewport editing" : "viewport"} ref={viewportRef}>
      <div
        className="stage"
        data-stage
        ref={stageRef}
        style={{ width: image.width, height: image.height }}
      >
        <canvas ref={canvasRef} className="occupancy" aria-label="Corridor 201A occupancy map" />
        <ReplayMarker origin={meta.origin} resolution={meta.resolution} height={sourceHeight} />
        {robot ? <RobotMarker robot={robot} meta={meta} sourceHeight={sourceHeight} frameId={frameId} /> : null}
        {stations.map((station, index) => {
          const point = worldToDisplay(station.x, station.y, meta.origin, meta.resolution, sourceHeight);
          const selected = editing && station.id === selectedId;
          const role = !editing && station.id === pickupId ? "pickup" : !editing && station.id === destinationId ? "destination" : "";
          return (
            <button
              key={station.id}
              type="button"
              data-station-id={station.id}
              className={["marker", selected ? "selected" : "", role, station.verified ? "" : "unverified"]
                .filter(Boolean)
                .join(" ")}
              style={{ left: point.x, top: point.y }}
              aria-pressed={selected || role !== ""}
              aria-label={`${station.name}, ${frameId} coordinates${role ? `, ${role}` : ""}${
                station.verified ? ", pending navigation validation" : ", unverified"
              }`}
              onClick={() => onSelect(station.id)}
              onPointerDown={(event) => {
                if (!editing || event.button !== 0) {
                  return;
                }
                event.stopPropagation();
                event.currentTarget.setPointerCapture(event.pointerId);
                markerDragRef.current = {
                  id: station.id,
                  pointerId: event.pointerId,
                  moved: false,
                  clientX: event.clientX,
                  clientY: event.clientY,
                };
                onMove(station.id, station.x, station.y, "start");
              }}
              onPointerMove={(event) => {
                const drag = markerDragRef.current;
                if (!drag || drag.id !== station.id || drag.pointerId !== event.pointerId) {
                  return;
                }
                if (Math.hypot(event.clientX - drag.clientX, event.clientY - drag.clientY) > 3) {
                  drag.moved = true;
                }
                if (!drag.moved) {
                  return;
                }
                const world = clientToWorld(event.clientX, event.clientY);
                if (world) {
                  onMove(station.id, world.x, world.y, "move");
                }
              }}
              onPointerUp={(event) => {
                const drag = markerDragRef.current;
                if (!drag || drag.id !== station.id || drag.pointerId !== event.pointerId) {
                  return;
                }
                markerDragRef.current = null;
                if (!drag.moved) {
                  return;
                }
                const world = clientToWorld(event.clientX, event.clientY);
                if (world) {
                  onMove(station.id, world.x, world.y, "end");
                }
              }}
            >
              <span
                className="marker-heading"
                style={{ transform: `rotate(${displayHeadingRadians(station.yawRad)}rad)` }}
              />
              <span className="marker-number">{index + 1}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
}

function RobotMarker({
  robot,
  meta,
  sourceHeight,
  frameId,
}: {
  robot: RobotMapPose;
  meta: OccupancyMapMeta;
  sourceHeight: number;
  frameId: string;
}) {
  const point = worldToDisplay(robot.x, robot.y, meta.origin, meta.resolution, sourceHeight);
  return (
    <div
      className="robot-marker"
      style={{ left: point.x, top: point.y }}
      role="img"
      aria-label={`Robot, ${frameId} coordinates, heading ${robot.yawRad} radians`}
    >
      <span className="marker-heading" style={{ transform: `rotate(${displayHeadingRadians(robot.yawRad)}rad)` }} />
    </div>
  );
}

export function resetMapView() {
  document.querySelector(".viewport")?.dispatchEvent(new Event("balancebot-reset-view"));
}
