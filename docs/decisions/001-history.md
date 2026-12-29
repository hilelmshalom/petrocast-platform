# ADR 001 — Preserve source observations independently of builds

Accepted · 2026-12-25

## Context

The official files can change within a UTC day. Comparing the academic May extract with November revealed 61 late rows and 49 formation changes with unchanged entry timestamps. The academic copy lacks a verified observation time. Use it for regression tests only.

## Decision

Store full original bytes once per source and SHA-256 in private Bronze. Write individual receipts before parsing. Only a complete validated pair gets an observation ID that can be passed to a build. Preserve failed attempts. One observation can feed multiple runs.

Keep phenomenon time (month end), capture time per source, completion of the pair, processing and publication in distinct fields. HTTP Last-Modified is provider metadata. For prospective use require publication by the forecast issue time. A local import records the import time. Neither establishes when the agency first released a row.

Source version hashes both file digests. Dataset version also fingerprints transformation and test code, contract, Python and installed package versions. Identical consecutive inputs skip dbt. An A→B→A reversal creates another publication of A. Pin the run manifest and object generations for exact artifacts, including the v1 extraction date. Store Git and image references separately. Use an image digest for deployment.

Each cloud run loads independent Raw tables with a 30-day expiry. Keep previous daily partitions intact. Export to scratch, verify copied checksums, create the manifest and conditionally update latest.json last. Only the winning pointer commits a publication. The run result records the completion time. An interrupted run can leave a started receipt, scratch objects or an unreferenced manifest. Check pointer history via previous_run before retrying.

## Consequences

Storage grows with distinct files. Row-level changes belong to phase 2. Reconstruct from archived bytes and pinned artifacts after warehouse expiry. IAM limits runtime mutations to scratch and the pointer. Administrators retain recovery responsibilities.

## Weekly capture · 2026-12-26

The [Energy Secretariat](https://datos.energia.gob.ar/dataset/produccion-de-petroleo-y-gas-por-pozo) and [national catalog](https://datos.gob.ar/dataset/produccion-de-petroleo-y-gas-por-pozo) declare monthly updates (`R/P1M`). Both catalogs link to the same CSVs. Check both files in full every Saturday at 10:00 in `America/Argentina/Buenos_Aires` under operator supervision. This catches revisions that persist until the next capture. Changes between successful checks can go unseen.

For lab transfers the workstation records each observation time after receiving and verifying the bytes. A missed week extends the observation gap. Record the actual recovery time and keep the publication cutoff for forecasts.

## First verified release

Use run `20261225_68845141dceb` as the legacy baseline, revision `c499811100bc0245759a65d894979e3088414265`. The original v1 manifest records source digests and generations. Resolve each legacy source as `{source}/fecha_extraccion=2026-12-25/source.csv`. Manifest creation was observed at 2026-12-25T21:47:49Z. Do not infer historical publication times from production dates.

The single shard contains 441,625 rows. Its SHA-256 is `8f4c4dcdaae1d33e52e5ab34b966f9c70b9629247529be9a750be068bed44b55`. Leave the original objects and manifest untouched.
