"use client";

import type { GroundedSummary } from "@/lib/types";

/** The grounded summary ("G" in RAG). [n] citations are buttons that jump to card n. */
export default function SummaryPanel({
  summary,
  count,
  onCite,
}: {
  summary: GroundedSummary;
  count: number;
  onCite: (n: number) => void;
}) {
  const parts = summary.text.split(/(\[\d+\])/g);
  return (
    <section className="card p-4" aria-label="Summary of results">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold">Summary</h2>
        {summary.mode === "generated" ? (
          <span className="rounded-full bg-good-bg px-2 py-0.5 text-xs text-good">✓ validated against the results</span>
        ) : (
          <span className="rounded-full bg-warn-bg px-2 py-0.5 text-xs text-warn">template · AI summary unavailable</span>
        )}
      </div>
      <p className="leading-relaxed">
        {parts.map((p, i) => {
          const m = p.match(/^\[(\d+)\]$/);
          if (!m) return <span key={i}>{p}</span>;
          const n = Number(m[1]);
          return (
            <button
              key={i}
              onClick={() => onCite(n)}
              className="mx-0.5 rounded bg-surface-2 px-1 text-sm font-semibold text-accent hover:underline"
              aria-label={`Go to result ${n}`}
            >
              [{n}]
            </button>
          );
        })}
      </p>
      <p className="mt-2 text-xs text-muted">
        Generated from the top {Math.min(count, 10)} results below{summary.model ? ` by ${summary.model}` : ""}. Counts are computed in code; every
        citation and name was checked before display.
      </p>
    </section>
  );
}
