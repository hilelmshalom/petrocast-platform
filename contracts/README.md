# Well-month v1

One row per numeric well ID and calendar month end, in Parquet. Well labels can be ambiguous.
Volumes are cubic metres. Source gas values are multiplied by 1,000 once.
TEF is operating days. Oil rate is cubic metres per operating day and is null when TEF is nonpositive.
Missing months are absent. Preserve gaps when reindexing. Coordinates are decimal degrees.
Inventory attributes may reflect the extraction date. Do not treat them as point-in-time features
without checking availability at the forecast origin.

Read the published latest.json once and pin the manifest and its file list for a run.
Each manifest records extraction date, maximum observation date, source hashes,
schema version and row count. Choose training cohorts in research. The export includes
short and inactive histories. Evaluate with temporal cutoffs and a separate held-out well set.
The platform owns this schema. Update the research copy when adopting a new version.
