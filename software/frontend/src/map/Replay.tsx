import { createContext, useContext, useEffect, useMemo, useRef, useState } from "react";
import { displayHeadingRadians, worldToDisplay, type MapOrigin } from "./coordinates";
import path from "./office12.json";

// Saved Nav2 plan, timed against the successful 24 December run.
const duration = 49409;
const requestId = "6bb5923e-eb98-4504-8216-d6c4a9a711bb";
const lengths = [0];
for (let i = 1; i < path.length; i++) {
  lengths.push(lengths[i-1] + Math.hypot(path[i][0]-path[i-1][0], path[i][1]-path[i-1][1]));
}

type Preview = { start: number; remaining: number };
export const ReplayContext = createContext<Preview | null>(null);

export function useRequestReplay(id: string) {
  const replay = useContext(ReplayContext);
  return id === requestId ? replay : null;
}

export function useReplay(eligible: boolean) {
  const [preview, setPreview] = useState<Preview | null>(null);
  function play() {
    setPreview({ start: performance.now(), remaining: Math.ceil(duration / 1000) });
  }
  useEffect(() => {
    if (!eligible) {
      setPreview(null);
    } else if (!sessionStorage.getItem("delivery:" + requestId) && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
      sessionStorage.setItem("delivery:" + requestId, "played");
      play();
    }
  }, [eligible]);
  const start = preview?.start;
  useEffect(() => {
    if (start === undefined) return;
    const timer = window.setInterval(() => {
      const left = duration - (performance.now() - start);
      const remaining = Math.max(0, Math.ceil(left / 1000));
      setPreview(current => left < -4000 ? null :
        current?.remaining === remaining ? current : { start, remaining });
    }, 150);
    return () => clearInterval(timer);
  }, [start]);
  return { preview: eligible ? preview : null, play, stop: () => setPreview(null) };
}

export function isReplayOrder(id: string) {
  return id === requestId;
}

export function ReplayStatus({ remaining }: { remaining: number }) {
  return <span className="tag active">{remaining ? `In transit · ETA ${remaining}s` : "Arrived · Office 2"}</span>;
}

export function ReplayMarker({ origin, resolution, height }: {
  origin: MapOrigin; resolution: number; height: number;
}) {
  const preview = useContext(ReplayContext);
  const start = preview?.start;
  const marker = useRef<HTMLDivElement>(null);
  const points = useMemo(() => path.map(([x,y]) => worldToDisplay(x,y,origin,resolution,height)), [origin,resolution,height]);
  useEffect(() => {
    if (start === undefined) return;
    let frame = 0;
    let i = 1;
    function animate() {
      if (!marker.current || start === undefined) return;
      const fraction = Math.min(1, Math.max(0, (performance.now()-start)/duration));
      const distance = fraction * lengths[lengths.length-1];
      while (i < points.length-1 && lengths[i] < distance) i++;
      const a = points[i-1], b = points[i];
      const t = (distance-lengths[i-1]) / (lengths[i]-lengths[i-1] || 1);
      const angle = displayHeadingRadians(Math.atan2(path[i][1]-path[i-1][1],path[i][0]-path[i-1][0]));
      marker.current.style.transform = `translate(${a.x+(b.x-a.x)*t}px,${a.y+(b.y-a.y)*t}px) translate(-50%, -50%) rotate(${angle}rad)`;
      if (fraction < 1) frame = requestAnimationFrame(animate);
    }
    animate();
    return () => cancelAnimationFrame(frame);
  }, [start, points]);
  if (!preview) return null;
  return <>
    <svg className="replay-path" aria-hidden="true">
      <polyline points={points.map(p => `${p.x},${p.y}`).join(" ")} fill="none" stroke="var(--purple)" strokeWidth="3" strokeDasharray="5 3" />
    </svg>
    <div ref={marker} className="replay-marker" role="img" aria-label="Replay robot from Office 1 to Office 2" />
  </>;
}
