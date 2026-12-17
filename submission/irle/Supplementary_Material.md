# Supplementary Material: Reproduction Protocol

When Patent Eligibility Changes: Agency Guidance, Examiner Behavior, and Applicant Filing

The full pipeline is 42 scripts (31 Python and 11 R) run in the order below. Steps 1 to 12 produce the main estimates; steps 13 to 22 produce the robust intervals and the robustness results of Appendix B.4 and B.5; steps 23 to 33 produce further checks, namely levels, the lead window from 2012, clock and exposure, placebo assignment for the revised statistics, the court cells on complete-data windows, and the constructions of Table B.4.3 from 2012; steps 34 to 38 produce the temporal placebo, the sensitivity of the monthly step under relative magnitudes and under smoothness, and the G07B taxonomy check; steps 39 and 40 draw the figures; step 41 re-estimates the 2019 cell with each software subclass dropped (Table B.4.1); and step 42 re-estimates the aggregate filing cells with the absent cells set to zero (Appendix B.5). The working directory is the Dissertation folder, and the scripts read the office-action extract in place from its own path. Python is 3.13 with pyfixest, release 0.50.1 for the filing-margin steps and 0.60.0 for steps 10, 14, 16, 17, 18, 20, 22, 23, 26, 27, 28, 29, 31, 33, 34, 35, 38, 41, and 42, whose exposure offset the earlier release does not support; R uses HonestDiD 0.2.8. Steps 1, 2, 3, 4, 5, 7, 9, 10, 15, 19, 23, 25, and 40 carry a --selftest mode that validates their logic on synthetic data with a planted effect, steps 12, 21, 24, 30, 32, 34 to 38, 41, and 42 begin with the validation cells of S.4, and each step writes its outputs to disk for inspection before the next stage consumes them.

## S.1 Inputs

The pipeline requires five inputs, the first three in the working directory. These are ieg_sme_crt_decisions.xlsx, the OPLA subject-matter-eligibility court-decisions chart; the file-wrapper spine e2_apps_fw_2001.csv through e2_apps_fw_2026.csv; the BigQuery assignee pulls bq-results-*.json together with the CPC pull bq-cpc-*.json; and the office-action extract oa_allrej_2007_2025.csv, which steps 9, 19, and 25 read in place via --oa-path; and the PatEx transactions file (application number, event code, recorded date; coverage through June 11, 2023), which step 15 reads. The pipeline below consumes them in that order. Steps 24, 25, 30, and 32 run on the machine that holds these inputs, and the rest read only outputs that earlier steps wrote. Step 7 reads the enriched application files, which hold application-level data, so it has two further modes. With --export-cells it writes the cohort panel aggregated to event, cohort, subclass, group, entity size and quarter (e101_incumbent_cells.csv.gz), which holds counts only; with --from-cells it estimates from that panel and stops unless every coefficient equals the recorded e101_incumbent_estimates.csv within a millionth of a log point. The deposit holds the panel, so the cohort estimates regenerate without the raw files.

## S.2 Pipeline

| Step | Script | Command | Produces |
| --- | --- | --- | --- |
| 1 | e101_00_build_affected_cpc.py | --build --min-patents 3 | e101_affected_cpc.json, e101_affected_cpc_audit.txt |
| 2 | e101_01_build_enrichment.py | --build --years 2001-2026 | e101_apps_enriched_YYYY.csv (2001 to 2026) |
| 3 | e101_02_build_panel.py | --build | e101_panel_filings.csv, e101_panel_allowance.csv, e101_events.csv |
| 4 | e101_02b_build_panel_subclass.py | --build | e101_panel_subclass.csv |
| 5 | e101_03_estimate.py | --run | e101_estimates.csv, e101_eventstudy_coefs.csv, e101_honestdid/ |
| 6 | e101_03_honestdid.R | source() | e101_honestdid_results.csv |
| 7 | e101_04_incumbent.py | --build | e101_incumbent_estimates.csv, e101_honestdid_incumbent/ |
| 8 | e101_04_honestdid_incumbent.R | source() | e101_incumbent_honestdid_results.csv |
| 9 | e101_05_build_oa_panel.py | --build --oa-path "…\oa_allrej_2007_2025.csv" | e101_panel_oa_subclass.csv |
| 10 | e101_06_estimate_oa.py | --run | e101_oa_estimates.csv, e101_oa_eventstudy.csv, e101_honestdid_oa/ |
| 11 | e101_06_honestdid_oa.R | source() | e101_oa_honestdid_results.csv |
| 12 | e101_08_honestdid_bisect.R | Rscript | e101_breakdown_bisect.csv |
| 13 | e101_09_robust_intervals.R | Rscript | e101_robust_intervals.csv |
| 14 | e101_10_randomization_inference.py | --draws 2000 | e101_ri_peg_draws.csv, e101_ri_peg_summary.txt |
| 15 | e101_12_build_first_disposition_panel.py | --build --data-dir ... --oa-path ... | e101_panel_fd_subclass.csv, e101_panel_fd_validation.txt |
| 16 | e101_13_first_disposition_estimates.py | (no arguments) | e101_fd_estimates.csv, e101_fd_summary.txt |
| 17 | e101_14_export_fd_honestdid.py | (no arguments) | e101_honestdid_fd/ (first-disposition and leave-one-out cells) |
| 18 | e101_16_taxonomy_robustness.py | (no arguments) | e101_taxonomy_robustness.txt, e101_honestdid_fd/ (taxonomy cells) |
| 19 | e101_18_pc_builds.py | --primary --cohort --data-dir ... --oa-path ... | e101_panel_oa_subclass_primary.csv, e101_cohort_zerofill/ |
| 20 | e101_19_primary_cpc_estimates.py | (no arguments) | e101_primary_cpc_estimates.txt, e101_honestdid_fd/ (primary-subclass cells) |
| 21 | e101_15_honestdid_fd.R | Rscript | e101_fd_honestdid.csv |
| 22 | e101_17_ri_full_control.py | --pools size_floor,top25,top50,top100,top200,top400 | e101_ri_fullctrl_draws_*.csv, e101_ri_fullctrl_summary_*.txt |
| 23 | e101_20_six_checks.py | --run | e101_six_checks/ (levels.csv, fullwindow_eventstudy.csv, baselines.csv, berkheimer.csv, pretrend_tests.txt), e101_honestdid_checks/ |
| 24 | e101_21_honestdid_checks.R | source() | e101_checks_honestdid.csv |
| 25 | e101_22_build_cohort_month_panel.py | --data-dir ... --oa-path ... | e101_panel_oa_cohort_month.csv.gz |
| 26 | e101_23_check4_clock.py | --run | e101_check4/ (lag_by_quarter.csv, estimates.csv, monthly_eventstudy.csv) |
| 27 | e101_24_ri_checks.py | --draws 2000 | e101_check3/ri_draws.csv, ri_summary.txt |
| 28 | e101_25_ri_monthly_step.py | --draws 2000 | e101_check3/ri_monthly_draws.csv, ri_monthly_summary.txt |
| 29 | e101_26_court_filing_checks.py | (no arguments) | e101_check2_courts/, e101_honestdid_checks2/ |
| 30 | e101_27_honestdid_courts.R | source() | e101_courts_honestdid.csv |
| 31 | e101_28_constructions_fullwindow.py | (no arguments) | e101_honestdid_fullwindow/, e101_check2_constructions.txt |
| 32 | e101_29_honestdid_constructions.R | source() | e101_constructions_fullwindow_honestdid.csv |
| 33 | e101_31_retained_and_cohort_tables.py | (no arguments) | e101_check4/ (window_end_2019Q3.csv, cohort_rates.csv, cohort_mix.csv) |
| 34 | e101_33_temporal_placebo.py | (no arguments) | e101_check3/temporal_placebo.csv, temporal_placebo_summary.txt |
| 35 | e101_34_export_monthly_honestdid.py | (no arguments) | e101_honestdid_monthly/ (betahat_<tag>.csv, sigma_<tag>.csv) |
| 36 | e101_35_honestdid_monthly.R | source() | e101_monthly_honestdid.csv |
| 37 | e101_36_honestdid_monthly_sd.R | source() | e101_monthly_sd_honestdid.csv |
| 38 | e101_37_g07b_control.py | (no arguments) | e101_check3/g07b_control.csv |
| 39 | e101_30_figures_r2.py | (no arguments) | figures fig_levels_2012_2020, fig_monthly_step, fig_peg_fullwindow |
| 40 | e101_32_figures_appendix.py | --numbered | e101_six_checks/filing_levels.csv and filing_levels_by_year.csv; figures fig_court_eventstudies, fig_breakdown_windows, fig_filing_peg, fig_filing_levels, fig_101_vs_103; Figure_1 to Figure_5 and Figure_D1 to Figure_D3 |
| 41 | e101_39_leave_one_out.py | (no arguments) | e101_check3/leave_one_out.csv |
| 42 | e101_40_zerofill_aggregate.py | (no arguments) | e101_check3/zerofill_aggregate.csv, zerofill_aggregate_summary.txt |

## S.3 Methodological conventions

Every headline estimate is a Poisson (PPML) difference-in-differences at the CPC-subclass level (Santos Silva and Tenreyro 2006), with a treated arm against control subclasses, an eight-quarter pre-window and a five-quarter post-window that begins with the event quarter, a sample that ends at the fourth quarter of 2024, standard errors clustered on the subclass, and the examiner margin carrying an exposure offset of log(first actions). The relative-magnitudes sensitivity of Rambachan and Roth (2023) governs inference rather than the asymptotic standard errors, because the treated arms contain few cross-sectional units; the reported breakdown M̄ is the smallest violation of parallel trends, in multiples of the largest pre-period violation, at which the robust confidence set for the post-period average effect admits zero, located by bisection to a tolerance of 0.01. Court-decision dates are placebos and guidance dates are treatments. On the examiner margin I date the 2014 tightening at the June 25, 2014 preliminary examination instructions and rerun it at the December 16, 2014 Interim Eligibility Guidance as a robustness check. On the filing margin *Alice* enters at its June 19, 2014 decision date as a court placebo, and the 2014 to 2016 guidance stream is pooled at the December 16, 2014 Interim Eligibility Guidance.

Steps 23 to 33 keep these conventions and add four. On the examiner margin each 2019 cell is also estimated with leads from the first quarter of 2012, when the office-action extract becomes complete, and each court cell on a complete-data window that begins in 2012 and ends before the next agency action. A panel by month of first action and year of filing dates the 2019 step by month and holds filing cohort fixed. Placebo assignment draws seven control subclasses 2,000 times, with seed 20261117, from the 29 at least as large as the smallest software subclass, and computes each two-sided p-value from the exceedance count as (1 + exceedances) / (1 + draws).

Steps 34 to 38 each fixed their design in the script's header before the script was run. The temporal placebo moves the monthly comparison, four months before a date against four months after it with the date left out, to January of each other year from 2013 through 2021 and to every month from May 2012 through August 2021 whose span excludes January 2019, reports the rolling dates also on the 48 whose spans hold no agency action of the ledger and the 25 that hold no action of the ledger at all, ranks every date on the absolute log coefficient, and computes p as (1 + dates as far) / (1 + dates), an empirical exceedance fraction rather than a calibrated p-value, since the rolling spans overlap. Both sensitivity analyses of the monthly step target the February to May 2019 average of the monthly event study with both entity sizes pooled and the December 2018 reference left out. Under relative magnitudes, createSensitivityResults_relativeMagnitudes locates the breakdown by bisection to 0.01 and reports the robust interval at M̄ = 1; under smoothness, createSensitivityResults with HonestDiD's default interval for that restriction locates the breakdown M, in log points per month, by bisection to 0.001 and reports the interval at a benchmark, the largest change in slope among the eleven 2018 leads and the reference, fixed before the run at 0.1504 and 0.1370.

## S.4 The validation cell

The 2019 Revised PEG software §101 breakdown is M̄ = 1.06: the robust confidence set excludes zero at 1.047 and admits it at 1.055. Step 12 evaluates this cell first and stops unless the result falls in the interval from 1.05 to 1.10 that a 0.05 grid returned on October 28, 2026.

Step 21 evaluates the validation cell first, as step 12 does, and stops unless it reproduces the breakdown of 1.06. Its output holds the breakdown and the robust interval at M̄ = 1 for the fifteen constructions of Table B.4.3 and for the first-action allowance share.

Steps 24, 30, and 32 each begin the same way. Step 24 stops unless the eight-quarter 2019 cell breaks down above 1.05 and at most 1.10; step 30 stops unless *Myriad* on its eight-quarter window breaks down above 0.19 and at most 0.21; and step 32 stops unless the main construction from 2012 breaks down above 0.77 and at most 0.79. Steps 34 to 38 begin with a gate of their own: step 34 stops unless January 2019 reproduces step 28's monthly estimates to 0.05 points, step 35 unless every exported coefficient equals step 26's to 1e-10, steps 36 and 37 unless the target equals −23.4% and −19.4% to 0.05 points, step 38 unless its recorded run reproduces the quarterly and monthly estimates on record, step 41 unless the full software arm reproduces e101_oa_estimates.csv to 1e-8 in log points, and step 42 unless the unfilled panel reproduces e101_estimates.csv to 1e-8.
