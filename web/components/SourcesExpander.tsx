"use client";

import { useState } from "react";
import type { Provenance } from "@/lib/types";

const SOURCE_NAMES: Record<string, string> = {
  linkedin_dataset: "LinkedIn dataset snapshot",
  jsearch: "JSearch",
  serpapi: "Google Jobs (SerpApi)",
  manual: "Added manually",
  adzuna: "Adzuna",
  other: "Other",
};

export default function SourcesExpander({ sources, jobUid }: { sources: Provenance[]; jobUid: string }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="text-xs">
      <button onClick={() => setOpen((o) => !o)} className="text-muted underline" aria-expanded={open}>
        Sources ({sources.length}) {open ? "▲" : "▼"}
      </button>
      {open && (
        <ul className="mt-2 space-y-1 rounded-lg bg-surface-2 p-2">
          {sources.map((s) => (
            <li key={s.url} className="break-all">
              <span className="font-medium">{SOURCE_NAMES[s.source] ?? s.source}</span>
              {s.is_linkedin && " · LinkedIn"} · id {s.source_job_id} · fetched {new Date(s.fetched_at).toLocaleDateString()}
              <br />
              <a href={s.url} target="_blank" rel="noopener noreferrer" className="text-accent underline">
                {s.url}
              </a>
            </li>
          ))}
          <li className="text-muted">Unit id: {jobUid}</li>
        </ul>
      )}
    </div>
  );
}
