# Configuration and advanced usage

The [README](../README.md) covers the normal setup. This page is the full reference.

## `rag/.env` settings

Only `OPENROUTER_API_KEY` is required. For a first run, also set `ADMIN_TOKEN`.

| Setting | Default | When to change it |
|---|---|---|
| `OPENROUTER_API_KEY` | *(blank)* | **Required.** Key from <https://openrouter.ai/keys>, with no quotes or spaces. Free models allow 50 requests a day until you have bought 10 credits in total, then 1,000 a day. A full build plus evaluation needs about 850 calls. |
| `ADMIN_TOKEN` | `change-me` | Set a long random string if you want `POST /admin/refresh`; it refuses the default. |
| `JOB_SOURCES` | `dataset,manual` | Add `jsearch` and/or `serpapi` when you have those keys. |
| `JSEARCH_API_KEY` | *(blank)* | RapidAPI key for JSearch: current listings, including LinkedIn's. |
| `SERPAPI_API_KEY` | *(blank)* | SerpApi key for Google Jobs. |
| `SOURCE_MONTHLY_BUDGET_JSEARCH` / `_SERPAPI` | `150` / `80` | Your plan's monthly call limit, or a bit below. The defaults are guesses; check the provider's pricing page. |
| `EMBED_MODEL`, `EMBED_DIMENSIONS` | nemotron-3.5-embed-1b, `1024` | Only if `check_models.py` fails. **Changing either one means rebuilding the index** (`build_index.py --reset`). |
| `EXTRACT_MODEL`, `RERANK_MODEL`, `EXPLAIN_MODEL`, `SUMMARY_MODEL`, `VISION_MODEL` | see `.env.example` | Only if `check_models.py` fails ("404 No endpoints found" = the free model was retired). Fallbacks are in section 6 of the brief. |
| `VECTOR_BACKEND` | `memory` | `qdrant` to use Qdrant. Docker Compose sets this for you. |
| `QDRANT_URL`, `QDRANT_COLLECTION` | `http://localhost:6333`, `jobs_v1` | Only if Qdrant runs elsewhere, or you want a second index. |
| `CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000` | Only if the UI runs at another address. |
| `HYBRID_ALPHA`, `MIN_MATCH_SCORE`, `FRESHNESS_DAYS`, `STALE_INDEX_HOURS`, `SUMMARY_ENABLED`, `SUMMARY_TOP_K` | `0.6`, `0.45`, `30`, `24`, `true`, `10` | Tuning. Change one at a time, only after you have baseline evaluation numbers, and rerun `eval.run_eval` after each change. |

Without live-source keys, results come only from the offline 2023–2024 dataset. These are labelled "snapshot" in the
UI and never shown as live.

## `web/.env.local`

| Setting | Default | Notes |
|---|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | `http://127.0.0.1:8000` | The address **your browser** uses to reach the API. Used only when running the UI without Docker; with Docker it is set in `docker-compose.yml`. |

## Live job sources

Set the keys above, add the source to `JOB_SOURCES`, edit the searches in `rag/resources/seeds.yaml`, then:

```powershell
docker compose run --rm api python scripts/build_index.py --sources jsearch --max-live-calls 10   # adds to the index
docker compose run --rm api python scripts/refresh.py --max-live-calls 20                         # ingest + expire old jobs
```

Manual postings: put JSON files in `rag/data/raw/manual/`, each `[{"url", "title", "company", "description",
"location", "posted_at"}]` with text you copied yourself. Then run `build_index.py --sources manual`.

Nothing in this project fetches linkedin.com. LinkedIn jobs come from the dataset or from licensed job APIs, and
the "Search on LinkedIn" links are opened by you in your browser.

## Evaluation

```powershell
docker compose run --rm api python -m eval.build_gold --known-items 60       # gold set, ~120 calls, once
docker compose run --rm api python -m eval.run_eval --layers A --label baseline
docker compose run --rm api python -m eval.run_eval --layers A,B,C --sample 20
```

Reports are saved to `rag/data/reports/` (JSON + Markdown). Copy the numbers into `REPORT.md`.

## API

| Endpoint | Purpose |
|---|---|
| `POST /jd/parse` | JSON `{text}` or multipart `file` → profile; 422 `not_a_jd` with a reason |
| `POST /match` | `{profile, filters, k}` → ranked results, grounded summary, LinkedIn search links |
| `GET /jobs/{job_uid}` | One stored posting |
| `GET /health` | Status, plus each problem and its fix |
| `GET /examples` | Three example job descriptions |
| `POST /admin/refresh` | Background refresh (header `X-Admin-Token`) |

Interactive docs: <http://127.0.0.1:8000/docs>. Error codes: `config_error` 500, `upstream_model_error` 502,
`upstream_source_error` 502, `index_mismatch` 409, `not_a_jd` 422.

## Implementation notes (deviations from the brief)

- Default vector backend outside Docker is `memory` (a cosine index saved to `rag/data/index/`); Qdrant is used in
  Docker.
- Dataset postings are judged "open" relative to the snapshot date, not today, and labelled "snapshot".
- Match labels are coverage-gated: "good" needs at least 30% of must-have skills, "strong" at least 60%.
- Without a key, `/jd/parse` falls back to a rules-only profile; `/match` still needs the key.
- `web/package.json` overrides `magic-string` to 0.30.21, so Tailwind builds on Node 20.16.
- `rag/requirements.txt` includes `six`, because `kaggle` 2.x imports it without declaring it.
