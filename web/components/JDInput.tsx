"use client";

import { useRef, useState } from "react";

const ACCEPT = ".txt,.md,.pdf,.docx,.png,.jpg,.jpeg,.webp";

export default function JDInput({
  text,
  file,
  busy,
  onText,
  onFile,
  onExtract,
}: {
  text: string;
  file: File | null;
  busy: boolean;
  onText: (t: string) => void;
  onFile: (f: File | null) => void;
  onExtract: () => void;
}) {
  const [drag, setDrag] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const canExtract = !busy && (file !== null || text.trim().length > 0);

  return (
    <div
      className={`card p-4 ${drag ? "ring-2 ring-accent" : ""}`}
      onDragOver={(e) => {
        e.preventDefault();
        setDrag(true);
      }}
      onDragLeave={() => setDrag(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDrag(false);
        const f = e.dataTransfer.files?.[0];
        if (f) onFile(f);
      }}
    >
      <label htmlFor="jd" className="mb-2 block text-sm font-medium">
        Job description
      </label>
      {file ? (
        <div className="flex items-center justify-between rounded-lg border border-border bg-surface-2 px-3 py-3 text-sm">
          <span className="truncate">📄 {file.name} ({Math.ceil(file.size / 1024)} KB)</span>
          <button className="ml-3 text-accent underline" onClick={() => onFile(null)}>
            Remove
          </button>
        </div>
      ) : (
        <textarea
          id="jd"
          value={text}
          onChange={(e) => onText(e.target.value)}
          placeholder="Paste a job description here, or drop a PDF, DOCX or screenshot…"
          className="h-56 w-full resize-y rounded-lg border border-border bg-surface p-3 text-sm outline-none focus:border-accent"
        />
      )}
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <button
          onClick={onExtract}
          disabled={!canExtract}
          className="rounded-lg bg-accent px-4 py-2 text-sm font-semibold text-accent-text disabled:opacity-50"
        >
          {busy ? "Reading the JD…" : "Extract profile"}
        </button>
        <button onClick={() => inputRef.current?.click()} className="text-sm text-accent underline">
          Upload a file
        </button>
        <input
          ref={inputRef}
          type="file"
          accept={ACCEPT}
          className="hidden"
          onChange={(e) => onFile(e.target.files?.[0] ?? null)}
        />
        <span className="text-xs text-muted">Emails and phone numbers are removed before analysis.</span>
      </div>
    </div>
  );
}
