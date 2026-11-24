# One-page reflection (E9.3)

*Write this after the evaluation runs. Every claim should point to a number in REPORT.md.*

1. **Prediction against the result.** What we predicted in Stage 0, and what the Layer A table actually shows.
2. **Enrichment and UI choices.** Dictionary-first skills with grounded LLM fallback; one shared vocabulary for
   JDs and postings; editable profile chips; coverage-gated labels. What worked, what didn't.
3. **The change that moved recall most.** From the T3 log, with before and after numbers and the JD IDs that
   moved.
4. **Latency and cost reality.** p50/p95 per stage, calls per match, matches per minute under the free cap, and
   ingestion calls and time.
5. **Grounding-ladder position.** Prompt → retrieve → fine-tune → distil: where this system sits and what would
   justify moving up.
6. **One limitation a polished demo would hide.** For example: coverage depends entirely on what the job APIs
   index; dataset postings are historical; seniority is "unknown" for many postings; match labels depend on a
   threshold tuned on a small dev set.
