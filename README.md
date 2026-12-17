# Replication files: When Patent Eligibility Changes

Michael O'Brien. Code and output files for the article "When Patent Eligibility Changes:
Agency Guidance, Examiner Behavior, and Applicant Filing".

This deposit holds every script that produced a number in the article and its supplement,
the subclass panels the estimates are computed from, and every output file those numbers
are read from. It does not hold the raw inputs or the application-level files built from
them, which are public, large, or both; Section 4 says where each comes from and which
scripts rebuild the panels. `submission/irle/Supplementary_Material.md` gives the full
ordered pipeline of 42 scripts with the command for each.

## 1. What can be checked without the raw data

The panels are in the deposit, so every estimate can be rerun from them (section 3). The
quickest checks take a minute or less each:

```
python e101_30_figures_r2.py
python e101_32_figures_appendix.py --numbered
python e101_39_leave_one_out.py
python e101_33_temporal_placebo.py
python e101_37_g07b_control.py
```

The first two rebuild Figures 1 to 5 and D.1 to D.3 from the output files. Each of the
other three stops with GATE FAIL unless it first reproduces estimates on record, then
writes its own output file. A rerun rewrites those files with the same numbers up to
floating-point rounding: on a clean copy of this deposit the largest difference was
2e-7 percentage points, and the printed timing lines differ. The figure files are redrawn
byte for byte only with the same fonts and matplotlib version, so compare them by eye.

`submission/checks/e101_irle_number_check.py` derives each number in the article from the
output files and fails if the text and the files disagree. It reads the article's Markdown
source, `submission/Eligibility_Manuscript_STYLED.md`. The article is under review and its text is not in this deposit; the checker is included so that its ledger can be read, and it runs once the article's Markdown source is added. The deposit lets
a reader verify every reported output and regenerate every output downstream of the
panels; regenerating the panels themselves needs the raw data (section 4).

## 2. Software

Python 3.13 with numpy, pandas, pyfixest, openpyxl and matplotlib, and R with HonestDiD
0.2.8 for the eleven R scripts. The pipeline ran in two environments, and the supplement
lists which steps ran in which: `requirements-pyfixest-0.50.1.txt` pins the PC
environment that `e101_data_manifest.txt` records (R 4.6.0), and
`requirements-pyfixest-0.60.0.txt` pins the one used for the steps the supplement lists
under pyfixest 0.60.0. Both versions use the offset form of the exposure term.

## 3. What regenerates from this deposit, and what needs the raw data

Regenerates from the deposited files. Every estimate, interval, placebo, sensitivity
result, table row and figure is computed from the subclass panels deposited here
(`e101_panel_*.csv`, `e101_panel_oa_cohort_month.csv.gz`), the aggregated cohort panel
`e101_incumbent_cells.csv.gz`, the decisions chart `ieg_sme_crt_decisions.xlsx`, and the
outputs of earlier steps. Run from the root of the deposit, in the order of the
supplement's table, skipping the panel builds named below. Step 7 runs as
`python e101_04_incumbent.py --from-cells`, which estimates the incumbent and entrant
cells from the aggregated cohort panel and stops unless it reproduces the recorded
estimates. The R scripts read the coefficient and covariance exports that the Python
steps write (folders named `e101_honestdid*`) and write one CSV each.

Needs the raw data. The panel builds: steps 1 to 4, 9, 15, 19 and 25, and step 7's
aggregation (`--export-cells`), which read the application-level files of section 4.
These are public but are not deposited.

A fresh run. Seven R scripts resume: they skip any cell already present in their output
file. To regenerate rather than reuse those results, delete the output first:
`e101_breakdown_bisect.csv` (e101_08), `e101_robust_intervals.csv` (e101_09),
`e101_fd_honestdid.csv` (e101_15), `e101_checks_honestdid.csv` (e101_21),
`e101_courts_honestdid.csv` (e101_27), `e101_constructions_fullwindow_honestdid.csv`
(e101_29) and `e101_monthly_honestdid.csv` (e101_35). The Python steps overwrite their
outputs on every run.

## 4. Rebuilding the panels from the raw inputs

The panel builds read six inputs, all public:

| Input | Source | Read by |
| --- | --- | --- |
| `ieg_sme_crt_decisions.xlsx`, the chart of subject-matter-eligibility court decisions (deposited) | USPTO Office of Patent Legal Administration, Subject Matter Eligibility page | steps 1, 18, 31 |
| `e2_apps_fw_YYYY.csv`, 2001 to 2026, one row per application | built by `e2_08_build_portfolio_oldshare.py` from the Patent File Wrapper bulk data (USPTO Open Data Portal) | step 2 |
| `bq-cpc-*.json` and `bq-results-*.json`, CPC subclasses and harmonized assignees by application | Google Patents public data on BigQuery (`patents.publications`) | step 2 |
| `oa_allrej_2007_2025.csv`, rejection grounds by office action | USPTO Office of the Chief Economist, Office Action Research Dataset | steps 9, 19, 25 |
| `transactions-005.csv`, prosecution events | USPTO Office of the Chief Economist, Patent Examination Research Dataset (PatEx) | step 15 |

Step 2 writes the application-level files `e101_apps_enriched_YYYY.csv`, which steps 3, 4,
7 (aggregation only), 15, 19 and 25 read; they are not deposited. Each build prints its
row counts, and `e101_panel_build_log.txt`, `e101_panel_subclass_log.txt`,
`e101_build_enrichment_log.txt` and `e101_panel_fd_validation.txt` record those of the run
behind the outputs here. `e101_data_manifest.txt` records the SHA-256 of every raw input
used, and `python e101_38_data_manifest.py --data-dir <folder> --oa-path <file>` hashes a
reader's copies for comparison.

## 5. Checksums

`MANIFEST.sha256` lists the SHA-256 of every file in the deposit. Git stores the files
byte for byte (`.gitattributes`), so the checksums hold on any system.
