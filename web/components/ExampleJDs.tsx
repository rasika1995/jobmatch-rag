"use client";

import type { ExampleJD } from "@/lib/types";

export default function ExampleJDs({ examples, onPick }: { examples: ExampleJD[]; onPick: (e: ExampleJD) => void }) {
  if (!examples.length) return null;
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <span className="text-muted">Try an example:</span>
      {examples.map((e) => (
        <button
          key={e.id}
          onClick={() => onPick(e)}
          className="rounded-full border border-border bg-surface-2 px-3 py-1 hover:border-accent hover:text-accent"
        >
          {e.title.split(" - ")[0]}
        </button>
      ))}
    </div>
  );
}
