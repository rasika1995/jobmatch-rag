"use client";

import { useCallback, useEffect, useState } from "react";
import EmptyState from "@/components/EmptyState";
import ErrorBanner from "@/components/ErrorBanner";
import ExampleJDs from "@/components/ExampleJDs";
import FilterBar from "@/components/FilterBar";
import JDInput from "@/components/JDInput";
import LinkedInSearchLinks from "@/components/LinkedInSearchLinks";
import ProfileChips from "@/components/ProfileChips";
import ResultsList, { ResultsSkeleton } from "@/components/ResultsList";
import StatusBadge from "@/components/StatusBadge";
import SummaryPanel from "@/components/SummaryPanel";
import { ApiError, getExamples, getHealth, matchJobs, parseJD } from "@/lib/api";
import type { ExampleJD, Health, JDProfile, MatchFilters, MatchResponse } from "@/lib/types";

// UI state only: all matching logic lives in the API.
export default function Page() {
  const [health, setHealth] = useState<Health | null>(null);
  const [healthErr, setHealthErr] = useState<string | null>(null);
  const [examples, setExamples] = useState<ExampleJD[]>([]);
  const [text, setText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [profile, setProfile] = useState<JDProfile | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [filters, setFilters] = useState<MatchFilters>({ posted_within_days: 30, seniority_band: 1, linkedin_only: false });
  const [resp, setResp] = useState<MatchResponse | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [parsing, setParsing] = useState(false);
  const [matching, setMatching] = useState(false);
  const [latency, setLatency] = useState<number | null>(null);
  const [highlight, setHighlight] = useState<number | null>(null);

  const checkHealth = useCallback(() => {
    getHealth()
      .then((h) => {
        setHealth(h);
        setHealthErr(null);
      })
      .catch((e: ApiError) => setHealthErr(e.message));
  }, []);

  useEffect(() => {
    checkHealth();
    getExamples().then(setExamples).catch(() => setExamples([]));
  }, [checkHealth]);

  const extract = async (override?: string) => {
    setError(null);
    setParsing(true);
    setResp(null);
    try {
      const r = await parseJD(file && !override ? { file } : { text: override ?? text });
      setProfile(r.profile);
      setWarnings(r.warnings);
      const p = r.profile;
      setFilters((f) => ({
        ...f,
        work_modes: p.work_mode !== "unknown" ? [p.work_mode] : null,
        countries: p.location?.country_code ? [p.location.country_code] : null,
      }));
    } catch (e) {
      setError(e as ApiError);
      setProfile(null);
    } finally {
      setParsing(false);
    }
  };

  const find = async (p: JDProfile | null = profile, f: MatchFilters = filters) => {
    if (!p) return;
    setError(null);
    setMatching(true);
    setHighlight(null);
    const t0 = performance.now();
    try {
      setResp(await matchJobs(p, f));
      setLatency(performance.now() - t0);
    } catch (e) {
      setError(e as ApiError);
      setResp(null);
      checkHealth();
    } finally {
      setMatching(false);
    }
  };

  const cite = (n: number) => {
    setHighlight(n);
    document.getElementById(`job-${n}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  return (
    <div className="mx-auto max-w-7xl px-4 pb-16">
      <header className="sticky top-0 z-10 -mx-4 mb-6 flex items-center justify-between gap-3 border-b border-border bg-bg/90 px-4 py-3 backdrop-blur">
        <div>
          <h1 className="text-lg font-bold">JobMatch</h1>
          <p className="hidden text-xs text-muted sm:block">Job description in, open matching jobs out, with links to the real postings</p>
        </div>
        <StatusBadge health={health} error={healthErr} lastLatencyMs={latency} onRecheck={checkHealth} />
      </header>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <aside className="space-y-4">
          <ExampleJDs
            examples={examples}
            onPick={(e) => {
              setFile(null);
              setText(e.text);
              extract(e.text);
            }}
          />
          <JDInput text={text} file={file} busy={parsing} onText={setText} onFile={setFile} onExtract={() => extract()} />
          {warnings.length > 0 && (
            <ul className="space-y-1 rounded-xl bg-warn-bg p-3 text-sm text-warn">
              {warnings.map((w) => (
                <li key={w}>⚠ {w}</li>
              ))}
            </ul>
          )}
          {profile && <ProfileChips profile={profile} onChange={setProfile} onFind={() => find()} busy={matching} />}
        </aside>

        <main className="space-y-4">
          {error && <ErrorBanner error={error} onDismiss={() => setError(null)} />}
          {profile && (
            <FilterBar
              filters={filters}
              onChange={(f) => {
                setFilters(f);
                if (resp) find(profile, f);
              }}
            />
          )}
          {matching ? (
            <ResultsSkeleton />
          ) : resp ? (
            <>
              {resp.notices.map((n) => (
                <p key={n} className="rounded-xl bg-surface-2 p-3 text-sm text-muted">
                  ℹ {n}
                </p>
              ))}
              {resp.summary && resp.results.length > 0 && (
                <SummaryPanel summary={resp.summary} count={resp.results.length} onCite={cite} />
              )}
              {resp.results.length > 0 ? <ResultsList results={resp.results} highlight={highlight} /> : <EmptyState abstain={resp.abstain} />}
              <LinkedInSearchLinks links={resp.linkedin_search_links} />
              <p className="text-xs text-muted">
                {resp.results.length} results · retrieve {Math.round(resp.timings_ms.retrieve ?? 0)} ms · rerank{" "}
                {Math.round(resp.timings_ms.rerank ?? 0)} ms · summary {Math.round(resp.timings_ms.summarise ?? 0)} ms · index{" "}
                {resp.index.points ?? "?"} postings ({resp.index.embed_model})
              </p>
            </>
          ) : (
            !error && <EmptyState abstain={null} />
          )}
        </main>
      </div>
    </div>
  );
}
