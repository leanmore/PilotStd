<script setup lang="ts">
defineOptions({ name: 'NotificationLogsView' })
// T-41 前端子批：script 逻辑已抽到 `@/composables/useNotificationLogs`（见该文件头部说明）。
// 这里只做「装配 + 解构」：**只解构模板实际用到的名字**（其余留在 composable 内部，TS 不再报未使用）。
import { useI18n } from 'vue-i18n'
import { useNotificationLogs } from '@/composables/useNotificationLogs'
import AppButton from '@/components/ui/AppButton.vue'
import AppCalendar from '@/components/AppCalendar.vue'
import AppDialog from '@/components/ui/AppDialog.vue'
import AppInput from '@/components/ui/AppInput.vue'
import AppSelect from '@/components/ui/AppSelect.vue'
import AppTable from '@/components/ui/AppTable.vue'
import Column from 'primevue/column'
import PageContainer from '@/components/ui/PageContainer.vue'

const { t } = useI18n()
const {
  logs,
  total,
  page,
  loading,
  errMsg,
  tableHeight,
  onResizeStart,
  filterChannel,
  filterStatus,
  filterStartDate,
  filterEndDate,
  detailVisible,
  detailItem,
  failedItems,
  failedTotal,
  failedPage,
  failedPageSize,
  failedLoaded,
  failedError,
  loadFailedItems,
  errorTypeLabel,
  cleanupVisible,
  cleanupDays,
  cleanupLoading,
  cleanupResult,
  doCleanup,
  channelOptions,
  statusOptions,
  channelLabel,
  statusSeverity,
  statusLabel,
  eventLabel,
  bodySummary,
  bodyFullText,
  loadLogs,
  onSearch,
  onReset,
  onPageChange,
  showDetail,
  rowClass,
  totalPages,
  pages,
} = useNotificationLogs()
</script>

<template>
  <PageContainer class="notification-logs-view" :max-width="1100" :title="t('notification.logs.title')">

    <!-- 筛选区 -->
    <div class="card section">
      <div class="card-header">{{ t('notification.logs.filter_title') }}</div>
      <div class="filter-row">
        <div class="filter-item">
          <label>{{ t('notification.logs.field.channel') }}</label>
          <AppSelect v-model="filterChannel" :options="channelOptions" optionLabel="label" optionValue="value" />
        </div>
        <div class="filter-item">
          <label>{{ t('notification.logs.field.status') }}</label>
          <AppSelect v-model="filterStatus" :options="statusOptions" optionLabel="label" optionValue="value" />
        </div>
        <div class="filter-item">
          <label>{{ t('notification.logs.start_date') }}</label>
          <AppCalendar v-model="filterStartDate" dateFormat="yy-mm-dd" showIcon />
        </div>
        <div class="filter-item">
          <label>{{ t('notification.logs.end_date') }}</label>
          <AppCalendar v-model="filterEndDate" dateFormat="yy-mm-dd" showIcon />
        </div>
        <div class="filter-actions">
<AppButton
            icon="pi pi-search"
            :label="t('notification.logs.search')"
            @click="onSearch"
            size="s"
            type="secondary"
          />
<AppButton
            icon="pi pi-refresh"
            :label="t('notification.logs.reset')"
            @click="onReset"
            size="s"
            type="secondary"
          />
        </div>
      </div>
    </div>

    <!-- 日志列表 -->
    <div class="card section">
      <div class="card-header">
        <span>{{ t('notification.logs.list_title') }}</span>
        <div style="display:flex;gap:var(--space-8)">
          <AppButton
        icon="pi pi-trash"
        :label="t('notification.logs.cleanup')"
        size="s"
        type="danger"
        outlined
        @click="cleanupVisible = true"
      />
          <AppButton icon="pi pi-refresh" size="s" type="secondary" :loading="loading" @click="loadLogs" />
        </div>
      </div>
      <Message v-if="errMsg" severity="error" :closable="false">{{ errMsg }}</Message>

      <div class="table-meta">
        <span>{{ t('notification.logs.total', { n: total }) }}</span>
        <span v-if="total > 0">{{ t('notification.logs.page', { page, pages: totalPages() }) }}</span>
      </div>

      <div class="resizable-table" :style="{ height: tableHeight + 'px' }">
        <div class="table-scroll">
          <AppTable
            v-if="logs.length"
            :value="logs"
            dataKey="id"
            size="small"
            :row-class="rowClass"
            table-class="log-table"
          >
            <Column :header="t('notification.logs.field.time')">
              <template #body="{ data }">{{ data.sent_at?.replace('T', ' ').substring(0, 16) }}</template>
            </Column>
            <Column :header="t('notification.logs.field.channel')">
              <template #body="{ data }">{{ channelLabel(data.channel) }}</template>
            </Column>
            <Column :header="t('notification.logs.field.event')">
              <template #body="{ data }">{{ eventLabel(data.event_type) }}</template>
            </Column>
            <Column :header="t('notification.logs.field.status')">
              <template #body="{ data }">
                <Tag :severity="statusSeverity(data.status)" :value="statusLabel(data.status)" />
              </template>
            </Column>
            <Column :header="t('notification.logs.field.title')" class="title-cell">
              <template #body="{ data }"><span class="title-cell">{{ data.title }}</span></template>
            </Column>
            <Column :header="t('notification.logs.column.summary')" class="summary-cell">
              <template #body="{ data }">
                <span
                  v-if="bodySummary(data.body)"
                  class="summary-cell"
                  :title="bodyFullText(data.body)"
                >{{ bodySummary(data.body) }}</span>
                <span v-else class="summary-empty">{{ t('notification.logs.column.empty') }}</span>
              </template>
            </Column>
            <Column :header="t('notification.logs.field.action')">
              <template #body="{ data }">
                <AppButton :label="t('notification.logs.view')" size="s" type="secondary" text @click="showDetail(data)" />
              </template>
            </Column>
          </AppTable>
          <p v-else-if="!loading" class="empty">{{ t('notification.logs.empty') }}</p>
        </div>
        <div class="resize-handle" @mousedown="onResizeStart" :title="t('notification.logs.resize_title')" />
      </div>

      <div class="pagination" v-if="totalPages() > 1">
        <AppButton
          icon="pi pi-angle-left"
          :disabled="page <= 1"
          @click="onPageChange(page - 1)"
          size="s"
          type="ghost"
        />
        <AppButton
          v-for="p in pages()"
          :key="p"
          :label="String(p)"
          @click="onPageChange(p)"
          size="s"
          :type="p === page ? 'primary' : 'secondary'"
        />
        <AppButton
          icon="pi pi-angle-right"
          :disabled="page >= totalPages()"
          @click="onPageChange(page + 1)"
          size="s"
          type="ghost"
        />
      </div>
    </div>

    <AppDialog v-model:visible="detailVisible" :header="t('notification.logs.detail_title')" :style="{ width: 'min(500px, 92vw)' }" modal>
      <div v-if="detailItem" class="detail">
        <div class="detail-row"><span>{{ t('notification.logs.field.time') }}</span><span>{{ detailItem.sent_at }}</span></div>
        <div class="detail-row"><span>{{ t('notification.logs.field.channel') }}</span><span>{{ channelLabel(detailItem.channel) }}</span></div>
        <div class="detail-row"><span>{{ t('notification.logs.field.event') }}</span><span>{{ eventLabel(detailItem.event_type) }}</span></div>
        <div class="detail-row"><span>{{ t('notification.logs.field.status') }}</span><Tag :severity="statusSeverity(detailItem.status)" :value="statusLabel(detailItem.status)" /></div>
        <div class="detail-row"><span>{{ t('notification.logs.field.title') }}</span><span>{{ detailItem.title }}</span></div>
        <div class="detail-body"><span>{{ t('notification.logs.field.body') }}</span><pre>{{ detailItem.body }}</pre></div>
        <div v-if="detailItem.error_msg" class="detail-row"><span>{{ t('notification.logs.field.error') }}</span><span class="err">{{ detailItem.error_msg }}</span></div>
        <div v-if="detailItem.reason_code" class="detail-row"><span>{{ t('notification.logs.field.reason') }}</span><span>{{ t('monitor_tasks.run_reason.' + detailItem.reason_code) }}</span></div>

        <!-- P3：失败明细（**按需加载 + 自身分页 + 服务端已脱敏**；文案键与通知配置页共用 notification.config 命名空间） -->
        <div v-if="detailItem.failed_count > 0" class="failed-items">
          <AppButton
            :label="t('notification.config.failed_items.open')"
            size="s"
            type="secondary"
            text
            @click="loadFailedItems(1)"
          />
          <p v-if="failedError" class="err" style="margin:var(--space-6) 0 0">{{ t('notification.config.failed_items.load_failed') }}</p>
          <div v-else-if="failedLoaded" style="margin-top:var(--space-6)">
            <p style="font-size:var(--font-size-12);color:var(--text-dim);margin:0 0 var(--space-6)">
              {{ t('notification.config.failed_items.title') }} · {{ t('notification.config.failed_items.total', { total: failedTotal }) }}
            </p>
            <AppTable v-if="failedItems.length" :value="failedItems" size="small" table-class="failed-table">
              <Column :header="t('notification.config.failed_items.col_number')" field="standard_number" />
              <Column :header="t('notification.config.failed_items.col_name')" field="standard_name" />
              <!-- 技术枚举**必须翻译**后展示；未知取值回退 unknown 文案（不暴露原始码） -->
              <Column :header="t('notification.config.failed_items.col_type')">
                <template #body="{ data }">{{ errorTypeLabel(data.error_type) }}</template>
              </Column>
              <Column :header="t('notification.config.failed_items.col_message')">
                <template #body="{ data }"><span class="err">{{ data.error_message }}</span></template>
              </Column>
            </AppTable>
            <p v-else style="font-size:var(--font-size-12);color:var(--text-dim)">{{ t('notification.config.failed_items.empty') }}</p>
            <div v-if="failedTotal > failedPageSize" style="display:flex;gap:var(--space-8);align-items:center;margin-top:var(--space-6)">
              <AppButton
                label="‹"
                :disabled="failedPage <= 1"
                @click="loadFailedItems(failedPage - 1)"
                size="s"
                type="ghost"
              />
              <span style="font-size:var(--font-size-12);color:var(--text-dim)">{{ failedPage }}</span>
              <AppButton
                label="›"
                :disabled="failedPage * failedPageSize >= failedTotal"
                @click="loadFailedItems(failedPage + 1)"
                size="s"
                type="ghost"
              />
            </div>
          </div>
        </div>
      </div>
    </AppDialog>

    <!-- 清理日志确认弹窗 -->
    <AppDialog v-model:visible="cleanupVisible" :header="t('notification.logs.cleanup_title')" :style="{ width: 'min(420px, 92vw)' }" modal>
      <div>
        <p style="margin:0 0 var(--space-12);color:var(--text-dim)">{{ t('notification.logs.cleanup_hint') }}</p>
        <div style="display:flex;align-items:center;gap:var(--space-8)">
          <label>{{ t('notification.logs.cleanup_keep') }}</label>
          <AppInput
            v-model="cleanupDays"
            type="number"
            :min="1"
            :max="365"
            size="s"
            style="width:80px;text-align:center"
          />
          <label>{{ t('notification.logs.cleanup_days') }}</label>
        </div>
        <p v-if="cleanupResult" style="margin-top:var(--space-12);font-size:var(--font-size-12);color:var(--primary)">{{ cleanupResult }}</p>
      </div>
      <template #footer>
        <AppButton :label="t('common.cancel')" size="s" type="ghost" @click="cleanupVisible = false" />
        <AppButton
        :label="t('notification.logs.cleanup_confirm')"
        size="s"
        type="danger"
        :loading="cleanupLoading"
        @click="doCleanup"
      />
      </template>
    </AppDialog>
  </PageContainer>
</template>

<style scoped>
.section { margin-bottom: var(--space-16); }

/* 筛选区 */
.filter-row { display: flex; flex-wrap: wrap; gap: var(--space-14); align-items: flex-end; }
.filter-item { display: flex; flex-direction: column; gap: var(--space-6); min-width: 140px; flex: 1; }
.filter-item label { font-size: var(--font-size-12); font-weight: var(--font-weight-medium); color: var(--text-secondary); }
.filter-actions { display: flex; gap: var(--space-8); align-items: flex-end; padding-bottom: var(--space-1); }

/* 可调整高度的表格容器 */
.resizable-table {
  position: relative;
  /* TODO: [Design Debt] A-52 — 400px 无精确令牌，暂不替换，待定令牌后统一处理 */
  height: 400px;
  min-height: 200px;
  max-height: 800px;
  overflow: hidden;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
}
.table-scroll {
  height: calc(100% - 8px);
  overflow-y: auto;
  overflow-x: auto;
}
.log-table { width: 100%; border-collapse: collapse; font-size: var(--font-size-13); min-width: 700px; }
.log-table th { position: sticky; top: 0; background: var(--surface-raised); z-index: 1; }
.log-table th, .log-table td { padding: var(--space-10) var(--space-12); text-align: left; border-bottom: 1px solid var(--border); }
.log-table th { font-weight: var(--font-weight-semibold); color: var(--text-secondary); font-size: var(--font-size-11); text-transform: uppercase; letter-spacing: 0.05em; }
/* 标题列与「内容摘要」列共用同一条截断规则（G-055：不新增第二个布局尺寸字面量）；
   摘要列内容取 body 首行（≤40 字符），悬浮 title 看全文，窄屏由 .table-scroll 横滚兜底 */
.title-cell, .summary-cell { max-width: 250px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.summary-empty { color: var(--text-dim); }
.empty { color: var(--text-dim); font-size: var(--font-size-14); padding: var(--space-32) 0; text-align: center; }

/* 拖拽手柄 */
.resize-handle {
  position: absolute;
  bottom: 0;
  left: 0;
  right: 0;
  /* TODO: [Design Debt] A-52 — 8px 无精确令牌，暂不替换，待定令牌后统一处理 */
  height: var(--size-8);
  cursor: ns-resize;
  background: transparent;
  z-index: 10;
  transition: background 0.2s;
}
.resize-handle:hover {
  background: var(--primary-border);
}
.resize-handle::after {
  content: '';
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  width: 40px;
  height: 3px;
  background: var(--border);
  border-radius: 2px;
}
.resize-handle:hover::after {
  background: var(--primary);
  /* TODO: [Design Debt] A-52 — 4px 无精确令牌，暂不替换，待定令牌后统一处理 */
  height: var(--size-4);
}

/* 分页 */
.pagination { display: flex; justify-content: center; align-items: center; gap: var(--space-4); margin-top: var(--space-16); }

/* 详情弹窗 */
.detail { display: flex; flex-direction: column; gap: var(--space-12); }
.detail-row { display: flex; justify-content: space-between; align-items: center; font-size: var(--font-size-13); }
.detail-row span:first-child { color: var(--text-dim); }
.detail-body { font-size: var(--font-size-13); }
.detail-body span { color: var(--text-dim); }
.detail-body pre { margin: var(--space-4) 0 0; padding: var(--space-10); background: var(--bg); border-radius: var(--radius-sm); font-size: var(--font-size-12); white-space: pre-wrap; word-break: break-all; }
.err { color: var(--danger) !important; }
</style>
