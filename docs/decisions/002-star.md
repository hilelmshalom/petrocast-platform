# ADR 002 — Retain the Gold star schema in BigQuery

Accepted design · 2026-12-25 · Implementation scheduled for phase 3

## Context

The [academic software engineering project](../../ACKNOWLEDGEMENTS.md) chose a monthly star in ADR 0014 and overwrote current dimension attributes. Retrospective formation changes make that approach unsafe for historical forecasts.

## Decision

Keep one production fact per idpozo and calendar month within each published version. Keep operating state, extraction type and the operator relationship on that fact. Retain natural identifiers alongside deterministic dimension keys. Resolve well, operator and area attributes as observed at the forecast cutoff. Derive type 2 intervals from immutable observations only for changing attributes. Use a monthly calendar dimension.

Validate area grain across provinces before assigning keys. Preserve unmatched wells with explicit quality flags. Require dimension uniqueness and unchanged row counts and measure totals after joins. Model fracture events as a separate fact sharing dimensions. Aggregate eligible events before joining monthly production.

## Consequences

Gold supports business analytics. Research receives a denormalized, versioned Parquet mart. Continue building both with dbt Core on Cloud Run Jobs and testing locally with DuckDB. Revisit Dataform for managed SQL workflows and Dataflow for distributed processing only through later benchmarks.
