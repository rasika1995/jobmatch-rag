"use client";

import { useState } from "react";
import type { JDProfile, Seniority, WorkMode } from "@/lib/types";

const SENIORITIES: Seniority[] = ["intern", "junior", "mid", "senior", "lead", "principal", "manager", "director", "unknown"];
const MODES: WorkMode[] = ["remote", "hybrid", "onsite", "unknown"];

function SkillEditor({
  label,
  skills,
  tone,
  onChange,
}: {
  label: string;
  skills: string[];
  tone: "must" | "nice";
  onChange: (s: string[]) => void;
}) {
  const [draft, setDraft] = useState("");
  const add = () => {
    const v = draft.trim();
    if (v && !skills.some((s) => s.toLowerCase() === v.toLowerCase())) onChange([...skills, v]);
    setDraft("");
  };
  return (
    <div>
      <p className="mb-1 text-xs font-medium uppercase tracking-wide text-muted">{label}</p>
      <div className="flex flex-wrap gap-2">
        {skills.map((s) => (
          <span
            key={s}
            className={`inline-flex items-center gap-1 rounded-full px-3 py-1 text-sm ${
              tone === "must" ? "bg-accent text-accent-text" : "border border-border bg-surface-2"
            }`}
          >
            {s}
            <button aria-label={`Remove ${s}`} className="ml-1 opacity-70 hover:opacity-100" onClick={() => onChange(skills.filter((x) => x !== s))}>
              ×
            </button>
          </span>
        ))}
        <input
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && add()}
          onBlur={add}
          placeholder="+ add skill"
          className="w-28 rounded-full border border-dashed border-border bg-transparent px-3 py-1 text-sm outline-none focus:border-accent"
        />
      </div>
    </div>
  );
}

export default function ProfileChips({
  profile,
  onChange,
  onFind,
  busy,
}: {
  profile: JDProfile;
  onChange: (p: JDProfile) => void;
  onFind: () => void;
  busy: boolean;
}) {
  const set = <K extends keyof JDProfile>(k: K, v: JDProfile[K]) => onChange({ ...profile, [k]: v });
  const loc = profile.location ?? {};
  const field = "rounded-lg border border-border bg-surface px-2 py-1.5 text-sm outline-none focus:border-accent";

  return (
    <div className="card space-y-4 p-4">
      <div className="flex items-center justify-between">
        <h2 className="font-semibold">Profile used for matching</h2>
        <span className="text-xs text-muted">Edit anything, then search again</span>
      </div>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <label className="text-sm">
          <span className="mb-1 block text-xs text-muted">Title</span>
          <input
            className={`${field} w-full`}
            value={profile.title}
            onChange={(e) => onChange({ ...profile, title: e.target.value, title_canonical: e.target.value.toLowerCase() })}
          />
        </label>
        <div className="grid grid-cols-2 gap-3">
          <label className="text-sm">
            <span className="mb-1 block text-xs text-muted">Seniority</span>
            <select className={`${field} w-full`} value={profile.seniority} onChange={(e) => set("seniority", e.target.value as Seniority)}>
              {SENIORITIES.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </label>
          <label className="text-sm">
            <span className="mb-1 block text-xs text-muted">Work mode</span>
            <select className={`${field} w-full`} value={profile.work_mode} onChange={(e) => set("work_mode", e.target.value as WorkMode)}>
              {MODES.map((m) => (
                <option key={m}>{m}</option>
              ))}
            </select>
          </label>
        </div>
        <label className="text-sm">
          <span className="mb-1 block text-xs text-muted">City</span>
          <input
            className={`${field} w-full`}
            value={loc.city ?? ""}
            onChange={(e) => set("location", { ...loc, city: e.target.value || null })}
          />
        </label>
        <label className="text-sm">
          <span className="mb-1 block text-xs text-muted">Country code (e.g. GB, US)</span>
          <input
            className={`${field} w-full uppercase`}
            maxLength={2}
            value={loc.country_code ?? ""}
            onChange={(e) => set("location", { ...loc, country_code: e.target.value.toUpperCase() || null })}
          />
        </label>
      </div>
      <SkillEditor label="Must-have skills" tone="must" skills={profile.must_have_skills} onChange={(s) => set("must_have_skills", s)} />
      <SkillEditor label="Nice to have" tone="nice" skills={profile.nice_to_have_skills} onChange={(s) => set("nice_to_have_skills", s)} />
      <button
        onClick={onFind}
        disabled={busy || !profile.title.trim()}
        className="w-full rounded-lg bg-accent px-4 py-2.5 font-semibold text-accent-text disabled:opacity-50"
      >
        {busy ? "Finding jobs…" : "Find open jobs"}
      </button>
    </div>
  );
}
