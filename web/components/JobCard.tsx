"use client";

import type { MatchResult } from "@/lib/types";
import SkillChips from "./SkillChips";
import SourcesExpander from "./SourcesExpander";

function ago(iso?: string | null): string {
  if (!iso) return "unknown";
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 3600) return "just now";
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return `${Math.floor(s / 86400)} d ago`;
}

const LABEL = {
  strong: { text: "Strong match", cls: "bg-good-bg text-good", bar: "bg-good" },
  good: { text: "Good match", cls: "bg-surface-2 text-accent", bar: "bg-accent" },
  weak: { text: "Weak match", cls: "bg-warn-bg text-warn", bar: "bg-warn" },
};

const MODE = { remote: "Remote", hybrid: "Hybrid", onsite: "On-site", unknown: "" };
const SOURCE = { jsearch: "JSearch", serpapi: "Google Jobs", manual: "manual entry", linkedin_dataset: "dataset", adzuna: "Adzuna", other: "source" };

export default function JobCard({ r, highlighted }: { r: MatchResult; highlighted: boolean }) {
  const j = r.job;
  const primary = j.sources[0];
  const snapshot = primary.source === "linkedin_dataset";
  const lab = LABEL[r.label];
  const loc = [j.location.city, j.location.country_code].filter(Boolean).join(", ") || j.location.raw || "Location not stated";

  return (
    <article
      id={`job-${r.rank}`}
      className={`card scroll-mt-24 p-4 transition-colors ${highlighted ? "bg-highlight ring-2 ring-accent" : ""}`}
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-xs text-muted">#{r.rank}</p>
          <h3 className="text-lg font-semibold leading-snug">{j.title_original}</h3>
          <p className="text-sm">
            <span className="font-medium">{j.company}</span>
            <span className="text-muted"> · {loc}{MODE[j.work_mode] ? ` · ${MODE[j.work_mode]}` : ""}{j.seniority !== "unknown" ? ` · ${j.seniority}` : ""}</span>
          </p>
        </div>
        <div className="w-36 shrink-0 text-right">
          <span className={`inline-block rounded-full px-2 py-0.5 text-xs font-medium ${lab.cls}`}>{lab.text}</span>
          <div className="mt-2 h-1.5 w-full rounded-full bg-surface-2" title={`score ${r.score.toFixed(2)}`}>
            <div className={`h-1.5 rounded-full ${lab.bar}`} style={{ width: `${Math.round(Math.min(1, r.score) * 100)}%` }} />
          </div>
          <p className="mt-1 text-xs text-muted">score {r.score.toFixed(2)}</p>
        </div>
      </div>

      <div className="mt-3 flex flex-wrap gap-2 text-xs">
        <span className="rounded-full bg-surface-2 px-2 py-0.5">posted {ago(j.posted_at)}</span>
        {snapshot ? (
          <span className="rounded-full bg-warn-bg px-2 py-0.5 text-warn">
            snapshot {new Date(primary.fetched_at).toLocaleDateString(undefined, { day: "2-digit", month: "short", year: "numeric" })}
          </span>
        ) : (
          <span className="rounded-full bg-surface-2 px-2 py-0.5">verified {ago(j.last_verified_at)}</span>
        )}
      </div>

      <div className="mt-3">
        <SkillChips matched={r.matched_skills} missing={r.missing_must_haves} />
      </div>

      {r.evidence_span && (
        <blockquote className="mt-3 border-l-4 border-border pl-3 text-sm italic text-muted">“{r.evidence_span}”</blockquote>
      )}
      {r.rationale && <p className="mt-2 text-sm">{r.rationale}</p>}

      <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
        <a
          href={primary.url}
          target="_blank"
          rel="noopener noreferrer"
          className="rounded-lg bg-accent px-4 py-2 text-sm font-semibold text-accent-text"
        >
          {primary.is_linkedin ? "Open on LinkedIn ↗" : `Open posting (via ${SOURCE[primary.source]}) ↗`}
        </a>
        <SourcesExpander sources={j.sources} jobUid={j.job_uid} />
      </div>
    </article>
  );
}
