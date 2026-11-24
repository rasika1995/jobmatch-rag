// Mirrors rag/app/schemas.py. Keep in sync when the API contract changes.

export type WorkMode = "remote" | "hybrid" | "onsite" | "unknown";
export type Seniority =
  | "intern" | "junior" | "mid" | "senior" | "lead" | "principal" | "manager" | "director" | "unknown";

export interface Location {
  city?: string | null;
  region?: string | null;
  country_code?: string | null;
  raw?: string | null;
}

export interface Salary {
  min?: number | null;
  max?: number | null;
  currency?: string | null;
  period?: string | null;
}

export interface Provenance {
  source: "linkedin_dataset" | "jsearch" | "serpapi" | "manual" | "adzuna" | "other";
  source_job_id: string;
  url: string;
  is_linkedin: boolean;
  fetched_at: string;
  raw_ref: string;
}

export interface JobPosting {
  job_uid: string;
  title_original: string;
  title_canonical: string;
  company: string;
  location: Location;
  work_mode: WorkMode;
  employment_type?: string | null;
  seniority: Seniority;
  job_family?: string | null;
  salary?: Salary | null;
  description_original: string;
  skills: string[];
  skills_nice: string[];
  years_experience?: number | null;
  posted_at?: string | null;
  expires_at?: string | null;
  last_verified_at: string;
  status: "open" | "closed" | "stale" | "unknown";
  sources: Provenance[];
}

export interface JDProfile {
  title: string;
  title_canonical: string;
  job_family?: string | null;
  seniority: Seniority;
  must_have_skills: string[];
  nice_to_have_skills: string[];
  years_experience?: number | null;
  location?: Location | null;
  work_mode: WorkMode;
  employment_type?: string | null;
  salary?: Salary | null;
  summary: string;
}

export interface MatchFilters {
  countries?: string[] | null;
  work_modes?: WorkMode[] | null;
  seniority_band?: number | null;
  posted_within_days?: number | null;
  linkedin_only?: boolean;
}

export interface MatchResult {
  job: JobPosting;
  rank: number;
  score: number;
  score_breakdown: Record<string, number>;
  label: "strong" | "good" | "weak";
  matched_skills: string[];
  missing_must_haves: string[];
  evidence_span: string;
  rationale?: string | null;
}

export interface GroundedSummary {
  text: string;
  citations: number[];
  claims: Record<string, unknown>[];
  mode: "generated" | "template";
  validated: boolean;
  model?: string | null;
}

export interface MatchResponse {
  profile: JDProfile;
  results: MatchResult[];
  summary: GroundedSummary | null;
  linkedin_search_links: { label: string; url: string }[];
  abstain: { reason: string; suggestions: string[] } | null;
  notices: string[];
  timings_ms: Record<string, number>;
  index: { embed_model?: string; points?: number };
}

export interface ParseResponse {
  profile: JDProfile;
  source_text_chars: number;
  ocr_used: boolean;
  warnings: string[];
}

export interface HealthProblem {
  code: string;
  message: string;
  fix: string;
}

export interface Health {
  status: "healthy" | "degraded";
  checks: Record<string, unknown> & { index?: { points?: number; embed_model?: string }; index_age_hours?: number };
  problems: HealthProblem[];
}

export interface ExampleJD {
  id: string;
  title: string;
  text: string;
}
