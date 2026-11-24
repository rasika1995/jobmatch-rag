"use client";

import { useState } from "react";
import type { Health } from "@/lib/types";

export default function StatusBadge({
  health,
  error,
  lastLatencyMs,
  onRecheck,
}: {
  health: Health | null;
  error: string | null;
  lastLatencyMs: number | null;
  onRecheck: () => void;
}) {
  const [open, setOpen] = useState(false);
  const degraded = !!error || (health && health.status !== "healthy");
  const label = error ? "API unreachable" : !health ? "Checking…" : health.status === "healthy" ? "Healthy" : "Degraded";
  const points = health?.checks?.index?.points;

  return (
    <div className="relative flex items-center gap-3 text-sm">
      {lastLatencyMs !== null && <span className="hidden text-muted sm:inline">last match {Math.round(lastLatencyMs)} ms</span>}
      <button
        onClick={() => setOpen((o) => !o)}
        className={`flex items-center gap-2 rounded-full border px-3 py-1 font-medium ${
          degraded ? "border-warn bg-warn-bg text-warn" : "border-good bg-good-bg text-good"
        }`}
        aria-expanded={open}
      >
        <span className={`h-2 w-2 rounded-full ${degraded ? "bg-warn" : "bg-good"}`} />
        {label}
        {typeof points === "number" && <span className="font-normal opacity-80">· {points.toLocaleString()} jobs</span>}
      </button>
      {open && (
        <div className="card absolute right-0 top-10 z-20 w-[min(92vw,420px)] p-4 shadow-lg">
          {error && <p className="mb-2 text-bad">{error}</p>}
          {health?.problems.length === 0 && !error && <p className="text-good">All checks passed.</p>}
          <ul className="space-y-3">
            {health?.problems.map((p) => (
              <li key={p.code + p.message}>
                <p className="font-medium">{p.message}</p>
                <p className="text-muted">Fix: {p.fix}</p>
              </li>
            ))}
          </ul>
          {health?.checks?.index_age_hours !== undefined && (
            <p className="mt-3 text-muted">Index refreshed {health.checks.index_age_hours} h ago.</p>
          )}
          <button onClick={onRecheck} className="mt-3 text-accent underline">
            Re-check
          </button>
        </div>
      )}
    </div>
  );
}
