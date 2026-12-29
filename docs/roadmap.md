# PetroCast upstream data roadmap

Build a versioned record of Argentina's upstream oil and gas activity. Production forecasting
is the first use case. The same data should support comparisons across wells, operators,
fields and basins, with enough history to reconstruct what was known on a given date.

The [public data ingestion plan](ingestion.md) defines the sources, proposed refresh intervals,
dependencies and acceptance tests. Each increment ships via reviewed Platform PRs.
Preserve [academic credits](../ACKNOWLEDGEMENTS.md) and the [v1 research contract](../contracts/README.md).

## Platform and research milestones

1. **Source history**. Run a [supervised lab capture](../README.md#weekly-lab-ingestion) every Saturday at 10:00 Argentina time. Record each complete pair, deduplicate exact bytes, isolate Raw builds and pin validated exports. Verify replay through the deployed Workflow. See [ADR 001](decisions/001-history.md).
2. **Profiling and change detection**. Compare complete observations by well and month, including late arrivals, revisions and absences. Publish a dictionary, quality flags and coverage by operator, formation and basin. Start the [annual production pilot](ingestion.md#1-annual-production-pilot). Investigate CHE in August 2026 and keep November 2026 provisional pending the PGR coverage investigation.
3. **Gold star schema**. Implement [ADR 002](decisions/002-star.md), test dimension keys and joins, reconcile measures and document lineage. Agree on production source precedence before publishing combined coverage.
4. **Feature Mart v2**. Separate normalized rows, quality and versioned training/evaluation eligibility. Build as-of features with independent temporal, well and geographic splits. Start nationwide with positive oil history known at the origin. Keep v1 readable.
5. **Prospective evaluation**. Freeze predictions at issuance. Score first observations and the latest values observed by day 90 after month end (primary). Preserve later revisions as separate evaluations. Report coverage and distinguish current-month estimates from full future months.
6. **Operations**. Track missed weeks, drift, failures, freshness and cost. Keep the weekly capture manual. Reassess automation only with an authorized execution environment and verified access to both official files.
7. **Upstream expansion**. Deliver the products below incrementally. Evaluate each enrichment against the production-only forecast before adopting it in a versioned feature contract.

## Public data releases

Start source profiling alongside phase 2. Each release can proceed once its own dependencies
are met. Research phases 4–5 can continue on a pinned production cohort while ingestion expands.
Apply phase 6 monitoring as each source enters service.

| Order | Release | What it enables |
| --- | --- | --- |
| 1 | [Annual production pilot](ingestion.md#1-annual-production-pilot) | Detect missing or conflicting well-months across official publications. |
| 2 | [National production history](ingestion.md#2-national-production-history) | Compare conventional, shale and tight production by well, field and basin from 2006 where available. |
| 3 | [Well history and fractures](ingestion.md#3-well-history-and-fractures) | Compare early production by completion date, fracture stages and lateral length. |
| 4 | [Well trajectories](ingestion.md#4-well-trajectories) | Study nearby wells and completion geometry in Vaca Muerta. |
| 5 | [Prices and royalties](ingestion.md#5-prices-and-royalties) | Compare regional gas prices, crude references and provincial series over time. |
| 6 | [Regional reserves](ingestion.md#6-regional-reserves) | Compare annual reserves and production at compatible geographic levels. |
| 7 | [Regional activity and forecasts](ingestion.md#7-regional-activity-and-forecasts) | Check regional totals, monitor drilling and benchmark forecasts available at issue time. |

Keep dbt Core, DuckDB, BigQuery, Cloud Run Jobs and Workflows. Defer Dataform and Dataflow benchmarks until after these foundations. Model training and frontend development remain separate milestones.
