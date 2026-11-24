# JobMatch RAG: evidence report

Fill this in as you go (brief section 11). Numbers come from `rag/data/reports/eval_*.md` and
`rag/data/index_report.json`. **Status: the code and the offline test suite are done. Live runs need an OpenRouter
key and the Kaggle dataset, so every table below is still empty.**

## Stage 0 prediction (record BEFORE the first evaluation run)

> Which segment will retrieve worst, and why? *(write here, with date)*

## T1 · Readiness log

Paste the output of `python scripts/check_models.py`.

| Role / source | Slug or endpoint | OK? | Time (ms) | Notes / error |
|---|---|---|---|---|
| Embeddings | nvidia/nemotron-3.5-embed-1b:free | | | |
| Extraction LLM | nvidia/nemotron-3-ultra-550b-a55b:free | | | |
| Vision OCR | nvidia/nemotron-3.5-super-vl:free | | | |
| Rerank / explain LLM | | | | |
| Job source: dataset | | | | |
| Job source: JSearch | | | | quota left: |
| Job source: SerpApi | | | | quota left: |
| Vector store | memory / qdrant | | | |

## T2 · Layer A by segment (baseline, after each fix, final)

Run `python -m eval.run_eval --layers A --label baseline` and tag the commit `baseline-v1`.

| Segment | n | R@5 | R@10 | R@20 | MRR | nDCG@10 | Stage |
|---|---|---|---|---|---|---|---|
| All | | | | | | | Baseline |
| family=software | | | | | | | Baseline |
| family=data | | | | | | | Baseline |
| non-tech families | | | | | | | Baseline |
| seniority=senior+ | | | | | | | Baseline |
| unusual_title=True | | | | | | | Baseline |

Useful comparisons: `--mode bm25` and `--mode dense` (component ablations).

## T3 · Failure-mode log (Stage 6)

| # | Symptom and JD IDs | Root cause | Change made (one) | Before | After |
|---|---|---|---|---|---|
| 1 | | | | | |
| 2 | | | | | |

The report's "Changes vs previous report" section lists the JD IDs that moved.

## T4 · Layers B and C

Run `python -m eval.run_eval --layers A,B,C --sample 20`.

| Layer | Metric | Value | How measured / sample size |
|---|---|---|---|
| B | precision@10 (rel ≥ 1 / rel = 2) | | |
| B | Explanation faithfulness | | matched skills grounded in posting text |
| B | Summary faithfulness | | LLM judge + 10 hand-checked (manual) |
| B | Summary citation validity | | |
| B | Validator catch rate / fallback rate | | 5 planted errors per run |
| B | Filter-violation rate | | |
| B | Freshness after 24 h / dead-link rate | | manual sample of 20 live results |
| B | Wrong-job rate | | 10-result trust check in UI |
| B | Abstention quality | | 10 junk/impossible JDs |
| C | Latency p50 / p95 by stage | | |
| C | Calls per match (model + job API) | | |
| C | Ingestion time, index size | | index_report.json |
| C | Matches per minute under the cap | | |

## T5 · Demo checklist

- [ ] Strong-match JD: grounded summary with clickable `[n]`, ranked cards, matched/missing skills, evidence, working LinkedIn link.
- [ ] Niche or unusual-title JD: what happens, honestly.
- [ ] Screenshot or PDF JD: OCR → profile → results.
- [ ] Junk input: refused with a reason.
- [ ] Profile chip edit changes the results live.
- [ ] Status badge healthy; one degraded state shown (wrong slug or exhausted quota).
- [ ] One known weakness shown with the number that proves it.
