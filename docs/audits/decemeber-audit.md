# Transit Atlas — December 2026 Technical Audit

Audit performed on `research/kepler-population-archive-audit` at `373f6d0` (clean working tree at inspection). This is a repository-state review; checks below are limited to the observed environment and data available in the checkout.

## A. Executive summary

Transit Atlas is a mature research prototype for offline exploration of similarity among Kepler Objects of Interest. Its strongest foundation is the separation of Python reference/data preparation, Rust numerical engine, and Tauri/TypeScript/Three.js presentation. Ranking, projection auditing, uncertainty sensitivity, release comparison, study-file provenance and light-curve workflows are substantially implemented. Rust and desktop checks passed.

The principal readiness gap is reproducibility of the Python research and FITS replay suite: the available `python3` lacks scientific packages, and replay subtests could not access their pinned FITS products. The latest population/archive work is a research milestone, but does not by itself demonstrate population-wide scientific validation. UI automated coverage is narrower than the scientific core. Avoid interpreting catalogue dispositions as independent planet confirmation.

## B. Current project status

| Capability | Status | Evidence / limitation |
|---|---|---|
| Eight-dimensional catalogue model, transformations, KNN and distance contributions | Implemented | `reference/transit_atlas.py`, `crates/atlas-core/src/lib.rs`; Rust fixture parity passed. |
| PCA display projection and audit | Implemented | `crates/atlas-core/src/projection_audit.rs`; independent calculation test passed. PCA is presentation geometry, not ranking space. |
| Host-separated evaluation | Implemented in code, not verified in this environment | `reference/evaluate.py`, `docs/research/evaluation.md`; Python imports were blocked. |
| Uncertainty scenarios and exact rank sensitivity | Implemented | Rust `stability.rs` and `exact_sensitivity.rs`; tests passed. Findings depend on assumed perturbation ranges/distributions. |
| Catalogue release comparison | Implemented | `release.rs`; comparable and missing-data behavior tested. |
| Kepler import, folding, provenance | Implemented, replay incompletely verified | `reference/import_kepler_lightcurve.py`, `kepler_lightcurve.py`, Tauri light-curve commands; identity mismatch tests passed in partial Python run; replay fixture access errored. |
| Portable study save/restore | Implemented | `desktop/src-tauri/src/study_files.rs`, `desktop/src/study-file.ts`, `study-restore.ts`; tests passed including preservation after verification failure. |
| Desktop candidate/neighbour/projection/light-curve experience | Implemented; UI coverage partial | `desktop/src/main.ts`, `scene.ts`, inspector modules; production build passed, but automated UI behavior tests are limited. |
| Population sample and archive eligibility research | Partially implemented / research stage | `docs/research/kepler-population-validation-study.md`, `kepler-population-archive-audit.md`, corresponding reference scripts. The broad validation programme should not be represented as completed without full replay and sample evidence. |

## C. Architecture overview

`reference/` provides the Python catalogue model, evaluation, exports, data audits and Kepler processing. `data/fixtures/` supplies checked values for Rust parity; `data/generated/` is the bundled offline catalogue. `crates/atlas-core/` implements scaling/ranking and scientific diagnostics. `desktop/src-tauri/` owns native commands, bundled data and study file I/O. `desktop/src/` owns UI state and Three.js rendering. `docs/` records methods, studies and validation evidence.

The boundaries are sensible and support offline operation. The key maintenance risk is semantic drift: scientific definitions exist in Python and Rust, while the UI transforms results for display. Current parity tests are valuable but concentrated on core fixtures; newer research paths and end-to-end UI behavior have less cross-layer coverage.

## D. Completed milestones

The branch history shows a sequence of merged milestones: core explorer and numerical methods; projection audit and exact rank sensitivity; Kepler light-curve integration; provenance-bearing study files and restore-failure preservation; native macOS replay harness; SAP/PDCSAP sensitivity; detrending preservation; multi-quarter PDCSAP validation; population sample design; archive eligibility audit.

At audit time, current branch `373f6d0` is clean and its commit is already included in `origin/main` at merge `fb6ce2f`; local `main` is four commits behind. Thus this research branch represents the remote main tip, not a dangling unintegrated change. Research completion in Git means the audit commit was delivered; it does not imply all population validation questions have been answered.

## E. Outstanding work

| Priority | Task | Why / locations | Prerequisites | Size | Completion evidence |
|---|---|---|---|---|---|
| Critical | Establish reproducible Python environment and complete reference suite | Scientific claims and FITS replay cannot be fully checked; `reference/requirements.txt`, setup docs, tests | Identify supported Python and required raw-data assets | Medium | Full suite passes in documented environment, with reproducible commands and fixture hashes. |
| High | Execute population validation sample against pinned FITS | Current population work is design/audit-heavy; `reference/design_kepler_population_sample.py`, tests, `docs/research/kepler-population-validation-study.md` | Environment and locked sample criteria | Large | Deterministic selection, source checksums, replay results, exclusions and denominators documented. |
| High | Finalize archive eligibility results and selection accounting | Prevent denominator/availability bias; `reference/audit_kepler_population_archive.py`, archive audit doc | Pinned archive extract and population definition | Large | Re-runnable counts, query/version/hash, disposition and missingness accounting. |
| High | Expand cross-language regression fixtures | Prevent Python/Rust/UI semantic drift | Stable examples for research paths | Medium | Candidate IDs, ranks, contribution totals and provenance agree across layers. |
| Medium | Add UI workflow tests | Current `desktop/tests` focus on study files and restore | Testable UI seams | Large | Candidate selection, ranking highlight, projection and light-curve interactions covered. |
| Medium | Measure and address startup/bundle size | Vite warns Three.js chunk exceeds 500 kB | Baseline on supported Macs | Small–Medium | Measured improvement or documented reason to retain bundle. |
| Medium | Record Tauri capability and dependency security review | Build success does not establish least privilege/advisory status | Platform support definition | Medium | Capability review and repeatable dependency audit evidence. |
| Low | Clarify research status and contributor setup | Design/results are adjacent; returning contributors need setup/data requirements | Environment decision | Small | Docs distinguish proposed, executed and validated work. |

## F. Technical debt register

| Issue | Location | Severity | Impact | Recommended resolution |
|---|---|---|---|---|
| Missing Python scientific packages in observed interpreter | `reference/requirements.txt` and setup docs | High | Reference tests and analyses cannot run in a clean environment. | Specify supported Python and reproducible dependency setup; do not rely on ambient packages. |
| FITS replay fixture failures unresolved | `reference/test_kepler_lightcurve_archive.py`, raw data | High | Cannot establish byte-to-derived-series reproducibility here. | Verify expected files, manifest hashes and complete traceback; classify missing assets separately from mismatches. |
| Narrow automated UI coverage | `desktop/tests/` | Medium | Scientific presentation regressions may escape build checks. | Add integration-level interaction checks for critical workflows. |
| Duplicated model semantics across languages | Python reference and `crates/atlas-core` | Medium | Feature order/transforms/tie rules can diverge. | Add edge-case parity fixtures for all exported scientific results. |
| Research status can be mistaken for completed validation | `docs/research/` population reports | High | Risks overclaiming evidence from a study design or audit. | Label design, execution and results distinctly; publish conclusions with reproducible outputs. |
| Large initial Three.js chunk | desktop Vite build | Low–Medium | Potential startup/memory cost. | Measure on target systems before code splitting. |
| Security/dependency posture not established by tests | Tauri capabilities and locks | Medium | Passing tests/build are not a vulnerability or permission audit. | Review capabilities and run recorded advisory checks. |

## G. Scientific and methodological assessment

Strengths include host identity separation, host-based partitioning design, frozen scaling/projection intent, ranking in standardized 8D space, distance contribution inspection, independent projection calculation, signal-specific ephemerides and provenance-rich processing. Tests cover mismatch rejection, quality masking, phase folding edge cases, exact rank boundaries and replay fingerprints.

Limitations: Python evaluation was not fully executed; raw FITS replay was not verified; PCA necessarily distorts some high-dimensional relationships; uncertainty conclusions rely on their stated scenarios/ranges and should not be presented as calibrated posterior probabilities. A KNN similarity result is not a planet probability. Archive dispositions are metadata, while confirmation requires independent evidence. Population inference must report sample selection, archive availability, missingness, host/signal counting and exclusions to avoid selection bias. These are reasonable boundaries for an exploratory tool, but they constrain claims.

## H. Testing and build results

- `python -m unittest discover -s reference -v`: not executable; shell reports `python: command not found`.
- `python3 -m unittest discover -s reference -v`: failed, 26 tests run, 10 errors. Multiple modules could not import `numpy` or `matplotlib`. Two pinned FITS replay subtests also errored. Individual KOI/KIC, period and signal-role mismatch checks passed. Missing modules are environment failures; the FITS errors remain unclassified because full traces and asset-presence checks were not completed.
- `cargo test -p atlas-core --locked`: passed, 12 tests, 0 failures.
- `cd desktop && bun run test`: passed, 10 tests, 0 failures.
- `cd desktop && bun run build`: passed TypeScript check and Vite build. Vite warned the Three.js chunk is about 502 kB minified.
- `cargo test --manifest-path desktop/src-tauri/Cargo.toml`: passed, 7 tests, 0 failures.

No dependencies were installed. The earlier interrupted check is not counted as evidence; the listed checks above were subsequently observed to completion.

## I. Documentation assessment

There is broad coverage of methods, mathematics, evaluation, light curves, study formats and research. The main weakness is reproducibility/status clarity across design papers, executed analyses and validation records. Setup docs should identify Python version, dependency pins and required FITS assets. Research reports should make denominators, query version/hash, exclusions and result status easy to find. The docs index is organized by scientific foundations, methods and evidence, with visual assets and validation notes separated.

## J. Recommended development roadmap

1. **Critical blockers:** document and reproduce Python environment and raw-data prerequisites; run all reference tests and FITS replay.
2. **High-priority engineering:** expand Python/Rust/export/UI parity fixtures and capability review evidence.
3. **Outstanding core functionality:** execute the locked population sample and archive eligibility accounting.
4. **Scientific improvements:** assess sample selection and missing-data effects; keep archive metadata distinct from independent confirmation and state uncertainty assumptions.
5. **Performance/usability:** measure startup/memory and add UI interaction tests; optimize bundle only when measurements justify it.
6. **Longer term:** broaden validation to additional pinned samples/releases while preserving offline provenance.

Order matters: establish the repeatable environment and replay first; then complete research execution; then widen integration/UI tests; finally tune performance and broaden scope.

## K. Recommended next task

**Make the Python reference and FITS replay suite reproducible, then run it to completion.** This is the highest-value first task because the population work and scientific evidence depend on Python processing that was not verifiable in the audit environment. Inspect `reference/requirements.txt`, test import errors, raw-product manifest and `test_kepler_lightcurve_archive.py`; document required interpreter/packages/data without silently treating missing FITS files as successful replay. Completion is a documented environment and asset checklist, a full test run, and a clear classification of each remaining failure.

## L. Overall assessment

The core is thoughtfully structured and scientifically inspectable, with meaningful Rust and desktop verification. The principal weakness is a break in reproducibility across the Python research and raw-data layer, compounded by limited UI integration coverage. Transit Atlas is ready for continued development as an exploratory catalogue tool; population-level conclusions should wait for complete, replayable sample evidence. Remaining work is medium-to-large for population research, medium for cross-layer/UI validation, and small for documentation and measured performance improvements.
