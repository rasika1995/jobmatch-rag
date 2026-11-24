# JobMatch RAG — Find Open LinkedIn Jobs from a Job Description

**Build Brief & Backlog · Version 1.0 · November 2026**

> **How to use this document.** This is a complete build brief for an engineer and their AI coding agent. Give this file to your AI model and say:
>
> *"Read JobMatch-RAG-Build-Brief.md. Propose a plan for epics E0 and E1 only: modules, data shapes and tests. Do not write code yet. List the non-negotiables as acceptance gates and say how you will check each one."*
>
> Then work through the epics in order (section 9). The brief covers the requirements, reference architecture, models, data sources, project layout, a stage-by-stage guide, a backlog of epics and stories, the evaluation framework, evidence templates and the definition of done. No starter code is provided.

---

## Contents

1. [The brief](#1--the-brief)
2. [Reference architecture](#2--reference-architecture)
3. [How you'll work](#3--how-youll-work)
4. [Project structure](#4--project-structure)
5. [Guidelines](#5--guidelines)
6. [Models and tools](#6--models-and-tools)
7. [Job data sources and datasets](#7--job-data-sources-and-datasets)
8. [Stage-by-stage build guide](#8--stage-by-stage-build-guide)
9. [Build backlog (epics, stories, acceptance)](#9--build-backlog)
10. [Evaluation framework](#10--evaluation-framework)
11. [Evidence templates](#11--evidence-templates)
12. [Definition of done](#12--definition-of-done)
- [Appendix A · Failure modes](#appendix-a--failure-modes)
- [Appendix B · Prompts for your coding agent](#appendix-b--prompts-for-your-coding-agent)
- [Appendix C · Reference schemas and API contract](#appendix-c--reference-schemas-and-api-contract)
- [Appendix D · Assessment rubric](#appendix-d--assessment-rubric)

---

## 1 · The brief

A job seeker or recruiter has a **job description**: one they wrote, one they were sent, or one they like. They want to know **which jobs like it are open right now on LinkedIn**, ranked by how well they match, and **why** each one matches.

Build a retrieval system that takes a job description as input (pasted text, PDF, DOCX or a screenshot) and returns a ranked list of **currently open** job postings. Each result links to the real LinkedIn posting and shows the evidence for the match.

> **Guiding principle: understand the JD, retrieve by meaning, answer with the real posting.**
> Turn the input JD into a structured profile (title, seniority, skills, location, work mode). Search an index of postings by meaning and by exact skills. Return the real posting (title, company, location, link, posted date) with the matching evidence, not a paraphrase.

### The four non-negotiables

| # | Non-negotiable | What it means |
|---|---|---|
| 01 | **Structure the query** | A JD is a long, noisy document. Extract a structured profile (title, seniority, must-have skills, nice-to-have skills, location, remote/hybrid/on-site, employment type) before you search. Don't embed 3 pages of boilerplate and hope. |
| 02 | **Return only open, real postings** | Every result must come from a job source with a resolvable URL and a `fetched_at` time. Stale or closed postings are filtered out or clearly marked. Never invent a job. |
| 03 | **Carry provenance end to end** | `source > source_job_id > url > fetched_at` on every posting, from ingestion to the result card in the UI. A posting that cannot name its source and URL is not shown. |
| 04 | **Explain the match** | Every result shows the matched skills, the missing must-haves and the evidence span from the posting. A score alone is not an answer. |

> **What success looks like.** Paste a "Senior Data Engineer, Python, Spark, AWS, London, hybrid" JD. You get back 10–20 open postings, most relevant first. Each card shows the company, location, posted date, an **Open on LinkedIn** button, a match score, *matched: Python, Spark, Airflow · missing: Databricks*, and a quote from the posting. Then you prove it works with numbers.

### The two fences

- **Compliance is mandatory.** Do **not** scrape linkedin.com, automate a logged-in LinkedIn session or get around its rate limits or robots rules. This breaks LinkedIn's User Agreement and can get accounts banned. Get LinkedIn postings only through **permitted channels**: licensed job-search APIs that index LinkedIn listings, public datasets for offline work, and LinkedIn job-search *deep links* the user opens themselves (section 7).
- **Measure retrieval before generation.** Report retrieval quality (recall@k, nDCG, MRR) on a held-out gold set, by segment, with the LLM out of the loop. A fluent "why this matches" explanation is not evidence.

### Scenario

A software engineer in Colombo is moving into data engineering. A recruiter sent them a JD they liked, but the role is filled. They want to find **10 similar roles open this week**, preferably remote or in their time zone, and to see straight away which skills they are missing for each. They will apply only if they trust the list is current and the links work. Every design decision should answer one question: **would this help them find a real, open, well-matched job faster, and could they trust it enough to spend an evening applying?**

---

## 2 · Reference architecture

Provenance and freshness travel with every posting, from the first fetch to the result card.

### Fig 1 — System architecture

```mermaid
flowchart TB
    U[Job seeker / recruiter<br/>browser] --> UI

    subgraph UI[Web UI - Next.js]
        Q[JD input<br/>paste / upload PDF, DOCX, image]
        F[Filters<br/>location, remote, seniority, posted within]
        G[Summary panel<br/>grounded overview with numbered citations]
        R[Results list<br/>job cards + Open on LinkedIn]
        S[Match evidence panel<br/>matched / missing skills, quote]
        B[Status badge<br/>health, index freshness, model problems]
    end

    UI -- HTTP/JSON --> API

    subgraph API[API service - FastAPI]
        E1[POST /jd/parse]
        E2[POST /match]
        E3[GET /jobs/id]
        E4[GET /health]
        E5[GET /examples]
        E6[POST /admin/refresh]
    end

    subgraph QP[A. QUERY PATH]
        P1[Parse JD<br/>text extract / OCR]
        P2[Profile extraction<br/>LLM -> JDProfile JSON]
        P3[Retrieve<br/>dense + BM25 hybrid<br/>+ payload filters]
        P4[Rerank<br/>skill overlap + optional LLM rerank]
        P5[Explain<br/>matched / missing skills, evidence span]
        P6[Summarise - the G in RAG<br/>grounded overview of top-k<br/>cites results as 1, 2, 3]
    end

    API --> P1 --> P2 --> P3 --> P4 --> P5 --> P6 --> API
    P3 <--> VDB[(Qdrant<br/>vector + payload:<br/>source, job id, url,<br/>posted_at, fetched_at,<br/>status, location, remote,<br/>seniority, skills)]

    subgraph IP[B. INGESTION PATH - scheduled, e.g. every 6 h]
        I1[Job source connectors<br/>JSearch / SerpApi / dataset / manual URLs]
        I2[Normalise<br/>title, location, seniority, salary]
        I3[Enrich<br/>skill extraction, summary]
        I4[Dedupe<br/>same job across sources]
        I5[Embed<br/>same model as queries]
        I6[Upsert<br/>provenance + freshness checked<br/>fail closed]
        I7[Expire<br/>mark closed / stale, delete]
    end
    I1 --> I2 --> I3 --> I4 --> I5 --> I6 --> VDB
    I7 --> VDB

    OR[[OpenRouter<br/>embeddings / text LLM / vision OCR]]
    P2 -.-> OR
    P3 -.-> OR
    P5 -.-> OR
    P6 -.-> OR
    I3 -.-> OR
    I5 -.-> OR

    EV[Evaluation harness<br/>gold JDs -> Layer A retrieval / Layer B match quality / Layer C ops]
    EV -.-> API
```

*Solid lines: data flow. Dotted lines: model calls.*

### The pipeline in nine stages

| # | Stage | What happens |
|---|---|---|
| 1 | **Collect** | Pull postings from permitted job sources (API connectors, dataset loaders, user-supplied URLs). Stamp each with `source`, `source_job_id`, `url` and `fetched_at`. |
| 2 | **Normalise** | Canonical title, seniority level, location (city, country), work mode (remote/hybrid/on-site), employment type, salary range, posted date. |
| 3 | **Enrich** | Extract skills (LLM plus a skill dictionary), write a short search summary, and split the description into sections (responsibilities, requirements, benefits). |
| 4 | **Dedupe and index** | Collapse the same job seen from several sources. Embed the search text. Upsert to Qdrant with provenance, freshness and filter fields in the payload. |
| 5 | **Parse the query JD** | Extract text from paste, PDF, DOCX or image (OCR by vision model). Extract a structured `JDProfile`. |
| 6 | **Retrieve** | Hybrid search (dense plus BM25 on skills and title) with hard filters (open, posted within N days, location, remote). |
| 7 | **Rank and explain** | Combine scores, compute skill overlap, optionally run an LLM rerank on the top 30, and return matched and missing skills plus an evidence span. |
| 8 | **Summarise (the "G" in RAG)** | Give the top-k results (structured facts plus evidence spans only) to the LLM and generate a short **grounded summary**: how many matches, common patterns (location, work mode, seniority), the skills most often required, the user's biggest skill gaps and the strongest fits. Every claim cites result numbers `[1]`, `[3]`. A deterministic validator checks the citations and numbers before display. |
| 9 | **Evaluate** | recall@k, nDCG@10 and MRR by segment; match-explanation and summary faithfulness; freshness and dead-link rate; latency and calls. |

### The data backbone: the JobPosting unit

Every stored job separates **what you search** from **what you return**, tied together by provenance.

```mermaid
flowchart LR
    subgraph SEARCH[search_text - what we EMBED]
        s1[canonical title + seniority]
        s2[extracted skills list]
        s3[requirements + responsibilities summary]
    end
    subgraph RETURN[artefact - what we RETURN]
        r1[original title, company, location]
        r2[original description, unmodified]
        r3[apply / LinkedIn URL]
        r4[posted date, salary if given]
    end
    SEARCH --> PROV
    RETURN --> PROV
    PROV[provenance: source > source_job_id > url > fetched_at<br/>+ status open/closed/unknown, last_verified_at<br/>no URL or no fetched_at = not shown, fail closed]
```

### Fig 3 — Match decision and fail-closed behaviour

```mermaid
flowchart LR
    JD[Input JD] --> PARSE[Parse + extract profile]
    PARSE -->|profile empty / unreadable| ABS1[ABSTAIN: say why<br/>e.g. OCR failed, not a JD]
    PARSE --> RET[Hybrid retrieve top-100<br/>with hard filters]
    RET --> DROP[Drop unsourced / stale / closed]
    DROP -->|nothing left| ABS2[NO MATCHES: say why<br/>and suggest relaxing a filter]
    DROP --> RANK[Rerank + threshold]
    RANK -->|all below min score| ABS3[LOW CONFIDENCE: show top 3<br/>clearly marked as weak]
    RANK --> OUT[Top-k job cards<br/>+ matched/missing skills + evidence + link]
    OUT --> SUM[Generate grounded summary<br/>from top-k facts only]
    SUM --> VAL{Validator:<br/>citations exist?<br/>numbers match facts?<br/>skills in postings?}
    VAL -->|pass| SHOW[Show summary above cards]
    VAL -->|fail after 1 retry| FALLBACK[Show deterministic template summary<br/>+ note: AI summary unavailable]
```

### Design rules that cut across everything

- **One embedding model per index.** Queries and postings use the same model and dimension. Record the model with the index and refuse to query a mismatched one.
- **Freshness is a first-class field.** Every posting carries `posted_at`, `fetched_at`, `last_verified_at` and `status`. The default query filter is `status=open AND posted_at >= now - 30 days`.
- **Hard constraints are filters, not vibes.** Location, remote and seniority go in the Qdrant payload filter, not just the embedding.
- **Free-tier reality.** Model slugs get retired and free endpoints are intermittent. Job-API free tiers have monthly caps. Verify everything up front, cache everything, retry with backoff, and show a clear message when a dependency is down.
- **Light local footprint.** No local models. Only Qdrant, the API service and the UI run on the laptop (16 GB RAM is plenty).

---

## 3 · How you'll work

This is an agent-driven build. You own the architecture and the decisions; your coding agent writes most of the code.

| Rhythm | What to hand your agent |
|---|---|
| Work in thin vertical slices, one epic at a time: ingest → match → UI before polishing any stage. | This brief plus the backlog (section 9) as the plan. |
| Use a feature branch per epic; keep commits small and reviewable. | The four non-negotiables and the compliance fence as acceptance gates it must not skip. |
| Write a test as you finish each stage. Ten fixture postings and two fixture JDs are enough to start. | The failure-mode table (Appendix A) as its debugging checklist. |
| Build the UI thin first: a text box returning five cited job cards beats a beautiful layout with no pipeline behind it. | The schemas and API contract (Appendix C). |
| Record a retrieval baseline the moment matching works end to end, before any tuning. | The model slugs (section 6), with the rule that every slug and API key comes from configuration. |

### Suggested timing (about 8 hours, or two half-days)

| Stage | Minutes | Epics |
|---|---|---|
| 0 Setup, keys, source check | 30 | E0 |
| 1 Collect and normalise postings | 60 | E1 |
| 2 Enrich: skills and search text | 45 | E2 |
| 3 Index and dedupe | 45 | E3 |
| 4 Parse the JD and extract the profile | 45 | E4 |
| 5 Retrieve, rank and measure (baseline) | 60 | E5, E8.1 |
| 6 Diagnose and fix two failure modes | 60 | E8.5 |
| 7 Build the API and UI | 75 | E6, E7 |
| 8 Evaluate match quality and operations | 30 | E8.2–E8.4 |
| 9 Wrap and demo | 30 | E9 |

If time is tight, shorten E8.5 or drop the Could stories first.

---

## 4 · Project structure

Keep the RAG service and the UI as two folders in one repository (a monorepo). The service owns data, models and evaluation; the UI is a thin client over its API. Keep **one module per stage** so you can swap a job source or backend without a rewrite.

> **Rule for the coding agent:** create **exactly** the structure in section 4.1 as the first step of E0 (story E0.4), using the scaffold script in section 4.2. Do not rename, merge or add top-level folders without asking. Every path mentioned elsewhere in this brief refers to this structure. Paths under `data/` are relative to `rag/`.

### Overview (annotated)

```
jobmatch-rag/
  docker-compose.yml          Qdrant (6333 REST + dashboard, 6334 gRPC)
  README.md                   how to run each part (one block per terminal)
  .gitignore                  data/, .env, node_modules, caches, .venv
  rag/                        the RAG service (Python 3.11+)
    .env                      secrets and model slugs (NOT committed)
    .env.example              template: blank keys, default slugs
    requirements.txt
    app/
      config.py               reads env: keys, slugs, backend, dims, freshness window
      schemas.py              JobPosting, Provenance, JDProfile, MatchResult, API types
      openrouter.py           the ONLY module that calls the model API
      sources/                job source connectors, one file each, one interface
        base.py               JobSource protocol: search(query, location, ...) -> list[RawPosting]
        jsearch.py            licensed job-search API connector (LinkedIn listings via publisher field)
        serpapi_jobs.py       Google Jobs via SerpApi (LinkedIn as a "via" source)
        dataset.py            offline loader for the LinkedIn postings dataset (Kaggle CSV)
        manual.py             user-supplied posting URLs + pasted text
      normalise.py            title, seniority, location, work mode, salary, dates
      skills.py               skill dictionary + LLM skill extraction + canonicalisation
      enrich.py               search summary, section split, skill tags (cached)
      dedupe.py               cross-source duplicate detection (fingerprint + similarity)
      store.py                vector-store interface: Qdrant + in-memory; provenance fence
      jd_parse.py             JD input -> text (PDF/DOCX/image) -> JDProfile
      retrieve.py             dense + BM25 hybrid, payload filters, model-mismatch check
      rank.py                 score fusion, skill overlap, optional LLM rerank, thresholds
      explain.py              matched/missing skills, evidence span, short rationale
      summarise.py            grounded summary over top-k (the G in RAG) + citation validator
      linkedin_links.py       builds LinkedIn job-search deep links from a JDProfile
      pipeline.py             build_index: collect > normalise > enrich > dedupe > embed > upsert
      freshness.py            expiry rules, re-verification, status updates
      server.py               FastAPI: /jd/parse /match /jobs/{id} /health /examples /admin/refresh
      diagnostics.py          tiny-call check for every model and every job source
    eval/
      build_gold.py           builds the gold set (known-item + graded) from the dataset
      metrics.py              recall@k, MRR, nDCG@k, precision@k, filter accuracy
      run_eval.py             one command: Layers A, B, C -> report (JSON + markdown)
    scripts/
      check_models.py         confirm each model slug and job-source key is live
      build_index.py          run the ingestion pipeline
      refresh.py              incremental refresh + expiry (cron-able)
    tests/                    wiring tests with fixtures (no network)
      fixtures/               10 postings JSON, 2 JD texts, 1 JD PDF, 1 JD PNG
    data/                     gitignored
      raw/                    downloaded dataset, raw API responses (by source/date)
      cache/                  LLM + embedding caches keyed by content hash
      index_report.json       which embedding model built the index, counts, timings
      gold/                   gold_jds.json, qrels.json
      reports/                eval reports, timestamped
  web/                        the UI (Next.js App Router + TypeScript + Tailwind)
    app/                      page + layout
    components/               JDInput, FilterBar, ProfileChips, JobCard, EvidencePanel,
                              SourcesPanel, StatusBadge, EmptyState
    lib/                      API client + shared types (mirrors schemas.py)
    .env.example              NEXT_PUBLIC_API_BASE_URL
```

### 4.1 Exact folder structure

Every file the project starts with. `(gitignored)` means the path is created locally but never committed. `(generated)` means the file is written by a tool or command, not by hand.

```
jobmatch-rag/
├── .gitignore
├── README.md                          how to run each part (Appendix C.5)
├── REPORT.md                          evidence templates T1–T5, filled in as you go
├── docker-compose.yml
├── docs/
│   ├── JobMatch-RAG-Build-Brief.md    this document
│   ├── data-handling-note.md          E9.2: provenance, compliance, PII, retention
│   └── reflection.md                  E9.3: one-page reflection
│
├── rag/                               RAG service (Python 3.11+)
│   ├── .env                           (gitignored) real keys, copied from .env.example
│   ├── .env.example
│   ├── requirements.txt
│   ├── pytest.ini
│   ├── app/
│   │   ├── __init__.py
│   │   ├── config.py
│   │   ├── schemas.py
│   │   ├── openrouter.py
│   │   ├── sources/
│   │   │   ├── __init__.py            registry: name -> JobSource class
│   │   │   ├── base.py
│   │   │   ├── dataset.py
│   │   │   ├── jsearch.py
│   │   │   ├── serpapi_jobs.py
│   │   │   └── manual.py
│   │   ├── normalise.py
│   │   ├── skills.py
│   │   ├── enrich.py
│   │   ├── dedupe.py
│   │   ├── store.py
│   │   ├── freshness.py
│   │   ├── pipeline.py
│   │   ├── jd_parse.py
│   │   ├── pii.py                     strips emails/phones before any model call
│   │   ├── retrieve.py
│   │   ├── rank.py
│   │   ├── explain.py
│   │   ├── summarise.py
│   │   ├── linkedin_links.py
│   │   ├── diagnostics.py
│   │   └── server.py
│   ├── resources/                     committed reference data (small, hand-curated)
│   │   ├── skills_aliases.json        {"PostgreSQL": ["postgres","psql"], ...}
│   │   ├── soft_skill_stoplist.txt    one per line: communication, team player, ...
│   │   ├── title_synonyms.json        {"product manager": ["pm","product owner"], ...}
│   │   ├── seniority_rules.json       title keywords -> seniority level
│   │   ├── seeds.yaml                 seed searches for live ingestion (family x location)
│   │   └── example_jds/
│   │       ├── senior_data_engineer.txt
│   │       ├── frontend_developer.txt
│   │       └── product_manager.txt
│   ├── eval/
│   │   ├── __init__.py
│   │   ├── build_gold.py
│   │   ├── metrics.py
│   │   └── run_eval.py
│   ├── scripts/
│   │   ├── check_models.py
│   │   ├── build_index.py
│   │   └── refresh.py
│   ├── tests/
│   │   ├── __init__.py
│   │   ├── conftest.py                shared fixtures, fake OpenRouter + fake sources
│   │   ├── fixtures/
│   │   │   ├── postings.json          10 postings incl. 1 duplicate pair, 1 closed, 1 no-URL
│   │   │   ├── jsearch_response.json  saved raw API response (no network in tests)
│   │   │   ├── serpapi_response.json
│   │   │   ├── jd_senior_data_engineer.txt
│   │   │   ├── jd_junior_frontend.txt
│   │   │   ├── jd_junk.txt
│   │   │   ├── jd_sample.pdf
│   │   │   ├── jd_sample.docx
│   │   │   └── jd_screenshot.png
│   │   ├── test_structure.py          fails if any path in section 4.1 is missing
│   │   ├── test_config.py
│   │   ├── test_normalise.py
│   │   ├── test_skills.py
│   │   ├── test_dedupe.py
│   │   ├── test_store_provenance.py
│   │   ├── test_freshness.py
│   │   ├── test_no_linkedin_fetch.py
│   │   ├── test_pii.py
│   │   ├── test_jd_parse.py
│   │   ├── test_retrieve.py
│   │   ├── test_rank.py
│   │   ├── test_explain.py
│   │   ├── test_summarise.py
│   │   ├── test_linkedin_links.py
│   │   ├── test_metrics.py
│   │   └── test_server.py
│   └── data/                          (gitignored, folders kept with .gitkeep)
│       ├── raw/
│       │   ├── linkedin_kaggle/       Kaggle download lands here
│       │   ├── jsearch/<date>/        raw API responses by date
│       │   └── serpapi/<date>/
│       ├── cache/
│       │   ├── llm/                   <sha256>.json
│       │   └── embeddings/            <model>/<sha256>.npy
│       ├── postings/                  <job_uid>.json (the artefact we return)
│       ├── gold/                      gold_jds.json, qrels.json
│       ├── reports/                   eval_<timestamp>.json / .md
│       ├── index_report.json          (generated)
│       ├── rejects.jsonl              (generated)
│       └── usage.jsonl                (generated) one line per model / source call
│
└── web/                               UI (Next.js App Router + TypeScript + Tailwind)
    ├── .env.example                   NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
    ├── .env.local                     (gitignored)
    ├── package.json                   (generated by create-next-app)
    ├── tsconfig.json                  (generated)
    ├── next.config.ts                 (generated)
    ├── postcss.config.mjs             (generated)
    ├── app/
    │   ├── layout.tsx
    │   ├── page.tsx                   wires all components; holds UI state only
    │   └── globals.css
    ├── components/
    │   ├── StatusBadge.tsx
    │   ├── JDInput.tsx                textarea + file drop + "Extract profile"
    │   ├── ExampleJDs.tsx
    │   ├── ProfileChips.tsx           editable title/seniority/skills/location/work mode
    │   ├── FilterBar.tsx
    │   ├── SummaryPanel.tsx           grounded summary, clickable [n]
    │   ├── ResultsList.tsx
    │   ├── JobCard.tsx
    │   ├── SkillChips.tsx             matched (green) / missing (amber)
    │   ├── SourcesExpander.tsx
    │   ├── LinkedInSearchLinks.tsx
    │   ├── EmptyState.tsx             no matches / abstain reason + suggestions
    │   └── ErrorBanner.tsx
    └── lib/
        ├── api.ts                     typed fetch wrappers for every endpoint
        └── types.ts                   mirrors rag/app/schemas.py
```

### 4.2 Scaffold script (run once, from the folder that will contain `jobmatch-rag/`)

Both scripts create the same tree with empty files. They don't overwrite existing files. Run **one** of them, then run the Next.js generator.

**Windows (PowerShell):**

```powershell
$root = "jobmatch-rag"
$dirs = @(
  "docs",
  "rag/app/sources", "rag/resources/example_jds", "rag/eval", "rag/scripts", "rag/tests/fixtures",
  "rag/data/raw/linkedin_kaggle", "rag/data/raw/jsearch", "rag/data/raw/serpapi",
  "rag/data/cache/llm", "rag/data/cache/embeddings", "rag/data/postings",
  "rag/data/gold", "rag/data/reports"
)
$files = @(
  ".gitignore", "README.md", "REPORT.md", "docker-compose.yml",
  "docs/data-handling-note.md", "docs/reflection.md",
  "rag/.env.example", "rag/requirements.txt", "rag/pytest.ini",
  "rag/app/__init__.py", "rag/app/config.py", "rag/app/schemas.py", "rag/app/openrouter.py",
  "rag/app/sources/__init__.py", "rag/app/sources/base.py", "rag/app/sources/dataset.py",
  "rag/app/sources/jsearch.py", "rag/app/sources/serpapi_jobs.py", "rag/app/sources/manual.py",
  "rag/app/normalise.py", "rag/app/skills.py", "rag/app/enrich.py", "rag/app/dedupe.py",
  "rag/app/store.py", "rag/app/freshness.py", "rag/app/pipeline.py", "rag/app/jd_parse.py",
  "rag/app/pii.py", "rag/app/retrieve.py", "rag/app/rank.py", "rag/app/explain.py",
  "rag/app/summarise.py", "rag/app/linkedin_links.py", "rag/app/diagnostics.py", "rag/app/server.py",
  "rag/resources/skills_aliases.json", "rag/resources/soft_skill_stoplist.txt",
  "rag/resources/title_synonyms.json", "rag/resources/seniority_rules.json", "rag/resources/seeds.yaml",
  "rag/resources/example_jds/senior_data_engineer.txt", "rag/resources/example_jds/frontend_developer.txt",
  "rag/resources/example_jds/product_manager.txt",
  "rag/eval/__init__.py", "rag/eval/build_gold.py", "rag/eval/metrics.py", "rag/eval/run_eval.py",
  "rag/scripts/check_models.py", "rag/scripts/build_index.py", "rag/scripts/refresh.py",
  "rag/tests/__init__.py", "rag/tests/conftest.py",
  "rag/tests/test_structure.py", "rag/tests/test_config.py", "rag/tests/test_normalise.py",
  "rag/tests/test_skills.py", "rag/tests/test_dedupe.py", "rag/tests/test_store_provenance.py",
  "rag/tests/test_freshness.py", "rag/tests/test_no_linkedin_fetch.py", "rag/tests/test_pii.py",
  "rag/tests/test_jd_parse.py", "rag/tests/test_retrieve.py", "rag/tests/test_rank.py",
  "rag/tests/test_explain.py", "rag/tests/test_summarise.py", "rag/tests/test_linkedin_links.py",
  "rag/tests/test_metrics.py", "rag/tests/test_server.py"
)
foreach ($d in $dirs) { New-Item -ItemType Directory -Force -Path (Join-Path $root $d) | Out-Null }
foreach ($f in $files) {
  $p = Join-Path $root $f
  if (-not (Test-Path $p)) { New-Item -ItemType File -Path $p | Out-Null }
}
# keep empty data folders visible in the tree (contents stay gitignored)
Get-ChildItem -Path "$root/rag/data" -Recurse -Directory | ForEach-Object {
  $k = Join-Path $_.FullName ".gitkeep"; if (-not (Test-Path $k)) { New-Item -ItemType File -Path $k | Out-Null }
}
Copy-Item "JobMatch-RAG-Build-Brief.md" "$root/docs/" -ErrorAction SilentlyContinue
Write-Host "Scaffold created in $root"
```

**macOS / Linux / Git Bash:**

```bash
root=jobmatch-rag
mkdir -p $root/{docs,rag/{app/sources,resources/example_jds,eval,scripts,tests/fixtures},rag/data/{raw/{linkedin_kaggle,jsearch,serpapi},cache/{llm,embeddings},postings,gold,reports}}
cd $root
touch .gitignore README.md REPORT.md docker-compose.yml docs/{data-handling-note,reflection}.md
cd rag
touch .env.example requirements.txt pytest.ini
touch app/{__init__,config,schemas,openrouter,normalise,skills,enrich,dedupe,store,freshness,pipeline,jd_parse,pii,retrieve,rank,explain,summarise,linkedin_links,diagnostics,server}.py
touch app/sources/{__init__,base,dataset,jsearch,serpapi_jobs,manual}.py
touch resources/{skills_aliases.json,soft_skill_stoplist.txt,title_synonyms.json,seniority_rules.json,seeds.yaml}
touch resources/example_jds/{senior_data_engineer,frontend_developer,product_manager}.txt
touch eval/{__init__,build_gold,metrics,run_eval}.py scripts/{check_models,build_index,refresh}.py
touch tests/{__init__,conftest,test_structure,test_config,test_normalise,test_skills,test_dedupe,test_store_provenance,test_freshness,test_no_linkedin_fetch,test_pii,test_jd_parse,test_retrieve,test_rank,test_explain,test_summarise,test_linkedin_links,test_metrics,test_server}.py
find data -type d -exec touch {}/.gitkeep \;
cd ../..
cp JobMatch-RAG-Build-Brief.md $root/docs/ 2>/dev/null || true
echo "Scaffold created in $root"
```

**Then generate the UI** (from inside `jobmatch-rag/`) and add the component files:

```bash
npx create-next-app@15 web --typescript --tailwind --eslint --app --no-src-dir --import-alias "@/*" --use-npm
cd web
mkdir -p components lib
touch components/{StatusBadge,JDInput,ExampleJDs,ProfileChips,FilterBar,SummaryPanel,ResultsList,JobCard,SkillChips,SourcesExpander,LinkedInSearchLinks,EmptyState,ErrorBanner}.tsx
touch lib/{api,types}.ts .env.example
cd ..
```

(On PowerShell without Git Bash, create the `components/` and `lib/` files with `New-Item -ItemType File`, as in the script above.)

The fixture binaries (`jd_sample.pdf`, `jd_sample.docx`, `jd_screenshot.png`) aren't created empty. Have the agent generate them in `tests/conftest.py` or with a one-off script: a PDF made with PyMuPDF, a DOCX made with python-docx, and a PNG screenshot of a JD text rendered with Pillow.

### 4.3 Starter contents for the root files

**`.gitignore`**

```gitignore
# secrets
.env
.env.local
rag/.env
# python
.venv/
__pycache__/
*.pyc
.pytest_cache/
# data (keep folder skeleton only)
rag/data/**
!rag/data/**/
!rag/data/**/.gitkeep
# node
web/node_modules/
web/.next/
# os / editor
.DS_Store
Thumbs.db
.vscode/
```

**`docker-compose.yml`**

```yaml
services:
  qdrant:
    image: qdrant/qdrant:v1.13.4   # pin a tag; check hub.docker.com/r/qdrant/qdrant for the current one
    ports:
      - "6333:6333"   # REST + dashboard (http://localhost:6333/dashboard)
      - "6334:6334"   # gRPC
    volumes:
      - qdrant_storage:/qdrant/storage
    restart: unless-stopped
volumes:
  qdrant_storage:
```

**`rag/requirements.txt`** (pin exact versions with `pip freeze` after the first working install)

```text
fastapi
uvicorn[standard]
python-multipart
pydantic>=2
pydantic-settings
python-dotenv
openai
httpx
tenacity
qdrant-client
rank-bm25
rapidfuzz
pymupdf
python-docx
pillow
pycountry
geonamescache
pyyaml
pandas
apscheduler
kaggle
pytest
```

**`rag/.env.example`**

```dotenv
# --- OpenRouter (required) ---
OPENROUTER_API_KEY=
EMBED_MODEL=nvidia/nemotron-3.5-embed-1b:free
EMBED_DIMENSIONS=1024
EXTRACT_MODEL=nvidia/nemotron-3-ultra-550b-a55b:free
RERANK_MODEL=nvidia/nemotron-3-ultra-550b-a55b:free
EXPLAIN_MODEL=nvidia/nemotron-3.5-lightning:free
SUMMARY_MODEL=nvidia/nemotron-3-ultra-550b-a55b:free
VISION_MODEL=nvidia/nemotron-3.5-super-vl:free
SUMMARY_ENABLED=true
SUMMARY_TOP_K=10

# --- Job sources ---
JOB_SOURCES=dataset,manual
JSEARCH_API_KEY=
SERPAPI_API_KEY=
SOURCE_MONTHLY_BUDGET_JSEARCH=150
SOURCE_MONTHLY_BUDGET_SERPAPI=80

# --- Retrieval / freshness ---
VECTOR_BACKEND=qdrant
QDRANT_URL=http://localhost:6333
QDRANT_COLLECTION=jobs_v1
HYBRID_ALPHA=0.6
MIN_MATCH_SCORE=0.45
FRESHNESS_DAYS=30
STALE_INDEX_HOURS=24

# --- Service ---
CORS_ORIGINS=http://localhost:3000
ADMIN_TOKEN=change-me
```

**`rag/pytest.ini`**

```ini
[pytest]
testpaths = tests
pythonpath = .
addopts = -q
```

**`rag/tests/test_structure.py`** (the structure gate)

```python
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]   # jobmatch-rag/
REQUIRED = [
    "docker-compose.yml", "README.md", "REPORT.md",
    "rag/app/config.py", "rag/app/schemas.py", "rag/app/openrouter.py",
    "rag/app/sources/base.py", "rag/app/store.py", "rag/app/retrieve.py",
    "rag/app/rank.py", "rag/app/explain.py", "rag/app/summarise.py", "rag/app/server.py",
    "rag/resources/skills_aliases.json", "rag/resources/seeds.yaml",
    "rag/eval/run_eval.py", "rag/scripts/check_models.py",
    "web/app/page.tsx", "web/components/JobCard.tsx", "web/components/SummaryPanel.tsx",
    "web/lib/api.ts", "web/lib/types.ts",
]

def test_required_paths_exist():
    missing = [p for p in REQUIRED if not (ROOT / p).exists()]
    assert not missing, f"Missing paths from section 4.1: {missing}"
```

(Extend `REQUIRED` to the full section 4.1 list once the scaffold exists.)

### Module responsibilities

| Module | Epic | Responsibility |
|---|---|---|
| `config` | E0 | Single source of truth for keys, model slugs, vector backend, dimensions and the freshness window. Nothing else reads the environment. |
| `openrouter` | E0, E2, E4 | All model calls: embeddings, extraction, OCR by vision, rerank and explanations. Caching, retries with backoff, and readable errors that name the model. |
| `sources/*` | E1 | One connector per permitted source behind the `JobSource` interface. Rate-limit aware. Saves raw responses to disk. **No linkedin.com scraping.** |
| `normalise` | E1 | Deterministic normalisation: title, seniority, location, work mode, salary and dates. Unit-tested. |
| `skills`, `enrich` | E2 | Skill extraction and canonicalisation (for example "Postgres" → "PostgreSQL", "k8s" → "Kubernetes"), search summary, sections. Cached. |
| `dedupe` | E3 | Collapses the same job seen from several sources and keeps every source URL. |
| `store` | E3 | Vector-store interface with two backends. Enforces provenance and freshness fields at write time (fail closed). |
| `jd_parse` | E4 | Input file → text; text → `JDProfile` (validated JSON); rejects non-JD input. |
| `retrieve`, `rank` | E5 | Hybrid search, payload filters, fusion, skill overlap, optional LLM rerank, minimum-score threshold. |
| `explain` | E6 | Matched and missing skills (deterministic), an evidence span quoted from the posting, an optional one-line rationale (LLM, grounded). |
| `summarise` | E6 | Builds a facts pack from the top-k (numbered results, skills, locations, work modes, evidence spans, aggregate counts computed in code), calls the LLM for a cited summary, validates citations, numbers and skills, and falls back to a deterministic template on failure. |
| `linkedin_links` | E6 | Deep links to LinkedIn's own job search for the profile: keywords, location, remote flag, date posted. The user opens them; no fetching. |
| `freshness` | E3, E5 | Expiry by age, re-verification via the source API, status updates and stale-index warnings. |
| `server` | E6 | HTTP API used by the UI and the evaluator. Distinct errors for configuration, upstream-model and upstream-source problems. |
| `eval` | E8 | Gold-set metrics for Layers A, B and C; one command; saved per-JD results. |
| `web` | E7 | JD input, filters, profile chips, job cards, evidence panel, sources panel and status badge. No business logic. |

### Configuration (suggested names)

| Setting | Purpose |
|---|---|
| `OPENROUTER_API_KEY` | Required. A missing key stops the run before any call. |
| `EMBED_MODEL` | Embedder slug. Changing it means rebuilding the index. |
| `EMBED_DIMENSIONS` | Optional truncation (for example 1024 of 2048). |
| `EXTRACT_MODEL` | LLM for JD-profile and posting-skill extraction (JSON output). |
| `RERANK_MODEL` / `EXPLAIN_MODEL` | LLM for the optional rerank and the one-line rationale. |
| `SUMMARY_MODEL` | LLM for the grounded results summary (default: the recommended text model). |
| `SUMMARY_ENABLED`, `SUMMARY_TOP_K` | Turn the summary on or off (default on); how many results it may read (default 10). |
| `VISION_MODEL` | OCR-by-vision for screenshot or scanned-PDF JDs. |
| `JOB_SOURCES` | Comma list, for example `dataset,jsearch,serpapi,manual`. |
| `JSEARCH_API_KEY`, `SERPAPI_API_KEY` | Job-source keys. A source with a missing key is disabled with a clear health message. |
| `SOURCE_MONTHLY_BUDGET_<NAME>` | Hard cap on calls per source per month; the connector refuses once it is reached. |
| `FRESHNESS_DAYS` | Default "posted within" window (default 30). |
| `STALE_INDEX_HOURS` | Health turns degraded if the last refresh is older than this (default 24). |
| `VECTOR_BACKEND`, `QDRANT_URL`, `QDRANT_COLLECTION` | `qdrant` or `memory`; where Qdrant lives. |
| `HYBRID_ALPHA` | Weight of dense against BM25 in score fusion (default 0.6). |
| `MIN_MATCH_SCORE` | Below this a result is marked weak (default tuned on the dev set). |
| `CORS_ORIGINS` | Which UI origins may call the API. |

### Git workflow

- One feature branch per epic, small commits, and merge when the epic's acceptance criteria are met.
- Never commit keys, `data/`, `.venv` or `node_modules`.
- Tag the commit where you recorded the Layer A baseline (`baseline-v1`) so before-and-after numbers can be reproduced.

---

## 5 · Guidelines

### Engineering

- **Provenance is sacred.** If a posting cannot name its source, ID and URL, it cannot be shown. Carry `source > source_job_id > url > fetched_at` from the connector to the job card.
- **Fresh or flagged.** Applying to a closed job wastes an evening and destroys trust. Filter by status and age by default. Show "posted N days ago" and "verified N hours ago" on every card.
- **Fail closed.** Prefer "no good matches; try relaxing the location filter" over padding the list with weak matches. A confident 95% badge on an irrelevant job is the most damaging outcome.
- **Keep the original.** Never rewrite the posting the user sees. The search text (summary plus skills) is separate from the artefact (original title, company and description).
- **Structure beats embedding.** Seniority, location and work mode are filters. Skills are matched exactly *and* semantically. Embeddings handle the long tail of meaning.
- **Measure by segment.** A good aggregate can hide that senior roles or non-English titles retrieve badly. Break metrics out by job family and seniority, and measure retrieval before any LLM rerank or explanation.
- **One embedder per index.** Use the same model for queries and postings, record it, and rebuild when it changes.
- **Cache the expensive calls.** Skill extraction, summaries and embeddings are metered. Cache by content hash, and re-enrich only postings whose description changed.
- **Respect every quota.** Job-API free tiers are monthly. Budget them in config, log every call and stop before you exceed the cap.
- **Record a baseline before tuning,** so every change has a before and an after.

### Compliance and privacy

> **LinkedIn terms.** LinkedIn's User Agreement forbids scraping, crawling and automated access to its site, including logged-out job pages, without permission. LinkedIn's official Jobs APIs are for approved partners who **post** jobs, not for searching them. So this system:
> 1. gets LinkedIn listings only through **licensed third-party job-search APIs** that index public listings and return the LinkedIn apply URL, or through **public research datasets** for offline development;
> 2. generates **LinkedIn job-search deep links** that the user opens in their own browser;
> 3. never stores LinkedIn credentials, never automates a browser against linkedin.com and never fetches linkedin.com pages server-side.
>
> Re-read each provider's terms before use and say in your data-handling note which ones you relied on.

> **Personal data.** A JD the user pastes may contain a recruiter's name or email, and a CV (if you later add CV matching) is personal data. Free model endpoints may log prompts. Strip emails and phone numbers from input before any model call, never send a CV to a free endpoint in production, and don't persist user inputs beyond the session unless the user opts in. Discuss this in your data-handling note.

### Working with your agent

- Give it the plan, then let it propose an approach. Correct the plan, not every line.
- Make it write the provenance fence test, the freshness filter test and the per-segment evaluation. Don't accept a stage without them.
- Keep it modular (one module per stage) so you can swap a job source without a rewrite.
- When it gets stuck, point it at Appendix A rather than prescribing the fix.

---

## 6 · Models and tools

All models are called through **OpenRouter's OpenAI-compatible API** (base URL `https://openrouter.ai/api/v1`). The slugs below were current on OpenRouter's free lists in late November 2026. **Free listings rotate and get retired, so re-check at the start of every session** and keep every slug in configuration.

> **Free-tier limits (OpenRouter).** Every `:free` model is capped at **20 requests a minute**. The daily cap is **50 requests** if you have bought fewer than 10 credits in total, and **1,000 a day** once you have bought at least 10. Free models don't spend credits, so a one-time 10-credit top-up just lifts the daily cap. A full build and evaluation needs roughly 300–600 calls (section 6.6), so plan for the top-up or share one funded key per team.

### 6.1 Embeddings

| Model slug | Context | Role |
|---|---|---|
| `nvidia/nemotron-3.5-embed-1b:free` | 32,768 | **Default.** 2,048-dim vectors, truncatable to 1,024. Long context fits a whole JD. |
| `nvidia/nemotron-3.5-embed-8b:free` | 32,768 | **Quality upgrade.** Build a second index and compare recall. Check the vector size before creating the collection. |
| `nvidia/nemotron-3-embed-1b:free` | 4,096 | **Text-only fallback.** Short context: embed the summary plus skills, not the full description. |

Last resort if every free embedder is down: a cheap paid text embedder (for example `baai/bge-m3` or `qwen/qwen3-embedding-8b`, about US$0.01 per million tokens). **Never mix embedders in one index.**

### 6.2 Text LLMs (extraction, rerank, explanation)

| Model slug | Context | Role |
|---|---|---|
| `nvidia/nemotron-3-ultra-550b-a55b:free` | 1,000,000 | **Recommended** for JD-profile extraction, the LLM rerank and the grounded results summary (quality and faithfulness matter most here). |
| `nvidia/nemotron-3.5-lightning:free` | 1,000,000 | **Lower latency.** Use for bulk posting-skill extraction during ingestion and for one-line explanations. |
| `baidu/ernie-5.5-flash-preview:free` | 1,024,000 | Alternative; reasoning is always on, so expect slower answers. |
| `openrouter/free` | router | Auto-router to any available free model. Last resort; record which model actually answered. |

### 6.3 Vision (JD screenshots and scanned PDFs)

| Model slug | Role |
|---|---|
| `nvidia/nemotron-3.5-super-vl:free` | **Recommended** OCR-by-vision for screenshot JDs. Switch reasoning off. |
| `google/gemma-4-31b-it:free` | Fallback 1. |
| `google/gemma-4-26b-a4b-it:free` | Fallback 2 (lighter). |

### 6.4 Choosing and switching models

- Start with the recommended row. Change a slug only when the model check fails or you are rate-limited.
- **Reasoning models spend tokens thinking.** With a small `max_tokens` the visible JSON can come back empty. Switch reasoning off, or raise the limit, and treat an empty or invalid JSON response as a caught error that is retried once and then reported.
- **Ask for JSON and validate it.** Use `response_format={"type":"json_object"}` where supported and always validate with Pydantic. On a validation failure, retry once with the error message, then fail with a clear reason.
- If you change the embedding model, change nothing else at the same time, rebuild the index and re-run Layer A.

### 6.5 Check the live lists yourself

- All free text and vision models: `https://openrouter.ai/api/v1/models?max_price=0`
- Free models that accept images: `https://openrouter.ai/api/v1/models?input_modalities=image&max_price=0`
- Embedding models (look for `:free`): `https://openrouter.ai/api/v1/embeddings/models`

### 6.6 Call budget (plan this before you start)

One request is one call; a batch of texts sent to the embeddings endpoint counts as one. The estimates below assume a 5,000-posting development slice and 60 gold JDs.

| Activity | Calls | How to keep it low |
|---|---|---|
| Model and source readiness check | 5–10 | One tiny call per role and per source. |
| Posting skill extraction | 5,000 → **~250** | Use the skill dictionary first. Call the LLM only for postings where the dictionary finds fewer than 3 skills, and batch 10–20 postings per call as a JSON array. Cache. |
| Embedding postings | ~320 | Batch 16 texts per call; cache by content hash. |
| Gold-JD profile extraction | 60 | Cache; run once. |
| Layer A: embedding 60 JD queries | 4 | Batch. |
| Layer B: LLM rerank (top 30, one call per JD) | 60 | Sample 20 while developing; run all 60 once at the end. |
| Layer B: LLM judge for relevance spot-checks | 60 | Use the judge only on a sample; hand-check 10. |
| Layer B: grounded summaries on 20 gold JDs | 20 | One call per match; cache by (profile hash + result IDs). |
| UI exploration and demo | 60–100 | About 3–4 calls per match (extract, embed, summary, optional explain). |
| **Total** | **~850** | **Over the 50-a-day cap; inside 1,000 a day.** Spread ingestion over two days or top up. At 20 a minute, 320 embedding calls take at least 16 minutes. |

**Job-source budget (separate from OpenRouter).** Free tiers on job-search APIs are typically **a few hundred requests a month**; check the current number on each provider's pricing page. A 10-results-per-page search costs one request. Plan, for example, 20 seed queries × 5 pages = 100 requests per refresh, and refresh once a day at most during the build.

### 6.7 Local tools (lightweight, no GPU)

| Layer | Recommended | Alternatives |
|---|---|---|
| JD file → text | PyMuPDF (PDF), python-docx (DOCX) | pdfplumber, Docling, Unstructured |
| Scanned PDF / screenshot | Vision model via OpenRouter | Tesseract (pytesseract) |
| Vector database | Qdrant in Docker (dashboard on 6333) | Chroma, in-memory index |
| Lexical search | `rank_bm25` over title + skills + summary | Qdrant sparse vectors (BM25/SPLADE) |
| Fuzzy matching / dedupe | `rapidfuzz` | `datasketch` (MinHash) |
| Location normalisation | `geonamescache` / `pycountry` | a simple city → country table |
| Validation | Pydantic v2 | dataclasses + manual checks |
| HTTP client | `httpx` with `tenacity` retries | `requests` |
| API client (models) | `openai` Python SDK pointed at OpenRouter | `httpx` |
| Service | FastAPI + Uvicorn | Flask |
| UI | Next.js (App Router, TypeScript, Tailwind) | Streamlit or Gradio (pure Python) |
| Scheduling | `APScheduler` in the service, or a cron job running `scripts/refresh.py` | GitHub Actions cron |

---

## 7 · Job data sources and datasets

Three tiers, so you can start offline in minutes and add live data when the pipeline works. **Re-check every licence and term of service before use**; providers change their plans and terms often.

| Tier | What | Use it for |
|---|---|---|
| **A — start here (offline)** | Public LinkedIn job-postings dataset (Kaggle, about 120k+ postings with title, company, location, description, skills, work type, listed time and the posting URL) | The whole pipeline end to end, the gold set, the baseline. No quotas. Note: postings are historical, so "open" means *open in the dataset snapshot*. |
| **B — live, permitted** | Licensed job-search APIs that index public listings, including LinkedIn's: **JSearch** (RapidAPI / OpenWeb Ninja, aggregated from Google for Jobs; returns `job_publisher` such as "LinkedIn" and `job_apply_link`) and **SerpApi Google Jobs** (`engine=google_jobs`; `via` and `apply_options` include LinkedIn links) | Real, currently open postings with LinkedIn URLs. Filter or label results by publisher = LinkedIn. |
| **C — user-driven** | (1) **LinkedIn job-search deep links** built from the JD profile, which the user opens themselves; (2) **manual import**: the user pastes a LinkedIn job URL plus the description text they copied | Covering what the APIs miss, with no automated access to linkedin.com. |
| **D — optional** | Adzuna API (free developer tier; not LinkedIn, but good breadth), Arbeitnow, Remotive / RemoteOK public feeds (remote roles) | Broader coverage, a second source for the dedupe logic, or a remote-only demo. |

### 7.1 Tier A — offline dataset

- **Dataset:** "LinkedIn Job Postings (2023–2024)" on Kaggle (search `arshkon/linkedin-job-postings`). Main file `postings.csv`, plus `jobs/job_skills.csv`, `jobs/salaries.csv`, `mappings/skills.csv` and `companies/*`.
- Check the licence on the dataset card and use the data for research and development only.
- **Download:**

```bash
pip install kaggle            # put kaggle.json in ~/.kaggle (Windows: %USERPROFILE%\.kaggle)
kaggle datasets download -d arshkon/linkedin-job-postings -p data/raw/linkedin_kaggle --unzip
```

- **Slice for development:** take 5,000 postings stratified across 6–8 job families (software, data, product, design, marketing, sales, finance, operations). Keep the full set for the "measure at scale" run.
- **Field mapping (verify column names after download):** `job_id` → `source_job_id`; `job_posting_url` → `url`; `listed_time` / `original_listed_time` (epoch ms) → `posted_at`; `expiry` → `expires_at`; `formatted_experience_level` → `seniority`; `formatted_work_type` → `employment_type`; `remote_allowed` → `work_mode`; `location` → normalise; `skills_desc` + `job_skills` → seed skills.
- Treat `source = "linkedin_dataset"` and set `fetched_at` to the snapshot date, **not** today. The UI must label these postings as "from dataset snapshot (date)" and must not present them as live.

### 7.2 Tier B — live APIs (permitted access to LinkedIn listings)

**JSearch** (RapidAPI marketplace / OpenWeb Ninja)

- Endpoint pattern: `GET https://jsearch.p.rapidapi.com/search?query=<title> in <location>&page=1&num_pages=1&date_posted=week&remote_jobs_only=false`
- Headers: `X-RapidAPI-Key`, `X-RapidAPI-Host: jsearch.p.rapidapi.com`.
- Useful fields: `job_id`, `job_title`, `employer_name`, `job_publisher`, `job_apply_link`, `job_description`, `job_city`, `job_country`, `job_is_remote`, `job_posted_at_datetime_utc`, `job_offer_expiration_datetime_utc`, `job_required_skills`, `job_min_salary` / `job_max_salary`.
- Keep results where `job_publisher == "LinkedIn"` or `apply_options` contains a linkedin.com URL. Store all other publishers too, marked as non-LinkedIn, so you can offer a "LinkedIn only" toggle.
- A `job-details` endpoint re-verifies a single job, which is useful for the freshness check.

**SerpApi — Google Jobs**

- `GET https://serpapi.com/search.json?engine=google_jobs&q=<query>&location=<location>&api_key=...` (paginate with `next_page_token`).
- Useful fields: `title`, `company_name`, `location`, `via` (for example "via LinkedIn"), `description`, `detected_extensions.posted_at`, `apply_options[].link`, `job_id`.
- Relative dates ("3 days ago") must be converted to `posted_at` against `fetched_at`.

**Seed queries for ingestion.** The live index is built from **seed searches**, not by crawling. For each target job family × location, run 1–5 pages. Store the seed list in `rag/resources/seeds.yaml` (committed) so ingestion is reproducible. **Also run an on-demand search:** when a user's JD matches nothing fresh in the index, call the API once with the extracted title + location (budget permitting), ingest the results and re-rank. Mark these as "fetched just now".

### 7.3 Tier C — LinkedIn deep links (no fetching)

Build links like the one below and show them as "Search this on LinkedIn":

```
https://www.linkedin.com/jobs/search/?keywords=<url-encoded title + top 3 skills>&location=<url-encoded location>&f_TPR=r604800&f_WT=<1 on-site | 2 remote | 3 hybrid>
```

`f_TPR=r86400` is the past 24 hours and `r604800` the past week. Treat these parameters as observed, undocumented behaviour: verify them in a browser and degrade gracefully if they change. The system **does not fetch** these URLs; the user opens them.

### 7.4 Gold set (what you evaluate against)

There is no off-the-shelf "JD → relevant LinkedIn jobs" benchmark, so you build one from Tier A in two parts:

1. **Known-item set (automatic, about 200 JDs).** Pick a posting P. Ask the LLM to **rewrite** it as a new JD for a similar role at a different (fictional) company: change the wording, the order and the boilerplate, but keep the role, seniority, core skills and location. P is the gold answer. This tests whether retrieval finds the source posting through paraphrase. Exclude P's exact duplicates from scoring.
2. **Graded relevance set (human, 30–60 JDs).** Use real-looking JDs (write them, or take postings held out of the index). For each, pool the top 20 from three systems (BM25-only, dense-only, hybrid) and label each pooled posting **2 = strong match** (same role family, compatible seniority, at least 70% of must-have skills), **1 = partial**, **0 = not relevant**. Use an LLM judge to pre-label and then **hand-check every label marked 2 and a sample of the rest**. Record the agreement rate.

Tag every gold JD with a **segment**: job family, seniority (junior / mid / senior / lead), work mode, and whether the title is an unusual phrasing (for example "Data Ninja"). Save as `data/gold/gold_jds.json` and `data/gold/qrels.json` (Appendix C).

---

## 8 · Stage-by-stage build guide

Work through the stages in order. Each one gives the goal, the steps, the evidence to keep and the traps that catch most teams. The epics in section 9 are the same work, cut into backlog items.

### Stage 0 · Setup and source check (30 min)

**Goal.** A workspace where every model answers, every enabled job source answers and Qdrant is up.

1. Create the monorepo (`rag/`, `web/`), a Python 3.11+ virtualenv, and `config.py` reading `.env`. Add `.env.example` with blank keys.
2. Create an OpenRouter key and check your credit history (under 10 credits bought means 50 calls a day).
3. Get the job-source keys you plan to use (RapidAPI for JSearch, SerpApi). Note each monthly free quota in `.env` as `SOURCE_MONTHLY_BUDGET_*`.
4. Write `scripts/check_models.py`: one embeddings call, one JSON chat call and one vision call with a tiny image, plus one search call per enabled job source. Print OK or FAIL with the model or source name, latency and the exact error.
5. `docker compose up -d qdrant`; create and delete a test collection. Or choose `VECTOR_BACKEND=memory`.
6. Download the Tier A dataset and open 10 postings by hand: one with a clear skills list, one with a vague title, one remote, one senior, one with salary.
7. **Write down your prediction:** which segment will retrieve worst, and why?

**Checkpoint.** T1 readiness log (all OK, or FAIL with a reason); Qdrant confirmed; prediction recorded.
**Watch out.** Spaces or quotes around keys; a retired slug copied from an old doc; burning a job-API quota on manual testing.

### Stage 1 · Collect and normalise postings (60 min)

**Goal.** Postings from at least two sources in one canonical `JobPosting` shape, each with full provenance.

1. Define `JobSource` (Appendix C) and implement `dataset.py` first, then one live connector.
2. Save raw responses to `data/raw/<source>/<date>/<query-hash>.json` before parsing. Parsing must be re-runnable without new API calls.
3. Normalise:
   - **title** → lowercase, strip seniority words and noise ("!!!", "URGENT", location suffixes) into `title_canonical`, and keep `title_original`;
   - **seniority** → `intern | junior | mid | senior | lead | principal | manager | director | unknown`, from the explicit field or title rules;
   - **location** → `{city, region, country_code}`; **work mode** → `remote | hybrid | onsite | unknown`;
   - **dates** → UTC ISO; relative "3 days ago" resolved against `fetched_at`;
   - **salary** → `{min, max, currency, period}` or null.
4. Reject (do not drop silently) any posting missing `source`, `source_job_id`, `url` or `fetched_at`. Write rejections with a reason to `data/rejects.jsonl`.
5. Report counts per source, per work mode and per seniority, plus the reject count by reason.

**Checkpoint.** Counts table; rejects file; 5 postings spot-checked against the source (URL opens, title and company match).
**Watch out.** Epoch milliseconds read as seconds (dates in 1970 or 50,000 AD); "Remote" put into the city field; duplicate pages from pagination.

### Stage 2 · Enrich: skills and search text (45 min)

**Goal.** Every posting has a canonical skills list and a compact search text, and the original description is untouched.

1. Build a **skill dictionary**: start from the dataset's skills mapping plus a curated list of about 500–1,500 tech and business skills, each with aliases (`{"PostgreSQL": ["postgres","psql"], "Kubernetes": ["k8s"]}`). Use whole-word, case-insensitive matching.
2. Run the dictionary first. For postings with fewer than 3 skills found, call the LLM in **batches of 10–20 postings** with a strict JSON schema: `must_have`, `nice_to_have`, `years_experience`, `responsibilities_summary` (≤ 60 words).
3. Canonicalise LLM skills through the alias table. Keep unknown skills but flag them (`skill_canonical=false`). Review the top 50 unknowns and grow the dictionary.
4. Build `search_text` = `title_canonical | seniority | must-have skills | nice-to-have skills | responsibilities_summary`. Keep it under about 1,500 characters.
5. Cache every LLM output by `sha256(description)`. A re-run must cost **zero** calls.
6. Spot-check 10 postings: are the skills actually in the description? Are any important skills missing?

**Checkpoint.** Skill-coverage stats (mean skills per posting, % with ≥ 3), cache hit rate on a re-run, 10-posting spot-check.
**Watch out.** The LLM inventing skills not in the text (keep only skills that appear in the description or are clear synonyms of words in it); "Communication" and "Team player" crowding out real skills (keep a soft-skill stoplist); an empty JSON response because reasoning used the token budget.

### Stage 3 · Dedupe and index (45 min)

**Goal.** One Qdrant collection, one point per real job, provenance and filter fields in the payload.

1. **Dedupe.** Fingerprint = `normalise(company) + title_canonical + city`. Candidates with the same fingerprint, or with fuzzy title ≥ 90 + same company + posted within 7 days, are the same job. Keep the **earliest** `posted_at` and the **latest** `last_verified_at`, and store every source URL in `sources[]` with LinkedIn first if present.
2. Create the collection: vector size = embedder dimension (or truncated), cosine distance. Add **payload indexes** for `status`, `posted_at`, `country_code`, `work_mode`, `seniority`, `job_family` and `is_linkedin`.
3. Embed `search_text` in batches of 16 and upsert vector + payload (Appendix C). The **store rejects** any point missing provenance or freshness fields and logs the rejection.
4. Write `index_report.json`: embedding model, dimensions, points per source, family and seniority, duplicates merged, rejects, ingestion time and index size.
5. Implement `freshness.py`: `status=closed` if `expires_at < now` or the source says closed; `status=stale` if `posted_at` is older than `FRESHNESS_DAYS * 2`; delete points older than 90 days.

**Checkpoint.** Index report; a screenshot of points in the Qdrant dashboard; a test showing a broken posting is refused; a test showing a mismatched embedding model is refused at query time.
**Watch out.** Deduping across different cities of the same company (two different jobs); payload filters with no payload index (slow); forgetting to reset the collection before a rebuild, which leaves stale vectors.

### Stage 4 · Parse the input JD (45 min)

**Goal.** Any JD input becomes a validated `JDProfile`, or a clear refusal.

1. Accept: plain text (paste), `.pdf` (PyMuPDF; if a page has under 50 characters of text, render it and OCR it by vision), `.docx` (python-docx), `.png` / `.jpg` (vision OCR, image downscaled to about 1,600 px on the long side).
2. Strip PII before any model call: emails, phone numbers and URLs other than the company site.
3. Extract a `JDProfile` with the LLM (strict JSON, temperature 0): `title`, `title_canonical`, `job_family`, `seniority`, `must_have_skills`, `nice_to_have_skills`, `years_experience`, `location`, `work_mode`, `employment_type`, `salary`, `summary`.
4. Canonicalise skills through the same dictionary used for postings. **This symmetry matters:** query and posting skills must live in the same vocabulary.
5. **Gate:** if the text is under 150 characters, has no title and fewer than 2 skills, or the LLM says it is not a job description, refuse with the reason.
6. Return the profile to the UI as **editable chips**, so the user can fix the title, add or remove a skill, or change the location before matching.

**Checkpoint.** 5 JDs (paste, PDF, DOCX, screenshot, junk text) → profiles saved; the junk one is refused with a reason.
**Watch out.** Company boilerplate ("we value diversity…") extracted as requirements; "5+ years" lost; location taken from the company HQ line instead of the role.

### Stage 5 · Retrieve, rank and measure (60 min)

**Goal.** A ranked list of open postings, and a recorded Layer A baseline by segment.

1. **Query text** = the same template as the postings' `search_text`, built from the `JDProfile`. This keeps queries and documents symmetric, so embed the profile, not the raw JD.
2. **Dense:** top 100 from Qdrant with the hard filter `status=open AND posted_at >= now - FRESHNESS_DAYS` plus any user filters (country, work mode, seniority band ±1, LinkedIn-only).
3. **Lexical:** BM25 over `title_canonical + skills` for the same filtered candidate pool (or Qdrant sparse vectors).
4. **Fusion:** min-max normalise both and compute `score = α·dense + (1-α)·bm25`, or use Reciprocal Rank Fusion (k = 60). Start with RRF; it needs no tuning.
5. **Feature rerank (deterministic):** `final = 0.6·fused + 0.3·must_have_coverage + 0.1·seniority_match`, where `must_have_coverage = |JD.must_have ∩ posting.skills| / |JD.must_have|`.
6. Build the gold set (section 7.4). Embed gold-JD queries **in batches**, run retrieval with no LLM rerank and no explanation, and compute **recall@5/10/20, MRR and nDCG@10** overall and by segment.
7. **Record the baseline and tag the commit.** Don't look at explanations yet.

**Checkpoint.** Baseline filled in T2; per-JD results saved; `baseline-v1` tag.
**Watch out.** The gold posting filtered out by the freshness filter during evaluation (evaluate against the dataset's snapshot date, not today); the known-item source posting still in the index *and* its rewrite leaking verbatim text; tuning α on the same JDs you report on without saying so.

### Stage 6 · Diagnose and fix two failure modes (60 min, graded heaviest)

**Goal.** Two measured problems, each reproduced from its symptom, fixed and re-measured.

1. List gold JDs where no relevance-2 posting is in the top 10. Group them by segment; the worst segment is the first target.
2. For three failing JDs, put the JD profile, the top 10 hits and the gold postings side by side. Pick the matching failure mode from Appendix A.
3. Write the hypothesis in one line, change **one thing**, rebuild only what changed and re-run Layer A. Record before and after by segment and the JD IDs that moved.
4. Repeat for a second failure mode. If your baseline is already strong, break something on purpose (for example index the raw description instead of `search_text`, or disable skill canonicalisation), measure the damage, then fix it.
5. Add one **cost lever** (dictionary-first skill extraction, larger batches, caching embeddings of unchanged postings) and note the calls saved.

**Checkpoint.** Two entries in T3 with before and after numbers.
**Watch out.** Changing several things at once; a fix that moves no metric (it doesn't count).

### Stage 7 · Build the API and UI (75 min)

**Goal.** A user pastes a JD and gets trustworthy, explained, clickable results.

1. **API** (contract in Appendix C): `POST /jd/parse`, `POST /match`, `GET /jobs/{id}`, `GET /health`, `GET /examples`, `POST /admin/refresh` (protected by a local admin token). Every `/match` response returns the profile used, results, a `linkedin_search_links[]` list, an `abstain` reason if any, and per-stage timings.
2. **Explain** (`explain.py`): matched skills = intersection, missing = JD must-haves not in the posting (both deterministic); evidence span = the sentence in the original description with the most matched skills (deterministic). Optional one-line rationale from the LLM, given **only** the profile and the evidence span, with an instruction to say nothing that isn't in them.
3. **Grounded summary — the "G" in RAG** (`summarise.py`):
   - **Build a facts pack in code**, not in the LLM: the numbered top-k (default 10) with title, company, location, work mode, seniority, posted date, matched skills, missing must-haves and evidence span, plus **aggregates computed in code** (count by work mode, count by country, top 5 required skills with counts, the user's most frequent missing must-haves with counts).
   - **Prompt** (temperature 0, reasoning off or capped, max about 120 words): *"Using ONLY the facts below, write a summary for a job seeker: how many matches and where, common requirements, the skills they most often lack, and the 2–3 strongest fits. Cite result numbers like [1]. Do not mention any company, skill, number or location that is not in the facts. If the results are weak, say so."* Return JSON `{text, citations[], claims[]}`.
   - **Validate before display:** every `[n]` refers to a shown result; every company and skill mentioned appears in the facts pack; every number matches an aggregate. On failure, retry once with the error; if it fails again, show a **deterministic template summary** ("15 matches · 9 hybrid · top skills: Python (14), Spark (11) · most common gap: Databricks (6)") with a small note "AI summary unavailable".
   - **Never summarise when abstaining:** if `/match` abstains, the summary is the abstain reason and the suggestions, not generated text.
   - Clicking `[n]` in the UI scrolls to and highlights card n.
4. **UI layout:**
   - **Summary panel** (above the results): the grounded summary with clickable `[n]` citations, a "Generated from the 10 results below" caption, and a "validated" tick or "template fallback" label.
   - **Left:** JD input (textarea + file drop), 3 example JDs, "Extract profile" button → editable profile chips (title, seniority, skills, location, work mode) → "Find jobs".
   - **Filters:** location, remote / hybrid / on-site, posted within (24 h / 7 d / 30 d), seniority, "LinkedIn only" toggle.
   - **Results:** job cards with title, company, location, work mode, posted N days ago, a "verified N h ago" badge, match score as a bar plus a label (Strong / Good / Weak), matched skills (green), missing must-haves (amber), evidence quote, an **Open on LinkedIn** button (or **Open posting** with the source named), and a "Sources (2)" expander listing every source URL.
   - **Below results:** "Search this on LinkedIn" deep links.
   - **Header:** a status badge (healthy / degraded with reason: missing key, dead model, source quota exhausted, index stale > 24 h). Loading skeletons, readable errors and the latency of the last match.
5. Dataset-snapshot postings must carry a visible "snapshot dd-mmm-yyyy" label.
6. Test 5 JDs per job family by hand. Then run the **trust check**: for 10 results, does the link open the same job, is it still open, and are the matched skills actually in the posting?

**Checkpoint.** Screenshots: a strong-match result list with its grounded summary, an empty or abstain state, a degraded status badge; the 10-result trust check.
**Watch out.** A summary that names a company or skill not in the results (the validator must catch it); a summary generated over an abstain; aggregate counts computed by the LLM instead of in code; a blank screen on an API error; a score of 0.93 shown with no explanation; a dead link presented as open; the LinkedIn button pointing at a non-LinkedIn URL.

### Stage 8 · Evaluate match quality and operations (30 min)

**Goal.** Layers B and C measured.

1. **Explanation faithfulness:** for 20 results, is every matched skill present in the posting text, and does the rationale claim anything not in the evidence? Report the % fully faithful.
2. **Filter accuracy:** % of results that violate a hard filter (should be 0).
3. **Freshness:** % of live results (Tier B) still open when re-verified 24 h later; dead-link rate on a sample of 20.
4. **Grounded summary quality** on 20 gold JDs:
   - **summary faithfulness:** % of claims supported by the facts pack (LLM judge at temperature 0, then hand-check 10);
   - **citation accuracy:** % of `[n]` citations whose result actually supports the sentence;
   - **validator catch rate:** inject 5 summaries with a planted false company, skill or number and confirm the validator rejects all 5;
   - **fallback rate:** % of matches that fell back to the template.
5. **Optional LLM rerank:** re-run Layer A with the LLM rerank on top 30. Report the nDCG gain against the extra latency and calls.
6. **Ops:** p50 / p95 latency split into parse, extract, retrieve, rerank, explain and summarise; calls per match; ingestion time; index size; matches per minute under the 20-a-minute cap; job-API calls per day.

**Checkpoint.** T4 filled in.

### Stage 9 · Wrap and demo (30 min)

1. Rehearse the demo: one strong-match JD, one niche JD, one screenshot JD, one junk input (refusal), and one known weakness shown honestly with its number.
2. Write the **provenance, compliance and data-handling note**: how provenance flows, which sources and terms you relied on, how LinkedIn access stays within the rules, PII handling, retention.
3. Write the **one-page reflection**: the prediction against the result, the change that moved recall most, the cost and latency reality, and one limitation a polished demo would hide (for example "coverage depends entirely on what the job API indexes; we cannot see every LinkedIn posting").
4. Tick the definition of done (section 12).

---

## 9 · Build backlog

Priorities: **Must** = needed for the demo and rubric; **Should** = strengthens the evidence; **Could** = stretch. Reshape stories freely, but respect the acceptance lines.

### E0 · Environment, models and sources (Stage 0)

**E0.1 (Must)**: As an engineer, I want a reproducible setup with every model and job source verified, so a retired slug or exhausted quota doesn't surface mid-build.
- Virtualenv, light dependencies, no GPU or local models.
- Every slug, key, backend and budget in one config source; keys never committed.
- `check_models.py`: one embeddings, chat-JSON and vision call, plus one call per enabled job source. OK or FAIL with the name and reason.

*Acceptance:* a fresh clone plus keys passes the check; a missing key stops with a clear message; swapping a slug or source is a configuration change only.

**E0.2 (Must)**: As an engineer, I want the vector database reachable from the start.
- Qdrant via Docker Compose, or the in-memory fallback chosen by config.

*Acceptance:* the backend is chosen by config; a connection test creates and deletes a collection.

**E0.3 (Must)**: As an engineer, I want an offline dataset and a written prediction before any metric.

*Acceptance:* the Tier A dataset is loaded; the prediction is recorded with a timestamp before the first evaluation run.

**E0.4 (Must, do this first)**: As an engineer, I want the exact folder structure created before any code, so every later story lands in a known place and any reader or agent can navigate the repo.
- Run the scaffold script (section 4.2), generate the Next.js app, and add the starter root files (section 4.3).
- Add `tests/test_structure.py` listing every path in section 4.1.

*Acceptance:* `pytest tests/test_structure.py` passes; `git status` shows no secrets or data files staged; the tree matches section 4.1 exactly.

### E1 · Collect and normalise (Stage 1)

**E1.1 (Must)**: As an engineer, I want job sources behind one interface, so I can add or remove a source without touching downstream code.

*Acceptance:* at least two sources (dataset plus one live, or dataset plus manual) produce `JobPosting`s through the same pipeline.

**E1.2 (Must)**: As an engineer, I want deterministic normalisation of title, seniority, location, work mode, dates and salary.

*Acceptance:* unit tests cover ≥ 15 tricky cases (epoch ms, "3 days ago", "Remote - US", "Sr.", "Staff", missing salary); counts per field value are reported.

**E1.3 (Must)**: As an engineer, I want postings without provenance rejected visibly.

*Acceptance:* rejects are written with reasons; none reach the index.

**E1.4 (Must)**: As a compliance owner, I want proof that no component fetches linkedin.com.

*Acceptance:* a test or grep check in CI fails if any source module calls a `linkedin.com` host; deep links are built only as strings.

**E1.5 (Should)**: As an engineer, I want job-API budgets enforced, so a loop can't drain the monthly quota.

*Acceptance:* a connector refuses once its configured budget is reached and health shows "quota exhausted".

### E2 · Enrich (Stage 2)

**E2.1 (Must)**: As an engineer, I want canonical skills on every posting, so JD skills and posting skills can be compared exactly.

*Acceptance:* ≥ 90% of postings have ≥ 3 canonical skills; the alias table is used for both postings and JDs.

**E2.2 (Must)**: As an engineer, I want LLM extraction to be cheap, cached and grounded.

*Acceptance:* dictionary first, then a batched LLM call; a re-run makes zero LLM calls; skills not supported by the text are dropped (tested on fixtures).

**E2.3 (Must)**: As an engineer, I want a compact `search_text` kept separate from the original description.

*Acceptance:* the original description is byte-identical after enrichment.

### E3 · Dedupe and index (Stage 3)

**E3.1 (Must)**: As an engineer, I want one mixed index with provenance, freshness and filter fields in the payload.

*Acceptance:* points are inspectable in the dashboard; payload indexes exist for every filter field.

**E3.2 (Must)**: As an evaluator, I want provenance enforced at write time and the embedding model recorded.

*Acceptance:* a broken posting is rejected at upsert (test); querying with a different `EMBED_MODEL` gives a clear "rebuild the index" error (test).

**E3.3 (Should)**: As a user, I want the same job from two sources shown once, with both links.

*Acceptance:* a fixture with a duplicate pair yields one point with `sources[]` of length 2; the dedupe count is in the index report.

**E3.4 (Must)**: As a user, I want closed and stale jobs kept out of my results.

*Acceptance:* the freshness job marks or deletes as specified; a closed fixture never appears in `/match` (test).

**E3.5 (Should)**: As an engineer, I want a clean rebuild and an incremental refresh.

*Acceptance:* two rebuilds give the same counts; a refresh re-embeds only new or changed postings (calls logged).

### E4 · JD parsing and profile (Stage 4)

**E4.1 (Must)**: As a user, I want to paste or upload a JD in any common format.

*Acceptance:* text, PDF, DOCX and PNG/JPG all produce text; a scanned PDF falls back to vision OCR.

**E4.2 (Must)**: As a user, I want my JD turned into a structured profile I can edit.

*Acceptance:* the profile validates against the schema; skills are canonicalised; the UI shows editable chips and `/match` uses the edited profile.

**E4.3 (Must)**: As a user, I want junk input refused with a reason.

*Acceptance:* non-JD text, an empty file and unreadable OCR each return a distinct refusal reason.

**E4.4 (Should)**: As a privacy owner, I want PII stripped before any model call.

*Acceptance:* a test shows emails and phone numbers are removed from the outgoing prompt.

### E5 · Retrieve and rank (Stage 5)

**E5.1 (Must)**: As an engineer, I want hybrid retrieval with hard filters.

*Acceptance:* `retrieve(profile, k, filters)` returns postings with provenance and per-component scores; filter violations = 0 on the eval set.

**E5.2 (Must)**: As a user, I want results ranked by skills coverage and seniority fit as well as semantic similarity.

*Acceptance:* the score breakdown (dense, bm25, coverage, seniority) is returned for every result.

**E5.3 (Must)**: As a user, I want the system to say when there are no good matches rather than pad the list.

*Acceptance:* below `MIN_MATCH_SCORE` the results are labelled weak; with zero candidates the response carries `abstain.reason` and filter-relaxation suggestions.

**E5.4 (Could)**: As an engineer, I want an optional LLM rerank of the top 30.

*Acceptance:* a config switch; Layer A is reported with and without it, plus the added latency and calls.

**E5.5 (Could)**: As a user, I want an on-demand live search when the index has nothing fresh for my JD.

*Acceptance:* one budgeted API call, results ingested and re-ranked, marked "fetched just now".

### E6 · Serve and explain (Stages 5 and 7)

**E6.1 (Must)**: As a UI developer and evaluator, I want a small, stable API shared by the UI and the evaluator.

*Acceptance:* the endpoints match Appendix C; distinct error codes for configuration, upstream-model and upstream-source problems; per-stage timings on every match.

**E6.2 (Must)**: As a user, I want to see why each job matched.

*Acceptance:* matched and missing skills and an evidence quote on every result; every matched skill appears in the posting text (test).

**E6.3 (Must)**: As a user, I want LinkedIn search links for my profile.

*Acceptance:* `/match` returns ≥ 1 deep link built from the profile; no server-side fetch of the link.

**E6.4 (Must)**: As a job seeker, I want a short grounded summary of my results, so I can understand the market for this role and my skill gaps at a glance before reading every card.
- Build the facts pack (numbered top-k plus aggregates computed in code) and generate a ≤ 120-word summary that cites results as `[n]`.
- Validate citations, companies, skills and numbers against the facts pack. Retry once, then fall back to a deterministic template.
- Don't generate a summary when the system abstains; cache by profile hash plus result IDs.

*Acceptance:* every displayed summary passes the validator (tests: a planted false company, skill or number is rejected); `[n]` links to the right card; abstain responses carry no generated summary; summary faithfulness and citation accuracy are reported in Layer B.

### E7 · UI (Stage 7)

**E7.1 (Must)**: As a user, I want JD input with examples, editable profile chips and filters.

*Acceptance:* three clickable examples; chip edits change the results.

**E7.2 (Must)**: As a user, I want job cards I can trust and act on.

*Acceptance:* every card shows title, company, location, work mode, posted date, verified time, score label, matched and missing skills, evidence, a working link with the source named and a sources expander; snapshot postings are labelled as such.

**E7.3 (Should)**: As a user, I want clear status, loading, empty and error states.

*Acceptance:* breaking a model slug or exhausting a source quota on purpose shows a readable message and a fix hint; there are no blank screens.

**E7.4 (Could)**: As a user, I want to save or export a shortlist (CSV / Markdown) with links and missing skills.

### E8 · Evaluate and engineer against failures (Stages 5, 6 and 8)

**E8.1 (Must)**, Layer A: As an evaluator, I want retrieval measured by segment with the LLM out of the loop.

*Acceptance:* recall@5/10/20, MRR and nDCG@10 overall and by job family and seniority; baseline saved and tagged.

**E8.2 (Must)**, Layer B: As an evaluator, I want match quality and faithfulness measured.

*Acceptance:* precision@10 (relevance ≥ 1 and = 2), explanation faithfulness, summary faithfulness and citation accuracy, filter-violation rate and freshness / dead-link rate are reported with sample sizes.

**E8.3 (Must)**, Layer C: As an evaluator, I want operational numbers.

*Acceptance:* latency p50/p95 by stage, calls per match, ingestion time, index size, matches per minute under the cap and job-API calls per day.

**E8.4 (Must)**: As an engineer, I want the evaluation to run from one command.

*Acceptance:* `python -m eval.run_eval --layers A,B,C` writes a JSON and Markdown report with per-JD results and a diff against the previous report.

**E8.5 (Must, graded heaviest)**: As an engineer, I want two measured failure modes fixed.

*Acceptance:* two T3 entries, each with root cause, a single change, and before and after numbers by segment; a fix with no measured move doesn't count.

**E8.6 (Must)**: As an evaluator, I want a 10-result trust check through the UI.

*Acceptance:* link opens the same job, the job is open, and the matched skills are real; any failure is flagged and explained.

**E8.7 (Should)**: As an engineer, I want cost and outages handled.

*Acceptance:* caching and batching savings are shown in Layer C; a model or source outage produces a clear, named message.

### E9 · Demo and wrap (Stage 9)

- **E9.1 (Must):** a live demo covering strong match, niche JD, screenshot JD, refusal and one honest weakness.
- **E9.2 (Must):** the provenance, compliance and data-handling note.
- **E9.3 (Must):** the one-page reflection, including the prediction against the result.

---

## 10 · Evaluation framework

Evaluate on three layers, in this order. A system that wins one layer and ignores the others is not shippable.

| Layer | Metric | What it tells you |
|---|---|---|
| **A. Retrieval** (LLM out of the loop, by segment) | **recall@k** (k = 5, 10, 20) | Did a gold posting (known-item) or a relevance-2 posting appear in the top-k? |
| | **MRR** | How high did the first relevant posting rank? |
| | **nDCG@10** | Rank-weighted graded relevance (0/1/2), the primary metric for the graded set. |
| | precision@10 | How much of the first page is actually relevant? |
| **B. Match quality and trust** | Explanation faithfulness | Is every matched skill and every rationale claim supported by the posting text? |
| | Filter-violation rate | % of results breaking a hard filter (location, work mode, seniority, freshness). Target 0. |
| | Freshness / dead-link rate | % of live results still open after 24 h; % of links that fail to open the job. |
| | Wrong-job rate | % of cards whose link opens a different job than the card describes. The dangerous failure. |
| | Abstention quality | On 10 junk or impossible JDs, % correctly refused or marked weak. |
| | Summary faithfulness | % of claims in the grounded summary supported by the facts pack (no invented companies, skills or numbers). |
| | Summary citation accuracy | % of `[n]` citations whose result actually supports the cited sentence. |
| | Validator catch rate / fallback rate | Planted errors caught; % of matches that used the template fallback. |
| **C. Operational** | Latency p50 / p95 | Per stage: parse, extract, retrieve, rerank, explain. |
| | Calls per match | Model calls plus job-API calls (the cost proxy). |
| | Ingestion time, index size, refresh cost | What the corpus costs to prepare, hold and keep fresh. |
| | Throughput | Matches per minute under 20 requests a minute; job-API calls per day against the quota. |

**Why all three.** Layer A proves retrieval is sound, Layer B proves the results can be trusted and acted on, and Layer C proves the system can run on free tiers. Report a per-segment table from the baseline through each fix to the final numbers, with the JD IDs each change affected.

---

## 11 · Evidence templates

Copy these into `REPORT.md` and fill them in as you go.

### T1 · Readiness log (Stage 0)

| Role / source | Slug or endpoint | OK? | Time (ms) | Notes / error |
|---|---|---|---|---|
| Embeddings | | | | |
| Extraction LLM | | | | |
| Vision OCR | | | | |
| Rerank / explain LLM | | | | |
| Job source: dataset | | | | |
| Job source: JSearch | | | | quota left: |
| Job source: SerpApi | | | | quota left: |
| Qdrant | | | | |

### T2 · Layer A by segment (baseline, after each fix, final)

| Segment | n | R@5 | R@10 | R@20 | MRR | nDCG@10 | Stage |
|---|---|---|---|---|---|---|---|
| All | | | | | | | Baseline |
| Software eng. | | | | | | | Baseline |
| Data / ML | | | | | | | Baseline |
| Non-tech (sales, marketing, ops) | | | | | | | Baseline |
| Senior+ | | | | | | | Baseline |
| Unusual titles | | | | | | | Baseline |
| *(repeat rows for After fix 1, After fix 2, Final)* | | | | | | | |

### T3 · Failure-mode log (Stage 6)

| # | Symptom and JD IDs | Root cause | Change made (one) | Before | After |
|---|---|---|---|---|---|
| 1 | | | | | |
| 2 | | | | | |

### T4 · Layers B and C summary

| Layer | Metric | Value | How measured / sample size |
|---|---|---|---|
| B | precision@10 (rel ≥ 1 / rel = 2) | | |
| B | Explanation faithfulness | | |
| B | Filter-violation rate | | |
| B | Freshness after 24 h / dead-link rate | | |
| B | Wrong-job rate | | |
| B | Abstention quality | | |
| B | Summary faithfulness | | |
| B | Summary citation accuracy | | |
| B | Validator catch rate / fallback rate | | |
| C | Latency p50 / p95 by stage | | |
| C | Calls per match (model + job API) | | |
| C | Ingestion time, index size | | |
| C | Matches per minute under the cap | | |

### T5 · Demo checklist

- [ ] Strong-match JD: grounded summary with clickable `[n]` citations, ranked cards, matched and missing skills, evidence, working LinkedIn link.
- [ ] Niche or unusual-title JD: what happens, honestly.
- [ ] Screenshot or PDF JD: OCR → profile → results.
- [ ] Junk input: refused with a reason.
- [ ] Profile chip edit changes the results live.
- [ ] Status badge healthy; one degraded state shown (wrong slug or exhausted quota).
- [ ] One known weakness shown with the number that proves it.

---

## 12 · Definition of done

- [ ] Models and job sources verified live; offline dataset loaded; prediction recorded.
- [ ] Postings collected from ≥ 2 sources through one interface; normalised; unsourced postings rejected visibly.
- [ ] No component fetches or scrapes linkedin.com (checked by a test).
- [ ] Skills extracted and canonicalised (dictionary + cached LLM); search text kept separate from the original.
- [ ] Deduped index in Qdrant with provenance, freshness and filter fields in the payload; embedding model recorded and checked.
- [ ] Closed and stale postings excluded by default.
- [ ] JD input (text, PDF, DOCX, image) → validated, editable profile; junk refused.
- [ ] Hybrid retrieval with hard filters, a score breakdown and an abstain or weak path.
- [ ] Every result shows matched and missing skills, an evidence quote and a working, correctly labelled link.
- [ ] A grounded summary with `[n]` citations sits above the results; it is validated before display, falls back to a template and is never generated on abstain.
- [ ] UI works end to end: input, chips, filters, cards, deep links, status, error states.
- [ ] Layer A by segment with a tagged baseline; two failure modes fixed with before and after numbers.
- [ ] Layers B and C reported; compliance and data-handling note and one-page reflection written.

### Stretch goals

- **CV mode:** upload a CV instead of a JD; extract a candidate profile and match it with the same pipeline (mind the PII rules).
- **Small against large embedder:** a second index with the 8b model; compare nDCG and latency.
- **Learning-to-rank:** fit fusion weights on a dev split with logistic regression; report on a separate test split.
- **Alerts:** save a profile and email or notify a daily digest of new matches (respecting source quotas).
- **Skill-gap view:** aggregate the missing skills across the top 20 into "learn these 3 to qualify for 60% more roles".

---

## Appendix A · Failure modes

Reproduce each from its measured symptom, then fix it. Pick at least two for E8.5.

| Symptom | Likely cause | Fix |
|---|---|---|
| Results dominated by the same company or near-identical postings | No dedupe, or reposts with new IDs | Fingerprint plus fuzzy dedupe; cap results per company (for example 3) |
| Right role, wrong seniority (junior JD returns Staff roles) | Seniority only in the embedding, not a filter or feature | Seniority band filter (±1) plus a seniority-match feature in the rerank |
| Long JDs match on boilerplate (benefits, EEO text) | Raw JD embedded instead of a structured profile | Embed the profile-built query text; strip boilerplate sections |
| Exact skills ignored ("Snowflake" JD returns generic SQL roles) | Dense vectors smear rare terms | BM25 on skills; must-have coverage feature; skill canonicalisation |
| Synonym misses ("k8s" against "Kubernetes", "PM" against "Product Manager") | No canonical vocabulary, or different vocabularies for JD and postings | Shared alias dictionary applied to both sides; a title synonym table |
| Unusual titles retrieve badly ("Data Wizard") | Title-heavy query text | Weight skills and responsibilities over the title; map the title to a job family with the LLM |
| Closed or expired jobs in results | Freshness not enforced at query time | Status and date filters in the payload; scheduled re-verification and expiry |
| Link opens a different job, or a 404 | Dedupe merged two different jobs, or a stale URL | Tighter dedupe (same city, date window); re-verify before display; show "verified N h ago" |
| Location ignored ("London, hybrid" returns US remote roles) | Location not normalised, or not filtered | Normalise to country/city codes; hard filter plus a "relax location" suggestion |
| Explanations claim skills the posting doesn't mention | LLM rationale not grounded | Deterministic matched/missing lists; LLM sees only the evidence span; faithfulness test |
| Summary invents a company, a count ("12 remote roles" when there are 4) or a skill | LLM given raw descriptions and asked to count; no validation | Compute aggregates in code; give the LLM only the facts pack; validate citations, names and numbers; template fallback |
| Summary cites `[7]` for a claim that card 7 doesn't support | Citations not checked against the cited result | Per-claim citation check (the skill or location must be in the cited result's facts); citation-accuracy metric |
| Ingestion slow and burns the daily model cap | LLM called on every posting, unbatched | Dictionary first, batch 10–20 per call, cache by hash, re-enrich only changed postings |
| Job-API quota exhausted mid-build | Manual testing against the live API, no budget enforcement | Save raw responses and develop on them; per-source budget in config; dataset tier for development |

---

## Appendix B · Prompts for your coding agent

| Goal | Prompt |
|---|---|
| **Plan first** | "Read JobMatch-RAG-Build-Brief.md. Propose a plan for epics E0 and E1 only: modules, data shapes and the tests you will write. Do not write code yet. List the four non-negotiables and the compliance fence as acceptance gates and say how each will be checked." |
| **Scaffold** | "Create the exact folder structure in section 4.1 using the scaffold script in section 4.2 for my OS, then run the Next.js generator. Fill the root files with the starter contents in section 4.3. Write `tests/test_structure.py` covering every path in 4.1 and run it. Do not add, rename or merge folders. Show me the resulting tree." |
| **Readiness** | "Create `config.py` and `scripts/check_models.py`. Make one embeddings call, one JSON chat call and one vision call using the slugs in config, plus one search call per enabled job source. Print OK or FAIL with the name, latency and reason. A missing key must stop with a clear message before any call. Never commit keys." |
| **Sources** | "Define a `JobSource` protocol and implement `dataset.py` (Kaggle LinkedIn postings CSV) and `jsearch.py`. Save raw responses to disk before parsing. Enforce a monthly call budget from config. Add a test that fails if any module requests a linkedin.com host." |
| **Provenance fence** | "Define `JobPosting` and `Provenance` per Appendix C. Make the vector-store upsert reject any posting missing source, source_job_id, url, fetched_at or status, and log the rejection. Add tests: a posting with no URL is refused; querying with a different EMBED_MODEL than the index was built with raises a clear rebuild error." |
| **Enrichment with budget** | "Build `skills.py`: an alias dictionary applied to both postings and JDs. Run the dictionary first; call the LLM only for postings with fewer than 3 skills, batching 15 per call with a strict JSON schema, temperature 0, reasoning off, cached by description hash. Drop any skill not supported by the posting text. Report calls made and the cache hit rate." |
| **JD parse** | "Build `jd_parse.py`: text, PDF (PyMuPDF, with vision-OCR fallback for pages under 50 chars), DOCX and image input. Strip emails and phones before any model call. Extract a validated `JDProfile`. Refuse junk with a specific reason." |
| **Evaluation harness** | "Write `eval/build_gold.py` (known-item rewrites plus a pooled graded set) and `eval/run_eval.py`: one command that batches query embeddings and reports recall@5/10/20, MRR and nDCG@10 overall and by segment with no LLM rerank. Save per-JD results and diff against the previous report. Throttle to 20 requests a minute." |
| **Grounded summary** | "Build `summarise.py`. From the top 10 MatchResults, build a facts pack in code: numbered results with title, company, location, work mode, matched and missing skills and evidence span, plus aggregates (counts by work mode and country, top required skills, most common missing must-haves). Call SUMMARY_MODEL at temperature 0 for a ≤ 120-word summary that uses only the facts and cites results as [n], returning JSON {text, citations, claims}. Validate that every [n] exists and every company, skill and number appears in the facts pack; retry once, then fall back to a deterministic template. Never summarise on abstain. Add tests with planted false facts." |
| **UI** | "Build the Next.js UI: a summary panel with clickable [n] citations above the results, JD textarea plus file drop, three examples, editable profile chips, a filter bar, job cards (title, company, location, work mode, posted/verified time, score label, matched/missing skills, evidence quote, Open on LinkedIn or Open posting with the source named, sources expander), LinkedIn deep links, a status badge with reason and fix, loading, empty and error states. No business logic in the UI." |

---

## Appendix C · Reference schemas and API contract

### C.1 Core types (Pydantic-style)

```python
class Provenance(BaseModel):
    source: Literal["linkedin_dataset", "jsearch", "serpapi", "manual", "adzuna", "other"]
    source_job_id: str                 # required, non-empty
    url: HttpUrl                       # required: where the user can see/apply
    is_linkedin: bool                  # url host is linkedin.com, or publisher == LinkedIn
    fetched_at: datetime               # when WE got it (dataset: snapshot date)
    raw_ref: str                       # path to the raw response file on disk

class JobPosting(BaseModel):
    job_uid: str                       # sha1(primary source + source_job_id)
    title_original: str
    title_canonical: str
    company: str
    location: Location                 # {city, region, country_code, raw}
    work_mode: Literal["remote", "hybrid", "onsite", "unknown"]
    employment_type: str | None
    seniority: Literal["intern","junior","mid","senior","lead","principal","manager","director","unknown"]
    job_family: str | None
    salary: Salary | None              # {min, max, currency, period}
    description_original: str          # NEVER modified
    skills: list[str]                  # canonical
    skills_nice: list[str]
    years_experience: int | None
    search_text: str                   # what we embed
    posted_at: datetime | None
    expires_at: datetime | None
    last_verified_at: datetime
    status: Literal["open", "closed", "stale", "unknown"]
    sources: list[Provenance]          # >= 1; LinkedIn first if present

class JDProfile(BaseModel):
    title: str
    title_canonical: str
    job_family: str | None
    seniority: str
    must_have_skills: list[str]
    nice_to_have_skills: list[str]
    years_experience: int | None
    location: Location | None
    work_mode: str
    employment_type: str | None
    salary: Salary | None
    summary: str

class MatchResult(BaseModel):
    job: JobPosting
    rank: int
    score: float                       # 0..1 final
    score_breakdown: dict[str, float]  # dense, bm25, fused, coverage, seniority, llm_rerank?
    label: Literal["strong", "good", "weak"]
    matched_skills: list[str]
    missing_must_haves: list[str]
    evidence_span: str                 # verbatim from description_original
    rationale: str | None              # optional, grounded LLM line

class GroundedSummary(BaseModel):
    text: str                          # <= 120 words, citations as [n]
    citations: list[int]               # result ranks referenced; each must exist
    claims: list[dict]                 # [{sentence, cited: [n], facts_used: [...]}]
    mode: Literal["generated", "template"]   # template = validator fallback
    validated: bool
    model: str | None                  # which model actually answered
    facts_pack_hash: str               # for caching and audit
```

### C.2 Qdrant payload (per point)

```json
{
  "job_uid": "…", "title_canonical": "data engineer", "company": "Acme",
  "country_code": "GB", "city": "London", "work_mode": "hybrid",
  "seniority": "senior", "job_family": "data",
  "skills": ["Python", "Apache Spark", "AWS", "Airflow"],
  "posted_at": 1763942400, "last_verified_at": 1763990000, "status": "open",
  "is_linkedin": true,
  "primary_source": "jsearch", "primary_source_job_id": "…", "primary_url": "https://www.linkedin.com/jobs/view/…",
  "fetched_at": 1763990000, "artefact_path": "data/postings/<job_uid>.json",
  "embed_model": "nvidia/nemotron-3.5-embed-1b:free", "embed_dims": 1024
}
```

### C.3 API

| Method & path | Request | Response |
|---|---|---|
| `POST /jd/parse` | multipart `file` **or** JSON `{text}` | `{profile: JDProfile, source_text_chars, ocr_used, warnings[]}` or `422 {error:"not_a_jd", reason}` |
| `POST /match` | `{profile: JDProfile, filters: {countries?, work_modes?, seniority_band?, posted_within_days?, linkedin_only?}, k?: 20, use_llm_rerank?: false}` | `{results: MatchResult[], summary: GroundedSummary \| null, linkedin_search_links: string[], abstain: {reason, suggestions[]} \| null, timings_ms: {parse, extract, retrieve, rerank, explain, summarise}, index: {embed_model, last_refresh}}` (`summary` is null when abstaining or disabled) |
| `GET /jobs/{job_uid}` | — | full `JobPosting` |
| `GET /health` | — | `{status: "healthy" \| "degraded", checks: {openrouter, embed_model, qdrant, sources: {...}, index_age_hours}, problems: [{code, message, fix}]}` |
| `GET /examples` | — | three example JDs (text) |
| `POST /admin/refresh` | header `X-Admin-Token` | `{started: true}`; progress in the index report |

**Error codes.** `config_error` (missing key or bad slug, HTTP 500 with a fix hint), `upstream_model_error` (model 404/429/5xx; names the model), `upstream_source_error` (job API down or quota exhausted; names the source), `index_mismatch` (embedding model differs; says to rebuild), `not_a_jd` (input refused).

### C.4 Gold files

```json
// data/gold/gold_jds.json
[{"jd_id": "KI-0042", "kind": "known_item", "text": "…", "segment": {"family": "data", "seniority": "senior", "work_mode": "hybrid", "unusual_title": false}, "as_of": "2024-04-20"}]
// data/gold/qrels.json
{"KI-0042": {"job_uid_abc": 2}, "GR-0007": {"job_uid_x": 2, "job_uid_y": 1, "job_uid_z": 0}}
```

`as_of` is the reference "now" used by the freshness filter during evaluation, so snapshot data isn't filtered out.

### C.5 README run blocks (one per terminal)

```bash
# Terminal 1: vector DB
docker compose up -d qdrant            # dashboard: http://localhost:6333/dashboard

# Terminal 2: service
cd rag && python -m venv .venv && . .venv/Scripts/activate   # macOS/Linux: . .venv/bin/activate
pip install -r requirements.txt && cp .env.example .env      # then fill in keys
python scripts/check_models.py
python scripts/build_index.py --sources dataset --limit 5000
uvicorn app.server:app --reload --port 8000

# Terminal 3: UI
cd web && npm install && cp .env.example .env.local && npm run dev   # http://localhost:3000

# Evaluation
cd rag && python -m eval.build_gold && python -m eval.run_eval --layers A,B,C
```

---

## Appendix D · Assessment rubric (100 points, pass at 70)

| Dimension | Pts | Where it is earned |
|---|---|---|
| Collection, normalisation and compliance (≥ 2 sources, no scraping, budgets) | 10 | E1 |
| Enrichment: canonical skills, grounded and cached extraction | 10 | E2 |
| Provenance and freshness integrity (through the index, shown in the UI) | 10 | E3, E6.2, E7.2 |
| Retrieval evaluation, Layer A (by segment, baseline before tuning) | 20 | E5, E8.1, E8.4 |
| **Failure-mode diagnosis and fix** | **20** | E8.5 |
| **Working system and UI** (usable, explained, grounded summary, working links, demoable) | **15** | E4, E6 (incl. E6.4), E7, E9.1 |
| Match quality and operational evaluation, Layers B and C | 10 | E8.2, E8.3, E8.6 |
| Reflection and judgment (prediction, compliance note, honest limits) | 5 | E0.3, E9.2, E9.3 |

---

*End of brief. Version 1.0. Re-verify model slugs, job-API quotas and terms, and dataset column names at the start of every build session; they change.*
