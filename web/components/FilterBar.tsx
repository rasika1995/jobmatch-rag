"use client";

import type { MatchFilters, WorkMode } from "@/lib/types";

const MODES: { v: WorkMode; label: string }[] = [
  { v: "remote", label: "Remote" },
  { v: "hybrid", label: "Hybrid" },
  { v: "onsite", label: "On-site" },
];
const WINDOWS = [
  { v: 1, label: "24 h" },
  { v: 7, label: "7 days" },
  { v: 30, label: "30 days" },
];

export default function FilterBar({ filters, onChange }: { filters: MatchFilters; onChange: (f: MatchFilters) => void }) {
  const modes = filters.work_modes ?? [];
  const toggleMode = (m: WorkMode) => {
    const next = modes.includes(m) ? modes.filter((x) => x !== m) : [...modes, m];
    onChange({ ...filters, work_modes: next.length ? next : null });
  };
  const pill = (on: boolean) =>
    `rounded-full border px-3 py-1 text-sm ${on ? "border-accent bg-accent text-accent-text" : "border-border bg-surface hover:border-accent"}`;

  return (
    <div className="card flex flex-wrap items-center gap-x-5 gap-y-3 p-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs text-muted">Work mode</span>
        {MODES.map((m) => (
          <button key={m.v} className={pill(modes.includes(m.v))} onClick={() => toggleMode(m.v)}>
            {m.label}
          </button>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs text-muted">Posted within</span>
        {WINDOWS.map((w) => (
          <button
            key={w.v}
            className={pill((filters.posted_within_days ?? 30) === w.v)}
            onClick={() => onChange({ ...filters, posted_within_days: w.v })}
          >
            {w.label}
          </button>
        ))}
      </div>
      <label className="flex items-center gap-2 text-sm">
        <span className="text-xs text-muted">Countries</span>
        <input
          value={(filters.countries ?? []).join(", ")}
          onChange={(e) => {
            const cs = e.target.value
              .split(/[,\s]+/)
              .map((c) => c.trim().toUpperCase())
              .filter(Boolean);
            onChange({ ...filters, countries: cs.length ? cs : null });
          }}
          placeholder="any (e.g. GB, US)"
          className="w-36 rounded-lg border border-border bg-surface px-2 py-1 text-sm outline-none focus:border-accent"
        />
      </label>
      <label className="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          checked={filters.seniority_band !== null && filters.seniority_band !== undefined}
          onChange={(e) => onChange({ ...filters, seniority_band: e.target.checked ? 1 : null })}
        />
        Similar seniority only
      </label>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={!!filters.linkedin_only} onChange={(e) => onChange({ ...filters, linkedin_only: e.target.checked })} />
        LinkedIn only
      </label>
    </div>
  );
}
