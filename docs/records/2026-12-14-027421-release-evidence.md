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

Deployed by the user on 2026-12-14 21:31 +08. Agent did not deploy or restart containers.
Post-deploy read-only `/api/health` returned
`version=60c1f58ef66ec619fa9e5295521773e43f13ee29` (0.274.21), `schema_version=91`.
The data actions in `docs/ops/2026-12-14-027421-deploy-and-data-actions.md` were then
executed through admin maintenance ops; results are in section 6.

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

## 6. Production data actions (2026-12-14 21:31-21:36 +08)

### 6.1 `root_dirs_init`

- dry-run: `planned_updates=3`; missing `/standards/工程资料`, `/standards/工程资料/图纸`,
  `/standards/参考资料`.
- apply: `applied_rows=3`, audit id `16167` (`ROOT_DIRS_INIT`), created those three directories.

### 6.2 `root_relocation`

- dry-run: plan_hash `074fedc6da63a38d0b3276678f8edee0020af79b7c0107eb66bee8ee32a5ee04`;
  counts `relocatable=900`, `skipped_by_rule=0`, `undecidable=0`, `conflict=0`,
  `dup_at_target=0`; `items_count=900`, `items_truncated=false`.
- Independent 900-name rule check (production listing): 工程资料 813 / 工程资料/图纸 41 /
  参考资料 28 / 征求意见稿 11 / 标准图集 3 / 吊车性能 3 / `_quarantine/retention` 1
  (899 move + 1 retire). Note: the generic API response model strips the op-specific
  per-item fields, so the 900 destinations were confirmed by this independent mapping
  check plus the API counts/plan hash.
- apply: `applied_rows=900`, audit id `16171` (`ROOT_RELOCATION_APPLY`), backup
  `/app/data/backups/pilotstd_maintenance_root_relocation_20261214_213215.bak`.
- post-state: root direct files 0; active root index rows 0 in both `file_index` and
  `doc_index`; 0-byte file at
  `_quarantine/retention/20261214/NB 47065.1-2018 容器支座 第1部分`; its `doc_index` row
  `status=missing`, `missing_at=2026-12-14T21:32:31+08:00`; `file_index` 1127 rows,
  `doc_index` 1392 rows (1391 active).
- reconcile: `drift_total=0`, `disk_orphan_unregistered` checked 2518 / drift 0,
  `doc_index_missing_on_disk` checked 1391 / drift 0, `duplicate_sha256` checked 2518 / drift 0.

### 6.3 `attachment_url_backfill`

- deployed op dry-run: plan_hash `b35581656001cfdc901b40dbd8e7aedd3b25f2093c989294b48ad23486004f8e`;
  counts `total=411`, `matched=401`, `unmatched=10`, `ambiguous=0`, `planned_updates=401`.
- apply: `applied_rows=401`, audit id `16185` (`ATTACHMENT_URL_BACKFILL`), backup
  `/app/data/backups/pilotstd_maintenance_attachment_url_backfill_20261214_213508.bak`,
  export `/app/data/backfills/attachment_url_20261214_133510.json`
  (NAS: `\\SA6400\docker\Pilotstd\data\backfills\attachment_url_20261214_133510.json`, 66,711 bytes).
- after apply: `announcements.attachment_url` filled 401; op re-plan `matched=0`,
  `unmatched=411`, `ambiguous=0`.
- 612-file review (read-only NAS + production query): 1503 files = 891 HTML (excluded) +
  612 non-HTML. The 612 are 411 supported suffixes + 201 `.bin`. Exact `announce_no` + filename
  matching gives **401 matched / 211 unmatched / 0 ambiguous**; all 201 `.bin` are unmatched
  (historical filename form `YYYY年第N号_总第M号` vs DB `YYYY年第N号(总第M号)`). A normalization
  attempt would make 175 ambiguous, so no guess was applied. The deployed op's supported-suffix
  plan (411) is a subset; the 211 unmatched remain blank.

### 6.4 Backup drill

- `POST /api/maintenance/backup-drill/run`: `ok=true`, `reason=ok`, `integrity_check=ok`,
  backup `/app/data/backups/pilotstd_maintenance_attachment_url_backfill_20261214_213508.bak`,
  table_count 56; samples `file_index` 5 sampled / 0 invalid, `notification_log` 5 / 0 invalid;
  audit id `16189` (`BACKUP_DRILL_RUN`, ok=true).
- final health: `60c1f58e...`, schema 91; reconcile `drift_total=0`.

### 6.5 Not run in this window

- Production restore apply was not executed (destructive by nature); restore entry was covered
  by automated tests/API tests in the 0.274.21 release.
- P2-25 retention groups were not manually forced; the scheduler owns their periodic execution.
