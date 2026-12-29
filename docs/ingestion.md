# Public data ingestion plan

[Roadmap](roadmap.md) · [Energy Secretariat catalog](https://datos.energia.gob.ar/dataset/) · [CKAN API](https://datos.energia.gob.ar/api/3/action/package_search?rows=200)

Only the [two v1 sources](../data/source.py) currently feed the pipeline. Releases 1–7 are proposals.
Refresh intervals below are suggested operator checks in Argentina time. They do not imply
a provider delivery schedule or enable automated jobs. Counts describe the 2026-12-29
exploration against [v1 run 20261225_68845141dceb](decisions/001-history.md#first-verified-release).
Use them to investigate changes, never as permanent row-count requirements.

## How a source enters service

1. **Identify the resource.** Record CKAN package and resource IDs, expected title, year,
   variant, format, approved HTTPS host and required fields. Resolve the current URL at capture.
   Stop on ambiguity or unexpected changes. Several spreadsheets live on `www.energia.gob.ar`.
   Validate those resources separately and preserve the existing v1 host restriction.
2. **Capture and replay.** Follow [ADR 001](decisions/001-history.md) for immutable Bronze
   bytes, receipts, hashes and generations. Keep the weekly pair intact. Give additional
   sources independent observations and pin the required observation IDs in each product
   manifest. A failed optional download must leave v1 and the prior product available.
3. **Parse and profile.** Preserve file, sheet and row provenance in Raw. Check CSV headers,
   ZIP members and workbook layouts before parsing. Normalize dates, codes and units in Silver.
   Keep missing values, explicit zeros, provisional periods and revisions distinguishable.
4. **Validate and publish.** Test keys, units, coverage, totals and join cardinality in DuckDB
   with synthetic fixtures, then reconcile a pinned BigQuery build before publishing Gold.
   Block the affected product on schema drift, duplicate fact keys or unexplained multiplication
   of measures. Report unmatched records and provisional coverage. Track freshness, failures,
   changed periods, bytes and cost per source. Verify replay and rollback to a prior manifest.
5. **Control forecast eligibility.** Store the event or effective date, provider publication
   date when known, observation time and platform publication time separately. Only use
   versions available by issuance. A historical backfill cannot establish past availability.

## 1. Annual production pilot

**Dependency:** replayable v1 observations. Start with a comparison report during roadmap
phase 2. Keep the three [Capítulo IV](https://datos.energia.gob.ar/dataset/produccion-de-petroleo-y-gas-por-pozo)
resources independently identifiable.

| Resource | Capture | First implementation |
| --- | --- | --- |
| Listado de pozos cargados por empresas operadoras | Existing Saturday 10:00 capture | Check one row per `idpozo`. Profile drilling, completion and abandonment dates, field codes and reservoir type already in Bronze. |
| Producción de Pozos de Gas y Petróleo No Convencional | Same complete Saturday pair | Keep v1 as published. Profile `tipo_de_recurso`, `sub_tipo_recurso` and `idareayacimiento` from the original CSV alongside monthly measures. |
| Annual well production CSV | Separate weekly capture of the active year | Pilot 2026 resource `15d02fdf-4399-4409-9b77-b9cc3a02bce2`. Record the filing variant explicitly. The annual file lacks well coordinates. |

### First three pull requests

1. **Independent annual capture.** Add a resource specification and a separate capture path.
   [Capture and restore](../data/history.py) currently derive the complete pair from
   `COLUMNS`. Adding a third required entry there would invalidate previous observations.
   Test ambiguous titles, a changed URL, missing files, identical downloads and legacy replay.
2. **Annual Silver model.** Validate year and month, one row per `idpozo` and month end,
   operator, area, field and resource classification. Retain original measures. Convert gas
   from thousands of m³ to m³ once. Keep oil and water in m³ and TEF in days. Test zero
   activity, missing coordinates, unknown subtypes and duplicate keys.
3. **Reconciliation report.** Full outer join the annual nonconventional subset and the
   dedicated series by well and month. Classify matches, rows unique to either side and
   conflicting oil, gas, water or TEF. Group counts and volume differences by operator and
   month. Compare successive captures separately to identify corrections and late filings.

**Exit check.** Every input key is accounted for and both source totals can be reconstructed.
For January–November 2026, the pilot found 914,413 unique well-months. All 54,933 v1 rows
matched on all four measures. The annual file contained another 53 CHE rows in August
(119,468.57 m³ of oil and 55,352,697 m³ of gas). These were also absent from the dedicated
CSV. PGR fell from 73 nonconventional rows in October to none in November in the annual file.
Track both cases across captures. Do not fill gaps with zeros or silently amend v1.

## 2. National production history

**Dependencies:** release 1 reconciliation and phase 3 dimension tests for Gold.

- Compare 2025 and 2024 variants first, including the files marked *DDJJ abiertas y cerradas*.
  Two 2025 resources shared a title but differed in size. Document the selected resource,
  filing status, schema, coverage and precedence per year. Backfill in descending annual
  batches through 2006. Record skipped or incompatible years and resume from the last verified
  partition. Recheck the previous year monthly and older partitions quarterly for revisions.
- Publish a separately versioned `fct_produccion_pozo_mes` using one reviewed source per
  well-month. Start by evaluating the annual series as the national reference and the
  dedicated series as a control. Resolve conflicts explicitly before promotion. Never append
  overlapping annual and dedicated extracts. Keep conventional, nonconventional, unknown
  and no-reservoir classifications distinct. A missing subtype does not imply conventional.
- Extend `dim_pozo`, `dim_empresa`, `dim_area` and `dim_tiempo` with shared `dim_yacimiento`
  and `dim_cuenca`. Test field and concession codes across provinces and operators.
  Keep unmatched wells with flags and resolve changing attributes at the relevant cutoff.

**Exit check.** A year-by-year coverage report accounts for each variant and exception.
Verify unique keys, unchanged monthly totals across joins, reproducible reruns and unchanged
v1 reads. Include inactive wells in the production fact.

## 3. Well history and fractures

**Dependency:** validated well keys from release 2. Profiling can start on the v1 cohort.

| Resource | Proposed check | Model and acceptance test |
| --- | --- | --- |
| [Capítulo IV – Pozos](https://datos.energia.gob.ar/dataset/produccion-de-petroleo-y-gas-por-pozo) | Monthly, full CSV | Compare dates, coordinates and classification by `idpozo` against the operator inventory. Document attribute precedence before filling gaps. It matched 28 of the 83 v1 wells missing from inventory. |
| Padrón de primera producción, same package | Monthly, full CSV | Keep reported first month alongside first observed positive production. Flag truncated histories and impossible dates. In the pilot, 2,165 reported months preceded drilling. |
| [Fracturas, Adjunto IV](https://datos.energia.gob.ar/dataset/datos-de-fractura-de-pozos-adjunto-iv) | Weekly, full CSV | Key `fct_fractura` by `id_base_fractura_adjiv`. Validate start and end, stages, lateral length, sand, water and pressure. Flag inverted or future dates and exclude invalid events from features. |

**Exit check.** Reconcile event counts and unmatched IDs. Aggregate eligible events per well
at each cutoff before joining. The pilot had 5,109 events for 4,865 wells. Joining raw events
directly increased v1 from 441,625 to 449,793 rows. Require unchanged production rows and volumes.

## 4. Well trajectories

**Dependency:** release 3 well identity checks. Check the [Vaca Muerta CSV](https://datos.energia.gob.ar/dataset/trayectoria-de-pozos)
monthly. Preserve geometry and navigation intervals in `fct_trayectoria`. Validate `idpo`
against `idpozo`, well labels and locations. Establish a stable trace or segment key before
publishing. The pilot saw 2,363 rows for 1,903 IDs. Keep ambiguous mappings for review.

**Exit check.** Validate coordinate reference system, geometry, measured and vertical depths
and units. Report coverage within Vaca Muerta. Test spatial joins and distance calculations
on known examples. Reduce eligible traces to well-level features before joining to production.

## 5. Prices and royalties

**Dependency:** shared calendar and regional mappings from release 2. This work can proceed
independently of trajectories. Start with CSV, then XLSX, then zipped workbooks.

| Resource | Proposed check | Model and acceptance test |
| --- | --- | --- |
| [Natural gas prices](https://datos.energia.gob.ar/dataset/precios-de-gas-natural) | Monthly | `fct_precio_gas` by month, zone, contract and indicator. Map Austral by province and normalize Golfo San Jorge. Keep totals separate from detail. Confirm the unit and definition of `precio_ppp` before calculating revenue. |
| [International crude reference](https://datos.energia.gob.ar/dataset/precio-internacional-pi-del-petroleo-crudo) | Monthly | Load the Decree 488/2020 XLSX into `fct_precio_petroleo` by reference, publication and effective date. Validate USD/barrel and overlapping validity periods. |
| [Crude export prices](https://datos.energia.gob.ar/dataset/precio-de-exportacion-de-petroleo-crudo) | Historical import, quarterly recheck | Reshape Brent, FOB and domestic series by month, reference and crude type. The inspected workbook spans January 2019–June 2021. Preserve gaps after its last observation. |
| [Crude and gas royalty reports](https://datos.energia.gob.ar/dataset/regalias-de-petroleo-crudo-gas-natural-glp-gasolina-y-de-condensado) | Monthly, one ZIP per product | Start with the provincial price sheets. Separate product, month, province and measure. Keep crude USD/m³ and gas ARS/Mm³ as labeled. Validate production sheets independently before adding volumes. Flag provisional periods and investigate trailing zeros. |

**Exit check.** Select one comparable series per join key and reconcile provincial totals
separately. The gas pilot matched all 319,411 nonconventional rows in January 2019–August
2026 using contract `TOTAL` and excluding the all-basin total. Test out-of-range months,
missing regions and multiple contracts. Preserve production without a matching price.

## 6. Regional reserves

**Dependency:** shared basin and province mappings from release 2. Check the
[annual reserves catalog](https://datos.energia.gob.ar/dataset/reservas-de-petroleo-y-gas)
monthly for a new or revised edition. Start with the 2025 ZIP, compare 2024, then backfill
compatible editions. Older years may split the two horizons across files.

1. Parse both sheets separately. Preserve concession end and field lifetime as alternative
   horizons. Keep the year-end date distinct from publication.
2. Build `fct_reservas` by year-end, horizon, operator, basin, province, concession, field,
   resource type, hydrocarbon and category. Separate proved, probable and possible reserves
   from contingent resources. Keep oil in thousands of m³ and gas in millions of m³ with
   explicit units. Exclude total rows and combined columns from additive detail.
3. Start comparisons at basin and province level. Aggregate production and reserves separately.
   Review a versioned name-to-code mapping before comparing fields. Never allocate the same
   regional stock to every well or sum reserve snapshots over time.

**Exit check.** Reconcile each horizon against its own published totals within documented
rounding precision. Each 2025 sheet contained 1,170 detail rows. All six basin–province
pairs in 2026 nonconventional production matched the regional pilot.

## 7. Regional activity and forecasts

**Dependency:** national production and validated regional dimensions. These sources still
need full profiling. Start with a monthly catalog check, then verify actual update intervals,
units, revisions and coverage before committing to recurring ingestion.

| Source | First extract | Acceptance test |
| --- | --- | --- |
| [SESCO production](https://datos.energia.gob.ar/dataset/produccion-de-petroleo-y-gas-tablas-dinamicas) | Monthly oil and gas by field | Align definitions and reporting populations with Capítulo IV. Publish differences by period and region without adding the same production twice. |
| [Drilling](https://datos.energia.gob.ar/dataset/perforacion-de-pozos-de-petroleo-y-gas) | Metres drilled, wells in progress and completions by basin | Separate counts, metres and reporting levels. Compare province and basin totals only where populations align. |
| [Declared forecasts](https://datos.energia.gob.ar/dataset/pronosticos-de-produccion-de-petroleo-y-gas-tablas-dinamicas) | Oil and gas by operator and concession | Verify issue date, target period, concept and revision. Freeze each available forecast before comparing it with realized volumes at the same grain. |

**Exit check.** Publish the regional reconciliation and a coverage report. Restrict forecast
comparisons to retrospective analysis wherever original availability cannot be established.
