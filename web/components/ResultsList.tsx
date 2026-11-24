import type { MatchResult } from "@/lib/types";
import JobCard from "./JobCard";

export default function ResultsList({ results, highlight }: { results: MatchResult[]; highlight: number | null }) {
  return (
    <div className="space-y-3">
      {results.map((r) => (
        <JobCard key={r.job.job_uid} r={r} highlighted={highlight === r.rank} />
      ))}
    </div>
  );
}

export function ResultsSkeleton() {
  return (
    <div className="space-y-3" aria-busy="true" aria-label="Loading results">
      {[0, 1, 2].map((i) => (
        <div key={i} className="card space-y-3 p-4">
          <div className="skeleton h-5 w-2/3" />
          <div className="skeleton h-4 w-1/3" />
          <div className="skeleton h-4 w-full" />
        </div>
      ))}
    </div>
  );
}
