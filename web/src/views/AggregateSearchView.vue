<script setup lang="ts">
defineOptions({ name: 'AggregateSearchView' })
// AggregateSearchView.vue — 全局聚合搜索 P2 前端聚合页
//
// 后端：GET /api/query/aggregate?query=...&max_sites=6（v0.211.0 起存在）。
// 信息架构（P3-02，2026-12-29，与 Win 对齐）：
//   - 主标签只有两个：「外部查询结果」/「本地查询结果」；
//   - 外部查询结果内保留合并列表 / 按站点分组切换、结果列表与站点信息（站点信息是二级信息，
//     由 AggregateSitesStatus 以「站点信息」小标签 + 摘要 + 可展开失败明细呈现）；
//   - 本地查询结果内保留本地正文命中、覆盖范围提示、0 命中说明与打开本地 PDF；
//   - 外部与本地不合并、不统一排序、不做关键词高亮（同一标准可在两个主标签各出现一次）。
// 旧后端兼容：响应无 `local_pdf_hits`（含旧后端字段缺失）时不显示本地主标签、不显示刷新入口，
//   不误标本地能力；外部结果与空状态语义不变（外部与本地都无命中才显示 AggregateEmptyState）。
// 刷新本地结果（P2-09）：当前后端没有本地单独检索端点，刷新只能重跑聚合搜索
//   （同时重新查询外部站点）；本页用 `refreshing` 显示局部加载态、保留当前标签，避免重复并发。
// 本地检索状态（P3-07/P2-08）：消费 `stats.local_pdf_state`——disabled/unavailable 明确说明，
//   timeout/error 展示错误并复用 refresh 重试；非 ok 状态不显示「本地正文未命中」。
// 其它既有行为：输入形态提示、下载能力标注（内联优先/缺失回退）、空结果按 reason 归因、
//   409 未启用内联提示、路由切换取消请求返回 null 时忽略、深链 ?q= 自动检索。
import { computed, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import Tabs from 'primevue/tabs'
import TabList from 'primevue/tablist'
import Tab from 'primevue/tab'
import TabPanels from 'primevue/tabpanels'
import TabPanel from 'primevue/tabpanel'
import { getAggregateSearch } from '@/api/queryAggregate'
import { getDownloadCapabilities } from '@/api/downloadCapabilities'
import { getApiErrorMessage } from '@/api/http'
import type { AggregateItem, AggregateResponse, DownloadCapability, LocalPdfCoverage, LocalPdfHit, LocalPdfState } from '@/types/api'
import { useAggregateActions } from '@/composables/useAggregateActions'
import { detectQueryKind } from '@/utils/queryKind'
import { useAppToast } from '@/composables/useAppToast'
import AppButton from '@/components/ui/AppButton.vue'
import AppCard from '@/components/ui/AppCard.vue'
import AppInput from '@/components/ui/AppInput.vue'
import AppLoading from '@/components/ui/AppLoading.vue'
import PageContainer from '@/components/ui/PageContainer.vue'
import AggregateExternalResults from '@/components/AggregateExternalResults.vue'
import AggregateLocalPdfHits from '@/components/AggregateLocalPdfHits.vue'

/** 候选站点上限：与后端 query.aggregate.max_sites 默认一致 */
const MAX_SITES = 6
const ROUTE_TAG = '/aggregate' as const

/** 主标签：外部查询结果 / 本地查询结果 */
type MainTab = 'external' | 'local'
/** 检索动作：新搜索（整页加载态、回到外部标签）/ 刷新本地结果（保留当前标签与旧结果） */
type SearchMode = 'search' | 'refresh'

const { t } = useI18n()
const notify = useAppToast()

const query = ref('')
const loading = ref(false)
/** 刷新本地结果进行中：局部加载态（不卸载主标签），并阻止并发请求 */
const refreshing = ref(false)
const disabled = ref(false)
const result = ref<AggregateResponse | null>(null)
const activeTab = ref<MainTab>('external')
/** 标准号 → 下载能力（搜索后批量标注；接口失败时为空，不渲染徽标） */
const capabilities = ref<Record<string, DownloadCapability>>({})
const { resetFavorites, refreshFavorites, onToggleFavorite, onDownload, itemActionProps } = useAggregateActions()

/** 搜索框输入形态提示（仅提示，权威形态以后端响应 query_kind 为准） */
const inputKind = computed(() => detectQueryKind(query.value))
const kindHintKey = computed(() => `aggregate_search.query_kind.${inputKind.value}`)

/** 本地归档 PDF 正文命中（旧后端无该字段 → []，不影响外部结果与空状态） */
const localPdfHits = computed<LocalPdfHit[]>(() => result.value?.local_pdf_hits ?? [])
/** 本地索引覆盖率/B 作业状态（P2-05；旧后端无该字段或 DB 异常为 null → 隐藏摘要） */
const localCoverage = computed<LocalPdfCoverage | null>(() => result.value?.stats.local_pdf_coverage ?? null)
/** 本地检索状态（P3-07/P2-08；旧后端无该字段为 null → 本地区按既有命中/空态兼容） */
const localState = computed<LocalPdfState | null>(() => result.value?.stats.local_pdf_state ?? null)
/** 仅新后端返回 local_pdf_hits（含空数组）时才展示本地主标签与刷新入口；旧后端不误标本地能力 */
const showLocalPdfHits = computed(() => Array.isArray(result.value?.local_pdf_hits))

/**
 * 当前主标签：本地标签只在本地能力可用时有效；刷新后若响应退回旧后端（字段消失）自动落回外部，
 * 避免 activeTab 指向不存在面板导致空白。
 */
const currentTab = computed<string>({
  get: () => (activeTab.value === 'local' && showLocalPdfHits.value ? 'local' : 'external'),
  set: (value) => {
    activeTab.value = value === 'local' ? 'local' : 'external'
  },
})

/** 切到本地主标签（外部空态提示里的入口） */
function showLocalTab(): void {
  if (showLocalPdfHits.value) activeTab.value = 'local'
}

/** 409 = 聚合搜索未启用（明确提示，不是业务错误弹窗） */
function isDisabledError(err: unknown): boolean {
  return (err as { response?: { status?: number } } | undefined)?.response?.status === 409
}

/** 把 items 内联能力（C-03）转成徽标组件消费的结构；缺失/降级返回 null 走回退查询 */
function inlineCapability(item: AggregateItem): DownloadCapability | null {
  if (typeof item.downloadable !== 'boolean' || !item.download_type) return null
  return {
    downloadable: item.downloadable,
    type: item.download_type,
    adapter: '',
    reason: '',
    requires_hcno: item.requires_hcno ?? undefined,
  }
}

/**
 * 结果行下载能力标注（C-03）：**优先 items 内联字段**，只对缺失项回退批量接口。
 *
 * - 新后端：`_attach_capabilities` 一次给全 ⇒ 零额外请求、无二次往返；
 * - 旧后端 / 能力服务降级（字段为 null）⇒ 仅缺失项发一次批量请求，保持旧行为；
 * - 回退请求失败只清空徽标，绝不打断搜索主流程（辅助信息降级）。
 */
async function loadCapabilities(list: AggregateItem[]): Promise<void> {
  if (!list.length) return
  const inline: Record<string, DownloadCapability> = {}
  const missing: AggregateItem[] = []
  for (const item of list) {
    const capability = inlineCapability(item)
    if (capability) inline[item.standard_number] = capability
    else missing.push(item)
  }
  if (!missing.length) {
    capabilities.value = inline
    return
  }
  try {
    const data = await getDownloadCapabilities(
      missing.map(item => item.standard_number),
      ROUTE_TAG,
      missing.map(item => item.sources[0] ?? ''),
    )
    capabilities.value = { ...inline, ...(data?.capabilities ?? {}) }
  } catch {
    capabilities.value = inline
  }
}

/**
 * 检索入口。
 *
 * - `search`：新搜索，整页骨架屏；成功后切回「外部查询结果」主标签；
 * - `refresh`：本地结果区的「刷新本地结果」，重跑聚合接口（当前后端无本地独立检索端点），
 *   保持当前主标签与旧结果直到新响应到达；失败仅 toast 并保留旧结果（失败降级），
 *   409 仍进入未启用提示；`loading || refreshing` 时拒绝重入，避免重复并发。
 */
async function runSearch(mode: SearchMode = 'search'): Promise<void> {
  const keyword = query.value.trim()
  // 空关键词不发请求；已有请求（整页加载或刷新）进行中时拒绝重入，避免重复并发
  if (!keyword || loading.value || refreshing.value) return
  // 旧后端无本地能力：不提供刷新（无本地标签/刷新入口），避免对不存在的本地结果发起请求
  if (mode === 'refresh' && !showLocalPdfHits.value) return
  if (mode === 'refresh') {
    refreshing.value = true
  } else {
    loading.value = true
    disabled.value = false
    capabilities.value = {}
    resetFavorites()
    activeTab.value = 'external'
  }
  try {
    const data = await getAggregateSearch(keyword, MAX_SITES, ROUTE_TAG)
    // 请求被路由切换取消时拦截器返回 null：直接忽略，不当作结果/错误
    if (!data) return
    result.value = data
    void loadCapabilities(data.items)
    refreshFavorites(data.items)
  } catch (err) {
    if (isDisabledError(err)) {
      disabled.value = true
      result.value = null
      resetFavorites()
      return
    }
    // 刷新失败保留旧结果（失败降级）；新搜索失败仍清空结果并提示
    if (mode !== 'refresh') {
      result.value = null
      resetFavorites()
    }
    notify.error({ key: 'aggregate_search.search_failed', detail: getApiErrorMessage(err) })
  } finally {
    loading.value = false
    refreshing.value = false
  }
}

/** 本地结果区「刷新本地结果」：由子组件 emit，复用 runSearch('refresh') 的并发保护 */
function onRefreshLocal(): void {
  void runSearch('refresh')
}

/**
 * Q-07 名称/关键词查询入口：`/aggregate?q=<输入>` 深链直接带入并检索。
 *
 * 入口矩阵（docs/architecture/modules/query.md「名称查询入口矩阵」）：名称查询统一走聚合页；
 * 其它页面/通知/书签以该深链跳入，避免再复制一套名称查询实现。
 */
function applyDeepLink(): void {
  const deepLink = new URLSearchParams(window.location.search).get('q')?.trim() ?? ''
  if (!deepLink) return
  query.value = deepLink
  void runSearch()
}

onMounted(applyDeepLink)
</script>

<template>
  <PageContainer :max-width="1000" :title="t('aggregate_search.title')" :subtitle="t('aggregate_search.subtitle')">
    <AppCard class="search-card">
      <template #content>
        <div class="search-row agg-search-row">
          <AppInput
            v-model="query"
            class="search-input"
            :placeholder="t('aggregate_search.placeholder')"
            :disabled="loading || refreshing"
            enterkeyhint="search"
            autocomplete="off"
            @keyup.enter="runSearch()"
          />
          <AppButton
            icon="pi pi-search"
            :label="t('aggregate_search.search')"
            size="m"
            type="primary"
            :loading="loading"
            :disabled="!query.trim() || refreshing"
            @click="runSearch()"
          />
        </div>
        <!-- 输入形态提示：像标准号 → 精确查询；像名称 → 关键词搜索（三语） -->
        <p v-if="query.trim()" class="agg-query-kind">{{ t(kindHintKey) }}</p>
      </template>
    </AppCard>

    <!-- 加载态：列表首屏用骨架屏（DS 统一 AppLoading，禁止 ProgressSpinner） -->
    <AppLoading
      v-if="loading"
      class="section"
      variant="skeleton"
      :rows="4"
      :label="t('aggregate_search.searching')"
    />

    <!-- 409：后端默认关闭聚合搜索（query.aggregate.enabled=false） -->
    <AppCard v-else-if="disabled" class="section agg-disabled">
      <template #content>
        <h3 class="state-title">{{ t('aggregate_search.disabled_title') }}</h3>
        <p class="state-hint">{{ t('aggregate_search.disabled_hint') }}</p>
        <AppButton
          icon="pi pi-refresh"
          :label="t('aggregate_search.search')"
          size="s"
          type="secondary"
          @click="runSearch()"
        />
      </template>
    </AppCard>

    <template v-else-if="result">
      <!-- 主标签：外部查询结果 / 本地查询结果（P3-02）；非 lazy：仅 2 个面板，切换保留外部视图模式 -->
      <Tabs v-model:value="currentTab" class="agg-tabs">
        <TabList>
          <Tab value="external" class="agg-main-tab agg-tab-external">
            {{ t('aggregate_search.view_external') }}
          </Tab>
          <Tab v-if="showLocalPdfHits" value="local" class="agg-main-tab agg-tab-local">
            {{ t('aggregate_search.view_local') }}
            <span v-if="localPdfHits.length" class="agg-tab-count">{{ localPdfHits.length }}</span>
          </Tab>
        </TabList>
        <TabPanels>
          <TabPanel value="external">
            <AggregateExternalResults
              :result="result"
              :capabilities="capabilities"
              :item-action-props="itemActionProps"
              :local-hits-count="localPdfHits.length"
              @favorite="onToggleFavorite"
              @download="onDownload"
              @view-local="showLocalTab"
            />
          </TabPanel>
          <TabPanel v-if="showLocalPdfHits" value="local">
            <!-- 本地查询结果：命中/0 命中/覆盖范围提示；刷新由父级重跑检索（局部加载态、防并发） -->
            <AggregateLocalPdfHits
              :hits="localPdfHits"
              :state="localState"
              :coverage="localCoverage"
              :refreshing="refreshing"
              @refresh="onRefreshLocal"
            />
          </TabPanel>
        </TabPanels>
      </Tabs>
    </template>
  </PageContainer>
</template>

<style scoped>
.search-card {
  margin-bottom: var(--space-16);
}
.search-row {
  display: flex;
  align-items: center;
  gap: var(--space-12);
}
.search-input {
  flex: 1;
}
.section {
  margin-bottom: var(--space-16);
}
/* 输入形态提示：弱化层级，仅作引导，不抢结果注意力 */
.agg-query-kind {
  margin: var(--space-8) 0 0;
  color: var(--text-dim);
  font-size: var(--font-size-12);
}
/* 本地主标签上的命中数角标（0 命中不显示；仅辅助信息，不参与外部合并/排序） */
.agg-tab-count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: var(--space-16);
  margin-left: var(--space-6);
  padding: 0 var(--space-6);
  border-radius: var(--ds-radius-pill);
  background: var(--surface-raised);
  color: var(--text-secondary);
  font-size: var(--font-size-12);
  font-weight: var(--font-weight-medium);
}
.state-title {
  margin: 0 0 var(--space-8);
  color: var(--text-heading);
  font-size: var(--font-size-15);
  font-weight: var(--font-weight-semibold);
}
.state-hint {
  margin: 0 0 var(--space-12);
  color: var(--text-secondary);
  font-size: var(--font-size-13);
}
</style>
