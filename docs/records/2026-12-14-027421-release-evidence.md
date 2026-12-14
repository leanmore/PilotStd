# 0.274.21 release evidence (2026-12-14)

## 1. Release identity

- Version: `0.274.21` (VERSION / `pilotstd/__init__.py` / CHANGELOG top aligned)
- Tag: `v0.274.21` → commit `60c1f58e` (main merge of PR #215)
- PRs: #214 (batch 0.274.21), #215 (test-only full-tier alignment)
- Main CI: run `49289727864`, conclusion `success`
- Release: <https://github.com/leanmore/PilotStd/releases/tag/v0.274.21>
  - asset: `PilotStd-v0.274.21-win64.zip` (217,204,221 bytes)
- Image: `ghcr.io/leanmore/pilotstd:v0.274.21`, digest
  `sha256:1fb0760cf4edb86ef79c9aa3fb1bedf4c0849cacee2ea9bd1cd7f37fea0186e4`
  (also tagged `latest` and `60c1f58ef66ec619fa9e5295521773e43f13ee29`)

## 2. CI history for this version

- Run `49284746443` (first main run of merge `111b35de`) failed `test-backend`:
  four full-tier tests still assumed pre-0.274.21 audit/retention behavior.
- PR #215 changed only tests:
  - `test_file_index_full`: fix `write_audit` before DELETE
  - `test_remaining_batch1_logs`: fix audit success so DELETE failure warning still tested
  - `test_scheduler_extra`: unset CI `STANDARD_ROOT` to isolate legacy retention group
- Re-run `49289727864` after merging `60c1f58e`: all jobs success, including
  version/tag, docker push, Windows exe build and Release asset upload.
- No new version number was created for the test-only fix.

## 3. Local verification

- PR #214 targeted Python suites: 136 passed.
- PR #215 affected test files: 104 passed.
- Frontend full suite: 1478 passed; TaskView tests 12 passed; type-check, lint and build passed;
  G-054 GUI coverage ratchet passed (TaskView 80.88%, useTaskRun 88.88%).
- Main full backend job passed in run `49289727864`.

## 4. Deployment status

Not deployed by the agent. Production `/api/health` at review time:
`version=08fc9c7b40508410752415695bb000d270bbe9c9` (0.274.19), `schema_version=91`.
Post-deploy data actions (root dirs, root relocation, attachment backfill, backup drill,
0-byte retire verification) are pending user deployment and are listed in
`docs/ops/2026-12-14-027421-deploy-and-data-actions.md`.

## 5. Pre-deployment production baseline (read-only, 2026-12-14 21:19 +08)

- `/api/health`: `08fc9c7b40508410752415695bb000d270bbe9c9`, schema `91`.
- `/api/monitor/data-reconcile/preview`: `drift_total=0`, severity `ok`;
  `file_index_missing_on_disk` checked 1127 / drift 0; `doc_index_missing_on_disk` checked 1392 /
  drift 0; `duplicate_sha256` checked 2519 / drift 0; `disk_orphan_unregistered` checked 2519 /
  drift 0.
- Root library registrations: `file_index` 27 + `doc_index` 873 = 900 (all 900 root files
  registered; mapping is safe).
- `announcements` 952 rows; `attachment_url` currently filled 0; expected attachment backfill
  total from user task is 612, distribution will be read from the deployed op dry-run.
