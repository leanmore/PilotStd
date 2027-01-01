<script setup lang="ts">
/**
 * ArchivePdfBackfillCard — 运行与维护 → 维护操作：历史 PDF 回填（GOV-06）Web 控制/监控。
 *
 * 状态/轮询/确认/动作逻辑在 `useArchivePdfBackfill`（拆出以守 G-010）；本组件只做展示与绑定。
 * 后端契约见 `docker/api/archive_pdf_backfill.py`：全部 admin + CSRF；start 需二次确认；
 * 响应不含路径/items/PDF 正文，本组件只展示白名单计数与状态，不拼接任何服务端路径。
 */
defineOptions({ name: 'ArchivePdfBackfillCard' })

import { useI18n } from 'vue-i18n'
import Tag from 'primevue/tag'
import AppButton from '@/components/ui/AppButton.vue'
import AppCard from '@/components/ui/AppCard.vue'
import AppLoading from '@/components/ui/AppLoading.vue'
import { useArchivePdfBackfill } from '@/composables/useArchivePdfBackfill'
import type { RouteTag } from '@/types/route-tag'

const props = withDefaults(defineProps<{ routeTag?: RouteTag }>(), { routeTag: '/monitor/tasks' })
const { t } = useI18n()
const {
  status, loading, loadFailed, refreshing, errorText, confirmingStart, dryRunSummary, dryRunning,
  starting, stopping, running, runLabel, runSeverity, runErrorKey, resumeHint, coverageSummary,
  coverageDetail, stateSummary, reportSummary, formatTime, loadStatus, runDryRun, askStart,
  cancelStart, startBackfill, requestStop,
} = useArchivePdfBackfill(() => props.routeTag)
</script>

<template>
  <AppCard class="backfill-card" data-test="backfill-card">
    <template #title>{{ t('monitor_tasks.backfill.title') }}</template>
    <template #subtitle>{{ t('monitor_tasks.backfill.subtitle') }}</template>
    <template #content>
      <AppLoading v-if="loading && !status" size="s" :label="t('monitor_tasks.backfill.loading')" />
      <p v-else-if="loadFailed && !status" class="backfill-error" data-test="backfill-load-failed">
        {{ t('monitor_tasks.backfill.load_failed') }}
      </p>
      <template v-else-if="status">
        <div class="backfill-grid">
          <div class="backfill-block">
            <span class="backfill-label">{{ t('monitor_tasks.backfill.coverage_title') }}</span>
            <span class="backfill-value" data-test="backfill-coverage">{{ coverageSummary }}</span>
            <span v-if="coverageDetail" class="backfill-hint" data-test="backfill-coverage-detail">{{ coverageDetail }}</span>
          </div>
          <div class="backfill-block">
            <span class="backfill-label">{{ t('monitor_tasks.backfill.run_status_title') }}</span>
            <div class="backfill-status-row">
              <span data-test="backfill-run-status"><Tag :severity="runSeverity" :value="runLabel" /></span>
              <span v-if="status.run.run_id" class="backfill-hint" data-test="backfill-run-id">
                {{ t('monitor_tasks.backfill.run_id', { id: status.run.run_id }) }}
              </span>
            </div>
            <span v-if="status.run.stop_requested" class="backfill-hint" data-test="backfill-stop-requested">
              {{ t('monitor_tasks.backfill.stop_requested') }}
            </span>
          </div>
        </div>

        <dl class="backfill-meta">
          <div class="backfill-meta__row">
            <dt>{{ t('monitor_tasks.backfill.started_at') }}</dt>
            <dd data-test="backfill-started-at">{{ formatTime(status.run.started_at) }}</dd>
          </div>
          <div v-if="status.run.finished_at" class="backfill-meta__row">
            <dt>{{ t('monitor_tasks.backfill.finished_at') }}</dt>
            <dd data-test="backfill-finished-at">{{ formatTime(status.run.finished_at) }}</dd>
          </div>
          <div class="backfill-meta__row">
            <dt>{{ t('monitor_tasks.backfill.state_title') }}</dt>
            <dd data-test="backfill-state-summary">{{ stateSummary }}</dd>
          </div>
          <div class="backfill-meta__row">
            <dt>{{ t('monitor_tasks.backfill.report_title') }}</dt>
            <dd data-test="backfill-report-summary">{{ reportSummary }}</dd>
          </div>
        </dl>

        <p v-if="status.run.error_code" class="backfill-error" data-test="backfill-run-error">
          {{ t('monitor_tasks.backfill.run_error', { reason: t(runErrorKey) }) }}
        </p>
        <p v-if="resumeHint" class="backfill-hint" data-test="backfill-resume-hint">{{ resumeHint }}</p>

        <div class="backfill-actions">
          <AppButton
            data-test="backfill-dry-run"
            size="s"
            type="secondary"
            :label="t('monitor_tasks.backfill.dry_run')"
            :loading="dryRunning"
            :disabled="running || starting || stopping || dryRunning"
            @click="runDryRun"
          />
          <AppButton
            data-test="backfill-start"
            size="s"
            type="danger"
            :label="t('monitor_tasks.backfill.start')"
            :loading="starting"
            :disabled="running || starting || dryRunning || stopping"
            @click="askStart"
          />
          <AppButton
            v-if="running"
            data-test="backfill-stop"
            size="s"
            type="danger"
            outlined
            :label="t('monitor_tasks.backfill.stop')"
            :loading="stopping"
            :disabled="stopping"
            @click="requestStop"
          />
          <AppButton
            data-test="backfill-refresh"
            size="s"
            type="secondary"
            outlined
            :label="t('monitor_tasks.backfill.refresh')"
            :loading="refreshing"
            :disabled="refreshing"
            @click="loadStatus(false)"
          />
        </div>

        <div v-if="confirmingStart" class="backfill-confirm" data-test="backfill-confirm">
          <h4 class="backfill-confirm__title">{{ t('monitor_tasks.backfill.start_confirm_title') }}</h4>
          <div class="backfill-confirm__text" data-test="backfill-confirm-text">{{ t('monitor_tasks.backfill.start_confirm') }}</div>
          <div class="backfill-actions">
            <AppButton
              data-test="backfill-confirm-start"
              size="s"
              type="danger"
              :label="t('monitor_tasks.backfill.confirm_start')"
              :loading="starting"
              :disabled="starting"
              @click="startBackfill"
            />
            <AppButton
              data-test="backfill-cancel-start"
              size="s"
              type="secondary"
              outlined
              :label="t('common.cancel')"
              :disabled="starting"
              @click="cancelStart"
            />
          </div>
        </div>

        <p v-if="dryRunSummary" class="backfill-result" data-test="backfill-dry-run-result">{{ dryRunSummary }}</p>
        <p v-if="errorText" class="backfill-error" data-test="backfill-error">{{ errorText }}</p>
      </template>
    </template>
  </AppCard>
</template>

<style scoped>
.backfill-card {
  margin-top: var(--space-12);
}
.backfill-grid {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-20);
  margin-bottom: var(--space-12);
}
.backfill-block {
  flex: 1;
}
.backfill-label {
  display: block;
  font-size: var(--font-size-11);
  color: var(--text-dim);
  text-transform: uppercase;
}
.backfill-value {
  display: block;
  margin-top: var(--space-4);
  font-size: var(--font-size-14);
  font-weight: var(--font-weight-semibold);
  color: var(--text-heading);
}
.backfill-hint {
  display: block;
  margin-top: var(--space-4);
  font-size: var(--font-size-12);
  color: var(--text-secondary);
}
.backfill-status-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-8);
  margin-top: var(--space-4);
}
.backfill-meta {
  margin-top: var(--space-8);
  margin-bottom: var(--space-8);
  border-top: 1px solid var(--border);
}
.backfill-meta__row {
  display: flex;
  gap: var(--space-12);
  padding: var(--space-6) 0;
  border-bottom: 1px solid var(--border-light);
  font-size: var(--font-size-12);
}
.backfill-meta__row dt {
  flex: 0 0 auto;
  color: var(--text-dim);
}
.backfill-meta__row dd {
  margin-left: var(--space-8);
  color: var(--text);
}
.backfill-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-8);
  margin-top: var(--space-12);
}
.backfill-confirm {
  margin-top: var(--space-12);
  padding: var(--space-10) var(--space-12);
  border: 1px solid var(--border);
  border-radius: var(--ds-radius-sm);
}
.backfill-confirm__title {
  margin-bottom: var(--space-4);
  font-size: var(--font-size-14);
  font-weight: var(--font-weight-semibold);
  color: var(--text-heading);
}
.backfill-confirm__text {
  font-size: var(--font-size-12);
  color: var(--text-secondary);
}
.backfill-result {
  margin-top: var(--space-10);
  font-size: var(--font-size-12);
  color: var(--success);
}
.backfill-error {
  margin-top: var(--space-8);
  font-size: var(--font-size-12);
  color: var(--danger);
}
</style>
