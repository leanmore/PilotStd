<script setup lang="ts">
// 未识别输入 → 名称搜索引导（Q-07，0.246.0）
//
// 后端契约：`POST /api/query` 的 `results[]` 对输入形态 `name_only`/`unrecognized`
// 返回 `guidance`（可读文案）与 `guidance_url`（`/aggregate?q=<原文 URL 编码>`）。
// 名称查询统一走聚合页（入口矩阵见 docs/architecture/modules/query.md），
// 本组件只负责把输入渲染成可点击深链，不复制一套名称查询实现。
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import type { QueryResult } from '@/types/api'

defineOptions({ name: 'NameSearchGuidance' })

/** 最多展示的深链条数（批量粘贴时防刷屏；完整输入已在结果列表逐行可见） */
const MAX_LINKS = 3
const NAME_SEARCH_KINDS = new Set(['name_only', 'unrecognized'])

const props = defineProps<{ results?: QueryResult[] }>()
const { t } = useI18n()

const items = computed<{ q: string }[]>(() => {
  const seen = new Set<string>()
  const out: { q: string }[] = []
  for (const result of props.results ?? []) {
    const needsNameSearch =
      result.result_kind === 'unrecognized' || NAME_SEARCH_KINDS.has(String(result.input_kind ?? ''))
    if (!needsNameSearch) continue
    const raw = String(result.raw_input || result.standard_number || '').trim()
    if (!raw || seen.has(raw)) continue
    seen.add(raw)
    out.push({ q: raw })
    if (out.length >= MAX_LINKS) break
  }
  return out
})
</script>

<template>
  <div v-if="items.length" class="mt-2">
    <p class="hint">{{ t('task.name_search.hint') }}</p>
    <div v-for="item in items" :key="item.q">
      <router-link class="text-accent" :to="{ path: '/aggregate', query: { q: item.q } }">
        {{ t('task.name_search.link', { q: item.q }) }}
      </router-link>
    </div>
  </div>
</template>
