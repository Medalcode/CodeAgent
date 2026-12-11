# G3.7 — CI/CD Integrity Validation Audit

Audit date: 2026-11-29
Repository: `C:\Users\Jonatthan\Documents\Github\CodeAgent`
Remote: `https://github.com/Medalcode/CodeAgent.git` — credential redacted; canonical repository is `Medalcode/CodeAgent`.
Branch: `main`
HEAD / local baseline: `0e40f6ea8d4fa16e45effb53aa1f783e89b1a7f7`
Remote `main`: `0e40f6ea8d4fa16e45effb53aa1f783e89b1a7f7` at audit start.

Status labels used below:
- **DIRECT**: reproduced from command output, workflow file, run metadata, or source file.
- **INFERENCE**: interpretation based on DIRECT evidence; not proven by an executed smoke test.

## 1. Baseline and Scope

### Baseline
- **DIRECT**: `git status --porcelain=v1` reported `83` dirty entries at audit start. Dirty state was pre-existing and included modified workflows, Dockerfile, frontend sources, tests, SDD files, generated graph artifacts, deleted `fix_encoding.py`, and untracked audit reports.
- **DIRECT**: Branch is `main`; `git rev-parse HEAD` is `0e40f6ea8d4fa16e45effb53aa1f783e89b1a7f7`.
- **DIRECT**: Local HEAD matched remote `main` at `0e40f6ea8d4fa16e45effb53aa1f783e89b1a7f7`.
- **DIRECT**: No repository files were modified during evidence collection; the only new repository file is this report. Historical validation used isolated ZIP extracts under `C:\Users\Jonatthan\AppData\Local\Temp\opencode\g37_<sha>`.

### Scope
- Evaluate whether committed CI validates the canonical React + TypeScript + Vite Desktop UI architecture.
- Identify last successful CI state and first observable failure.
- Attribute Ruff regressions to G3.6 / G3.6.1 versus older history.
- Determine whether failures are deterministic or intermittent.
- Verify frontend lint/build, Python tests, SDD checks, packaging, Docker, and Desktop runtime coverage.
- Recommend remediation without implementing it.

### Out of scope
- No code, tests, config, workflow, dependency, packaging, or SDD changes.
- No Ruff autofix.
- No commit or push.
- No G3.8 implementation.

## 2. Local Toolchain and Environment

**DIRECT**

| Component | Version / value |
|---|---|
| OS | Windows 10 Pro, `10.0.19045`, 64-bit |
| Python | `3.14.6`, `C:\Python314\python.exe` |
| Node | `v24.18.0` |
| npm | `11.16.0` |
| Ruff | `0.16.2` |
| pytest | `9.1.1` |
| Docker client | `29.6.2`, API `1.55`, context `desktop-linux` |
| GitHub CLI | authenticated as `Medalcode` |

- **DIRECT**: `docker version` failed to connect to the Docker API: `failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine`.
- **INFERENCE**: Docker image build could not be executed locally; Docker validation is based on workflow/source analysis.

## 3. Committed CI Workflow at HEAD

**DIRECT**: `.github/workflows/ci.yml` at `0e40f6e` has these steps in `lint-and-test` on `ubuntu-latest`:

1. `actions/checkout@v4`
2. `actions/setup-python@v5` with Python `"3.11"` and pip cache from `mis_agentes_inteligentes/requirements.txt`
3. `Install Dependencies`:
   - `python -m pip install --upgrade pip`
   - `pip install ruff`
   - `pip install -r mis_agentes_inteligentes/requirements.txt`
4. `Run Ruff Linter`: `ruff check .`
5. `Run Fast SDD Consistency Check`: `python scripts/sdd_check.py`
6. `Run Fast SDD Adversarial Self-Check`: `python scripts/sdd_check.py --test-adversarial`
7. `Run Test Suite`: `PYTHONPATH: mis_agentes_inteligentes`, `python -m unittest discover -s tests`

`docker-build` runs on `ubuntu-latest`, `needs: lint-and-test`, uses Docker Buildx and `docker/build-push-action@v5` with context `.`, file `Dockerfile`, `push: false`, tag `opencode-hub:latest`.

### Committed workflow gaps
- **DIRECT**: No `actions/setup-node`, no `npm ci`, no frontend lint, no TypeScript build, and no Vite build.
- **DIRECT**: Ruff is unpinned.
- **DIRECT**: pytest is not installed and unittest is the only Python test runner.
- **DIRECT**: SDD and Docker jobs are downstream of Ruff; a Ruff failure prevents all later validation.
- **DIRECT**: Frontend build output `frontend/dist` is not produced by committed CI.

### Dirty local workflow proposal
**DIRECT**: Dirty `.github/workflows/ci.yml` adds Node `22`, `npm ci`, `npm run lint`, `npm run build`, installs `pytest`, and runs `python -m pytest -q`. It is uncommitted and therefore does not protect the current remote baseline.

## 4. GitHub Actions History

**DIRECT**: `gh run list --repo Medalcode/CodeAgent` showed `164` completed workflow runs.

### Last successful CI
- Run: `33228768486`
- Commit: `6266c7715bea968cc9d1fcb2d75069b370a94f7f`
- Created: `2026-08-29T02:22:01Z`
- Result: success.
- Jobs:
  - `lint-and-test`: success; `Run Ruff Linter` success, `Run Test Suite` success.
  - `docker-build`: success.
- **DIRECT**: This old workflow had no SDD steps and no frontend steps.

### Last completed success versus current failure
- **DIRECT**: After run `33228768486`, every observed completed run through `0e40f6e` failed.
- **DIRECT**: Current HEAD run is `34670282697` at `0e40f6ea8d4fa16e45effb53aa1f783e89b1a7f7`, created `2026-09-12T03:24:33Z`.
- **DIRECT**: Current HEAD jobs:
  - `lint-and-test` job `103490238011`: failure at step `5=Run Ruff Linter`.
  - Skipped: `6=Run Fast SDD Consistency Check`, `7=Run Fast SDD Adversarial Self-Check`, `8=Run Test Suite`.
  - `docker-build` job `103490540567`: skipped.
- **DIRECT**: CI log used Python `3.11.16` and installed `ruff-0.16.7`.

### Failure attribution over time
- **DIRECT**: Earliest observed failure of any kind in available history is run `27476509004`, commit `f466b92fda14b9abe8a97f523daae76665c7ee46`, created `2026-06-13T19:17:53Z`; both `Tests` and `Lint & Type Check` failed.
- **DIRECT**: Run `33112254096`, commit `ef9c8249e01df1664643ad056aa96c7dcc872a3f`, created `2026-08-27T20:13:18Z`, had `Run Ruff Linter:success` and `Run Test Suite:failure`.
- **DIRECT**: Run `33230756077`, commit `d91af9b15789ad8ca6f817e7658274ea6f85b9de`, created `2026-08-29T03:11:01Z`, is the first failure after the last success in the current uninterrupted failure streak and failed at `Run Ruff Linter`.
- **DIRECT**: Older failures included test failures; the current streak is consistently blocked by Ruff.
- **INFERENCE**: CI has both a long-standing intermittent test-failure history and a newer deterministic Ruff-blocking failure state.

## 5. Ruff Evidence

### Configuration
**DIRECT**: `pyproject.toml` contains:
- `target-version = "py311"`
- `line-length = 100`
- select: `["E","F","I","N","W","UP","B","SIM","ARG","PT","C4","RUF100"]`
- ignore: `["B008","E501"]`
- per-file: `"tests/*.py" = ["ANN","PT"]`

### Current dirty worktree
**DIRECT**: `ruff check .` exited `1` with `Found 547 errors`, `378 fixable`, and `35 hidden unsafe`.

Rule totals:
`W293 189`, `I001 51`, `UP006 50`, `F401 47`, `N806 39`, `E402 30`, `E701 22`, `W292 22`, `UP015 13`, `W291 10`, `F841 8`, `UP035 8`, `UP045 8`, `invalid-syntax 7`, `N802 7`, `B007 6`, `F821 5`, `ARG001 4`, `SIM105 4`, `ARG005 3`, `E722 3`, `F541 3`, `ARG002 1`, `B005 1`, `E401 1`, `F601 1`, `SIM102 1`, `SIM108 1`, `SIM117 1`, `SIM210 1`.

Notable correctness findings:
- **DIRECT**: `invalid-syntax` in `accidental_complexity.py:61-64`.
- **DIRECT**: `F821` in `mis_agentes_inteligentes/agent_pipeline.py:71` for `TaskType` and `ExecutionLevel`.
- **DIRECT**: `ExecutionLevel` is defined later at line `101`; `TaskType` is imported later at line `120`.
- **INFERENCE**: Python `3.11` evaluates these annotations at definition time, while local Python `3.14` deferred annotations may mask the import-time error.
- **DIRECT**: `F821` in `mis_agentes_inteligentes/cognitive_directives.py:14` for `Any`; file has `from __future__ import annotations`.
- **DIRECT**: `F821` in `mis_agentes_inteligentes/main.py:160` for `os`.
- **DIRECT**: `F821` in `orquestador_agente.py:450` for `tiene_api`.
- **DIRECT**: `F601` in `causality.py:11` from repeated key `"test_regression.py"`.
- **DIRECT**: bare `except` findings at `audit_god.py:37`, `legacy_audit.py:24`, and `legacy_audit.py:42`.

### Historical Ruff snapshots
**DIRECT**: Clean ZIP extracts were validated with local Ruff `0.16.2`.

| Commit | Total errors | Safe fixes | Unsafe hidden | Notes |
|---|---:|---:|---:|---|
| `49ce827` | 549 | 380 | 36 | G3.2 / legacy baseline; already failing |
| `2308f92` | 550 | 381 | 36 | +1 net |
| `738dda8` | 550 | 381 | 36 | no CI run observed |
| `5fb9a18` | 549 | 380 | 36 | no CI run observed |
| `0e40f6e` | 549 | 380 | 36 | HEAD; CI fails at Ruff |
| dirty worktree | 547 | 378 | 35 | -2 vs HEAD |

### Pairwise tuple-level changes
**DIRECT**
- `49ce827 -> 2308f92`: added `I001` and `W292` in `tests/test_desktop_pipeline_visualization.py`; removed `F401` in same file.
- `2308f92 -> 738dda8`: no tuple change.
- `738dda8 -> 5fb9a18`: added `F401`; removed `I001` and `W292` in `tests/test_desktop_pipeline_visualization.py`.
- `5fb9a18 -> 0e40f6e`: no tuple change.
- `0e40f6e -> dirty worktree`: added `I001` in `mis_agentes_inteligentes/localcode_server.py`, `tests/test_desktop_ide.py`, and `tests/test_e2e_suite.py`; removed `fix_encoding.py` `UP015`/`W292`, `mis_agentes_inteligentes/agent_pipeline.py` `I001`, and `tests/test_task_contract_canonical.py` `F401`/`W292`.

### Ruff conclusion
- **DIRECT**: Ruff failure existed before G3.6 and remains at HEAD.
- **DIRECT**: G3.6 introduced one transient test-file violation net zero by G3.6.1.
- **DIRECT**: Local and remote Ruff results are deterministic in the measured snapshots; remote used `0.16.7` and local used `0.16.2`, but both fail.
- **INFERENCE**: G3.6 / G3.6.1 did not introduce a persistent net-new Ruff regression; they carried forward a pre-existing Ruff gate failure.

## 6. G3.6 / G3.6.1 Responsibility

| Area | Finding | Responsibility |
|---|---|---|
| Ruff count at `49ce827` | 549 errors | Pre-existing before G3.6 |
| Ruff count after G3.6.1 at `5fb9a18` | 549 errors | No net regression from G3.6 chain |
| `tests/test_desktop_pipeline_visualization.py` | +`I001`, +`W292`, -`F401` at `2308f92`; reversed by `5fb9a18` | Transient G3.6-era test-file churn, corrected |
| G3.6-era CI runs (`738dda8`, `5fb9a18`) | No runs found | Cannot attribute CI behavior to those exact commits |
| HEAD `0e40f6e` CI | Ruff failure, SDD/tests/Docker skipped | Gate-order and pre-existing debt issue, not new G3.6 regression |
| Dirty worktree | 547 errors | Local uncommitted cleanup, not protected CI state |

**INFERENCE**: G3.6 / G3.6.1 should not be labeled the root cause of CI failure. The root cause is an unpinned Ruff gate applied to a repository with hundreds of pre-existing violations, plus a workflow that blocks all later validation behind that gate.

## 7. Python Test Evidence

**DIRECT**
- `python -m unittest discover -s tests` with `PYTHONPATH=mis_agentes_inteligentes`: exit `0`; executed count `223`.
- `pytest --collect-only -q`: exit `0`; `234 tests collected in 6.04s`.
- `pytest -q --disable-warnings`: exit `0`; `233 passed, 1 skipped, 2 warnings in 279.58s (0:04:39)`.
- Test collection difference by file:
  - `tests/test_cognitive_directives.py`: pytest `10`, unittest `0`.
  - `tests/test_database_path.py`: pytest `1`, unittest `0`.

**DIRECT**: `tests/test_cognitive_directives.py` defines `class TestCognitiveDirectives` with plain `test_*` methods, not `unittest.TestCase`; unittest discovery ignores all 10.
**DIRECT**: `tests/test_database_path.py:7` defines `test_default_database_uses_repository_root_in_a_checkout(monkeypatch)`, requiring pytest.

**Test runner conclusion**
- Committed CI's unittest runner checks `223` tests locally.
- pytest checks `234` tests locally, including 11 pytest-only tests.
- The two runners are not equivalent.
- The user-reported `223 passed` aligns with unittest discovery, not the current dirty-tree pytest result.

## 8. SDD Evidence

**DIRECT**
- Dirty worktree `python scripts/sdd_check.py`: exit `0`, `RESULT: PASS`; `INV-001` through `INV-008` `TRACEABLE`; `SPEC-009` through `SPEC-014` `TRACEABLE`.
- Dirty worktree `python scripts/sdd_check.py --test-adversarial`: exit `0`, `PASS (13/13 Cases Detected)`, cases A–M.
- Isolated HEAD `0e40f6e` SDD consistency: exit `0`, `RESULT: PASS`.
- Isolated HEAD `0e40f6e` SDD adversarial: exit `0`, `PASS (13/13 Cases Detected)`.
- Current CI never reached SDD steps because Ruff failed first.

**INFERENCE**: SDD governance is locally healthy, but it is not currently enforced by remote CI. SDD checks do not validate the React UI.

## 9. Ruff Violation Responsibility Classification

Counts below cover the current dirty worktree's 547 violations.

| Category | Count | Rules |
|---|---:|---|
| `TEST_INFRASTRUCTURE` | 229 | `W293 89`, `F401 38`, `I001 34`, `N806 28`, `E402 8`, `N802 7`, `W292 4`, `E701 4`, `ARG001 3`, `ARG005 3`, `SIM105 3`, `F841 2`, `E401 1`, `UP015 1`, `B005 1`, `SIM117 1`, `ARG002 1`, `B007 1` |
| `CANONICAL_PRODUCTION_CODE` | 149 | `W293 33`, `UP006 33`, `E402 21`, `I001 11`, `N806 11`, `W291 8`, `UP045 7`, `F821 5`, `UP035 5`, `F841 4`, `F401 3`, `F541 2`, `SIM108 1`, `SIM210 1`, `ARG001 1`, `W292 1`, `UP015 1`, `SIM105 1` |
| `PROTECTED_SDD_CODE` | 101 | `W293 59`, `E701 18`, `UP006 17`, `UP035 3`, `I001 1`, `F401 1`, `UP045 1`, `F841 1` |
| `HISTORICAL_AUDIT_SCRIPT` | 55 | `W292 16`, `UP015 8`, `invalid-syntax 7`, `F401 5`, `B007 5`, `I001 3`, `E722 3`, `W293 2`, `F541 1`, `F841 1`, `W291 1`, `F601 1`, `E402 1`, `SIM102 1` |
| `ACTIVE_SUPPORT_SCRIPT` | 13 | `W293 6`, `UP015 3`, `I001 2`, `W291 1`, `W292 1` |
| `LEGACY_COMPONENT` | 0 | none classified in current Python violations |
| `GENERATED_ARTIFACT` | 0 | none classified in current Python violations |
| `UNKNOWN` | 0 | none after file-prefix classification |

Classification basis:
- `CANONICAL_PRODUCTION_CODE`: `desktop_app.py`, `mis_agentes_inteligentes/`, `orquestador_agente.py`.
- `PROTECTED_SDD_CODE`: `scripts/sdd_check.py`, `sdd_contract/`.
- `TEST_INFRASTRUCTURE`: `tests/`, plus root `test_contract.py` and `test_router.py` if present.
- `ACTIVE_SUPPORT_SCRIPT`: `packaging/`, `update_manifest.py`.
- `HISTORICAL_AUDIT_SCRIPT`: root `audit_*.py`, `accidental_complexity.py`, `baseline_confidence.py`, `causality.py`, `coverage_audit.py`, `debug_evaluate.py`, `encoding_forensics.py`, `fix_import.py`, `import_forensics.py`, `legacy_audit.py`, `reconcile.py`, `regression_check.py`.
- **INFERENCE**: A production Ruff gate currently fails partly because historical scripts and tests are included in `ruff check .`; scope separation is required before mass autofix.

## 10. Frontend Validation Evidence

**DIRECT**: `frontend/package.json`:
- no `test` script;
- `build = tsc -b && vite build`;
- `lint = oxlint`;
- `dev = vite`;
- dependencies: `react ^19.2.8`, `react-dom ^19.2.8`;
- dev dependencies: `@types/node ^24.13.3`, `@types/react ^19.2.18`, `@types/react-dom ^19.2.4`, `@vitejs/plugin-react ^6.1.0`, `oxlint ^1.79.0`, `typescript ~6.0.2`, `vite ^8.2.2`.

**DIRECT**: `frontend/package-lock.json` has `lockfileVersion: 3`; oxlint binding engine is `"node": "^20.19.0 || >=22.12.0"`.
- **INFERENCE**: Committed CI's Python-only workflow cannot validate the React UI. Dirty workflow's `node-version: '22'` is potentially too broad unless it resolves to `>=22.12.0`.

### Isolated frontend validation
- **DIRECT**: `npm ci` exited `0`; `added 27 packages, and audited 28 packages in 2s`; `2 high severity vulnerabilities`.
- **DIRECT**: First `npm run lint` failed because `.gitignore` was not copied; Oxlint scanned `node_modules/typescript/lib/typescript.js` and React package files.
- **DIRECT**: After copying `frontend/.gitignore`, `npm run lint` exited `0` with `4 warnings, 0 errors`:
  - `src/components/CodeEditor.tsx:19:7 react(set-state-in-effect)`
  - `src/components/TaskHistory.tsx:27:5 react(set-state-in-effect)`
  - `src/components/WorkspaceTree.tsx:33:15 react(immutability)` — `buildTree` read while initializing
  - `src/components/WorkspaceTree.tsx:42:5 react(set-state-in-effect)`
- **DIRECT**: `npm run build` exited `0` with `vite v8.2.2`, `25 modules transformed`, assets:
  - `dist/index.html` `0.46 kB`
  - `dist/assets/index-D64VDMd1.css` `4.10 kB`
  - `dist/assets/index-BCv_hmMI.js` `208.27 kB`
  - `built in 153ms`.

**Frontend conclusion**
- **DIRECT**: Frontend lint, typecheck via `tsc -b`, and Vite build are runnable locally in a clean install.
- **DIRECT**: Committed CI does not execute any of them.
- **DIRECT**: No frontend test runner exists in `package.json`.
- **INFERENCE**: Browser/pywebview rendering behavior is not validated by CI.

## 11. Packaging, Docker, and Runtime Evidence

**DIRECT**: Dirty `packaging/manifest.json` includes `sdd_contract` and `frontend/dist` in `app_directories`; HEAD manifest included `mis_agentes_inteligentes` and `frontend/dist` only.

**DIRECT**: `packaging/build_package.py`:
- uses relative paths `../dist/CodeAgent`;
- downloads `https://www.python.org/ftp/python/3.11.9/python-3.11.9-embed-amd64.zip`;
- configures `python311._pth`;
- installs pip packages;
- copies `app_directories` with `shutil.copytree`;
- creates `launch_codeagent.bat`;
- does not run npm install/build;
- does not explicitly validate `frontend/dist` freshness or existence before copy.

**DIRECT**: Dirty `Dockerfile`:
- has `FROM node:22 AS frontend-build`;
- runs `npm ci`, copies `frontend/`, runs `npm run build`;
- Python stage copies `desktop_app.py`, `mis_agentes_inteligentes/`, `sdd_contract/`, and `COPY --from=frontend-build /frontend/dist/ ./frontend/dist/`;
- entrypoint is `python3 localcode_server.py`.

**DIRECT**: HEAD `Dockerfile`:
- had no React build stage;
- copied `desktop_app.py Lanzar_CodeAgent_Desktop.bat ./`;
- copied `tests/`;
- did not copy `sdd_contract/` or `frontend/dist/`.

**DIRECT**: The existing repository audit `audits/REPOSITORY_SDD_REVIEW_2026-11-28.md` states `Lanzar_CodeAgent_Desktop.bat` is absent.
**DIRECT**: `mis_agentes_inteligentes/localcode_server.py` references `frontend/dist/index.html` at lines `211`, `212`, `235`, `243`, and `924`.
**DIRECT**: `docker-compose.yml` builds `.` with `Dockerfile`, publishes `8501` and `8000`, mounts session/DB paths, and sets `network_mode: "host"`.

**INFERENCE**: The committed Dockerfile is stale relative to the canonical React UI and may fail on a clean checkout because it references an obsolete batch file. Dirty Dockerfile fixes the concept but was not CI-validated.

## 12. Risk Assessment

| Risk | Evidence | Severity | Status |
|---|---|---|---|
| CI red at HEAD | run `34670282697` failed at Ruff | HIGH | Confirmed |
| No frontend validation in committed CI | no Node/npm steps at HEAD | HIGH | Confirmed |
| SDD never runs in CI | Ruff failure skips SDD steps | HIGH | Confirmed |
| Python tests never run in CI | Ruff failure skips test step | HIGH | Confirmed |
| Docker build never runs in CI | Ruff failure skips `docker-build` | MEDIUM | Confirmed |
| Runner mismatch | unittest `223` vs pytest `234` | MEDIUM | Confirmed |
| Python version mismatch | local `3.14.6`, CI `3.11`; `F821` annotations may differ | MEDIUM | Confirmed / INFERENCE for impact |
| Ruff version drift | local `0.16.2`, CI installed `0.16.7`, unpinned | MEDIUM | Confirmed |
| Stale packaged frontend | packaging copies `frontend/dist` without build/freshness check | MEDIUM | Confirmed |
| Obsolete Dockerfile input | HEAD copies `Lanzar_CodeAgent_Desktop.bat` | HIGH | Confirmed source, INFERENCE build impact |
| Desktop runtime unvalidated | pywebview/GUI and local backend not exercised in CI | MEDIUM | INFERENCE |
| Dependency security gate absent | `npm ci` reported `2 high severity vulnerabilities` | LOW/MEDIUM | Confirmed observation |

## 13. Canonical CI Boundary

**Must be validated by CI**
- `frontend/package-lock.json` install integrity via `npm ci`.
- `frontend` lint via `npm run lint`.
- `frontend` typecheck and Vite build via `npm run build`, which runs `tsc -b && vite build`.
- Presence of `frontend/dist/index.html` after build.
- Python dependency install from `mis_agentes_inteligentes/requirements.txt`.
- Ruff against a deliberately scoped, documented set of paths.
- SDD consistency and adversarial checks.
- Python tests using the intentionally canonical runner.
- Docker build from a clean checkout using the committed `Dockerfile`.
- Windows packaging inputs if they are release artifacts.

**Must not be treated as canonical CI validation**
- Historical root audit scripts (`audit_*.py`, `accidental_complexity.py`, `legacy_audit.py`, etc.).
- Generated graph artifacts under `graphify-out/`.
- Uncommitted local workflow edits.
- A stale checked-in `frontend/dist`.
- Local Windows-only tool results as proof of Linux CI behavior.
- SDD PASS as proof of frontend correctness.

**Protected and must not be casually changed**
- `scripts/sdd_check.py`
- `sdd_contract/`
- `specs/traceability.md`
- `desktop_app.py`
- `mis_agentes_inteligentes/` production modules
- `tests/` without explicit test-owner authorization
- `.github/workflows/ci.yml` without G3.8 authorization

## 14. Realistic Remediation Plan for G3.8

No implementation is authorized in G3.7. Recommended order:

1. **Establish baseline**
   - Use a clean clone at `main` / `0e40f6e`.
   - Confirm `git status` is clean.
   - Pin Python to a supported `3.11.x`.
   - Pin Ruff to a specific reviewed version.
   - Pin pytest if pytest becomes canonical.
   - Require Node `>=22.12.0`, not an unbounded `'22'`.

2. **Decide runner policy explicitly**
   - Option A canonical pytest: validates `234` tests including `tests/test_cognitive_directives.py` and `tests/test_database_path.py`.
   - Option B canonical unittest: validates `223` tests and intentionally skips 11 pytest-only tests.
   - Do not silently switch runners; document the decision.

3. **Separate Ruff scope by responsibility**
   - Treat production, tests, SDD, active support, and historical audit scripts separately.
   - Fix real correctness findings first (`invalid-syntax`, `F821`, `F601`, bare `except` where intentional).
   - Quarantine or explicitly exclude historical scripts from canonical lint only if ownership confirms they are non-production.
   - Do not mass-apply `ruff --fix` to protected SDD or production code without review.

4. **Reorder CI gates**
   - Checkout.
   - Set up Python and Node.
   - `npm ci`.
   - Frontend lint/build.
   - Python dependency install.
   - Ruff scoped gate.
   - SDD checks.
   - Python tests.
   - Docker build.
   - Only then allow deploy/release jobs.

5. **Repair packaging inputs**
   - Remove or replace obsolete `Lanzar_CodeAgent_Desktop.bat` reference in HEAD Dockerfile.
   - Ensure Docker builds frontend assets from source on a clean checkout.
   - Fail explicitly if `frontend/dist/index.html` is absent after build.
   - Decide whether `frontend/dist` should be committed; CI should not depend on stale committed output.

6. **Add enforcement**
   - Require the updated workflow as a branch-protection status check.
   - Block merges when Ruff, frontend, SDD, tests, or Docker fail.
   - Record artifact hashes or build metadata for release traceability.

7. **Post-fix verification**
   - Clean clone at the remediation commit.
   - `npm ci && npm run lint && npm run build`.
   - `ruff check .` with documented scope.
   - `python scripts/sdd_check.py`.
   - `python scripts/sdd_check.py --test-adversarial`.
   - Canonical Python test command with expected count.
   - Docker build from clean checkout.
   - Confirm CI reports green and all jobs execute rather than skip.

## 15. Limitations

- **DIRECT**: CI has no run for `738dda8` or `5fb9a18`; exact G3.6/G3.6.1 intermediate commits could not be tested remotely.
- **DIRECT**: Docker daemon was unavailable locally.
- **DIRECT**: Desktop/pywebview runtime smoke test was not executed.
- **DIRECT**: Local Python is `3.14.6`, not CI Python `3.11`; annotation behavior may differ.
- **DIRECT**: Local Ruff is `0.16.2`, CI Ruff was `0.16.7`; rule behavior is not guaranteed identical.
- **DIRECT**: Worktree has 83 pre-existing dirty entries; dirty-worktree results are not equivalent to a clean checkout.
- **INFERENCE**: Packaging and Docker conclusions are source-based where execution was unavailable.

## 16. Final Decision

**CI RECOVERY REQUIRED**

Rationale:
- HEAD CI is red and has been continuously failing since `2026-08-29T03:11:01Z`.
- Current failure is deterministic Ruff debt, not a new G3.6 regression.
- Ruff failure prevents SDD, tests, and Docker from running.
- Committed CI does not validate the canonical React + TypeScript + Vite frontend.
- Committed Dockerfile is stale relative to the canonical UI and protected SDD boundary.
- Python test coverage is runner-dependent and currently split between `223` unittest-discovered tests and `234` pytest-collected tests.

## 17. Final Response

CHANGES MADE:
- Created `G3_7_CICD_INTEGRITY_VALIDATION_AUDIT.md` only.

FILES MODIFIED:
- `G3_7_CICD_INTEGRITY_VALIDATION_AUDIT.md` (new audit report).

FILES CREATED:
- `G3_7_CICD_INTEGRITY_VALIDATION_AUDIT.md`.

FILES DELETED:
- None.

TESTS / CHECKS PERFORMED:
- Reviewed 164 GitHub Actions runs and current HEAD run logs/jobs.
- Compared workflows at HEAD and dirty worktree.
- Reproduced Ruff on HEAD and dirty snapshots.
- Compared unittest and pytest collection/execution.
- Ran SDD consistency and adversarial checks on dirty tree and HEAD extract.
- Ran clean-install frontend `npm ci`, `npm run lint`, and `npm run build`.
- Analyzed packaging, Dockerfile, docker-compose, and runtime frontend references.

RESULT:
- CI RECOVERY REQUIRED.

REMAINING RISKS / OPEN ITEMS:
- No Git commit or push was performed.
- No G3.8 remediation was implemented.
- Docker build and Desktop GUI runtime remain unexecuted.
- Runner policy, Ruff scope, pinned versions, and Dockerfile cleanup require authorization.

NEXT ACTION:
- Await authorization for G3.8 remediation.

DECISION:
- CI RECOVERY REQUIRED.

STOP.
