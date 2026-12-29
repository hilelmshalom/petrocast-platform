# PetroCast data roadmap

Each phase ships via reviewed Platform PRs. Preserve [academic credits](../ACKNOWLEDGEMENTS.md) and the v1 research contract.

1. **Source history** (in review). Run a [supervised lab capture](../README.md#weekly-lab-ingestion) every Saturday at 10:00 Argentina time. Record each complete pair, deduplicate exact bytes, isolate Raw builds and pin validated exports. See [ADR 001](decisions/001-history.md).
2. **Profiling and change detection**. Compare complete observations by well and month, including late arrivals, revisions and absences. Publish a dictionary, quality flags and coverage by operator, formation and basin. Keep November 2026 provisional pending the PGR coverage investigation.
3. **Gold star schema**. Implement [ADR 002](decisions/002-star.md), test dimension keys and joins, reconcile measures and document lineage.
4. **Feature Mart v2**. Separate normalized rows, quality and versioned training/evaluation eligibility. Build as-of features with independent temporal, well and geographic splits. Start nationwide with positive oil history known at the origin. Keep v1 readable.
5. **Prospective evaluation**. Freeze predictions at issuance. Score first observations and the latest values observed by day 90 after month end (primary). Preserve later revisions as separate evaluations. Report coverage and distinguish current-month estimates from full future months.
6. **Operations**. Track missed weeks, drift, failures, freshness and cost. Keep the weekly capture manual. Reassess automation only with an authorized execution environment and verified access to both official files.
7. **Enrichment**. Profile first production, fracture events and trajectories before temporal or spatial joins. Test cardinality and availability.

Keep dbt Core, DuckDB, BigQuery, Cloud Run Jobs and Workflows. Defer Dataform and Dataflow benchmarks until after these foundations. Model training and frontend development remain separate milestones.
