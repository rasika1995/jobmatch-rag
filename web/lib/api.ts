import type { ExampleJD, Health, JDProfile, MatchFilters, MatchResponse, ParseResponse } from "./types";

export const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

/** Readable error from the API: error code + message + suggested fix. */
export class ApiError extends Error {
  constructor(
    public code: string,
    message: string,
    public fix = "",
    public status = 0,
  ) {
    super(message);
  }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, init);
  } catch {
    throw new ApiError(
      "api_unreachable",
      `Cannot reach the API at ${API_BASE}.`,
      "Start it: cd rag && uvicorn app.server:app --port 8000",
    );
  }
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    if (body && typeof body === "object" && "error" in body) {
      throw new ApiError(body.error, body.message ?? "Request failed", body.fix ?? "", res.status);
    }
    const detail = body && typeof body === "object" && "detail" in body ? JSON.stringify(body.detail) : res.statusText;
    throw new ApiError("http_error", `HTTP ${res.status}: ${detail}`, "", res.status);
  }
  return body as T;
}

export const getHealth = () => call<Health>("/health");
export const getExamples = () => call<ExampleJD[]>("/examples");

export function parseJD(input: { text?: string; file?: File }): Promise<ParseResponse> {
  if (input.file) {
    const fd = new FormData();
    fd.append("file", input.file);
    return call<ParseResponse>("/jd/parse", { method: "POST", body: fd });
  }
  return call<ParseResponse>("/jd/parse", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text: input.text ?? "" }),
  });
}

export function matchJobs(
  profile: JDProfile,
  filters: MatchFilters,
  opts: { k?: number; use_llm_rerank?: boolean } = {},
): Promise<MatchResponse> {
  return call<MatchResponse>("/match", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ profile, filters, k: opts.k ?? 20, use_llm_rerank: opts.use_llm_rerank ?? false }),
  });
}
