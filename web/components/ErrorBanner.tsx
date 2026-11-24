import type { ApiError } from "@/lib/api";

const TITLES: Record<string, string> = {
  not_a_jd: "That doesn't look like a job description",
  config_error: "The service is not configured",
  upstream_model_error: "A model is unavailable",
  upstream_source_error: "A job source is unavailable",
  index_mismatch: "The job index needs rebuilding",
  api_unreachable: "Can't reach the API",
};

export default function ErrorBanner({ error, onDismiss }: { error: ApiError; onDismiss: () => void }) {
  return (
    <div role="alert" className="flex items-start justify-between gap-4 rounded-xl border border-bad bg-bad-bg p-4 text-sm">
      <div>
        <p className="font-semibold text-bad">{TITLES[error.code] ?? "Something went wrong"}</p>
        <p className="mt-1">{error.message}</p>
        {error.fix && <p className="mt-1 text-muted">How to fix: {error.fix}</p>}
      </div>
      <button onClick={onDismiss} className="text-bad" aria-label="Dismiss">
        ✕
      </button>
    </div>
  );
}
