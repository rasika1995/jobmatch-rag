# Provenance, compliance and data-handling note (E9.2)

## How provenance travels

| Stage | What carries it | Enforcement |
|---|---|---|
| Collect (`app/sources/*`) | Every `RawPosting` has `source`, `source_job_id`, `url`, `fetched_at`, `raw_ref` (the raw API response saved under `data/raw/<source>/<date>/`) | Connectors archive the raw response before parsing |
| Normalise (`app/normalise.py`) | `Provenance` object on `JobPosting.sources[]` | `check_provenance` rejects a missing source/id/url/fetched_at, a non-http URL, a missing title, or a description under 50 chars. Rejects are logged to `data/rejects.jsonl` with a reason |
| Dedupe (`app/dedupe.py`) | Merged jobs keep **every** source URL, LinkedIn first | Different city = different job; titles must be close and posted within 7 days |
| Index (`app/store.py`) | Payload: `primary_source`, `primary_source_job_id`, `primary_url`, `fetched_at`, `status`, `posted_at`, `embed_model`, `artefact_path` | `validate_payload` refuses the write (fail closed). The embedding model is recorded, and a mismatch at query time raises `index_mismatch` |
| Match (`app/server.py`) | Candidates whose payload or artefact can't be resolved are dropped before ranking | A notice reports how many were dropped |
| UI (`web/components/JobCard.tsx`, `SourcesExpander.tsx`) | Button names the source ("Open on LinkedIn" only when the URL is linkedin.com); the sources expander lists every source, id, fetched date and the unit id; "posted N d ago" and "verified N h ago" (or "snapshot dd-mmm-yyyy") on every card | |
| Summary (`app/summarise.py`) | Generated only from a facts pack of the shown results; `[n]` citations are validated against them | Template fallback; no summary when the system abstains |

## LinkedIn and source terms

- No component requests linkedin.com: `guarded_get` refuses the host, and a static test scans every HTTP call.
- LinkedIn listings come from (a) the Kaggle "LinkedIn Job Postings 2023–2024" research dataset, for offline
  development only, labelled as a snapshot; and (b) licensed job-search APIs that index public listings (JSearch via
  RapidAPI, SerpApi Google Jobs). **Before production use, re-read each provider's current terms and record the
  date checked here: ______.**
- LinkedIn search links are URL strings the user opens in their own browser.

## Personal data

- `app/pii.py` strips emails, phone numbers and links from the input JD **before any model call** (tested in
  `tests/test_pii.py`). The user sees a warning saying what was removed.
- Free OpenRouter endpoints may log prompts. Do not send CVs or confidential JDs to free endpoints in production;
  use a paid endpoint with a no-logging policy or a self-hosted model.
- User inputs are not persisted by the API. The model-response cache (`data/cache/llm/`) holds extraction results
  keyed by hash. It contains the PII-stripped JD profile, not the raw input, so clear it if that matters for your
  deployment.

## Retention and freshness

- Live postings: `status=closed` when expired or closed at source; `stale` after 2 × `FRESHNESS_DAYS`; deleted from
  the index after 90 days (`scripts/refresh.py`). Default queries return only `status=open` postings within
  `FRESHNESS_DAYS`.
- Dataset postings are historical: they're judged against the snapshot date and always labelled "snapshot" in the
  UI, never presented as live.

## Pages that fail the gate

JD inputs that are empty, too short, unreadable by OCR, or not a job description are refused with a specific
reason (`not_a_jd` + code). Postings that fail normalisation or the store gate are listed in `data/rejects.jsonl`
and counted in `index_report.json`.
