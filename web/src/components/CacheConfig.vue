<script setup lang="ts">
/**
 * CacheConfig — 设置 → 系统：仅缓存容量上限配置。
 *
 * 使用量/状态/各表明细与“立即清理”属于运行状态与受控操作，已迁至
 * 运行与维护 → 维护操作（`CacheMaintenance.vue`）；本组件不再读取统计或执行清理。
 */
import { onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import http from '@/api/http'
import AppInput from '@/components/ui/AppInput.vue'
import { appToast } from '@/composables/useAppToast'

defineOptions({ name: 'CacheConfig' })

const { t } = useI18n()

// 与后端既有容量档位保持一致（拆分前即 50/100/200 三档），避免改动用户可见可选值。
const CAPACITY_OPTIONS = [50, 100, 200] as const
const maxSize = ref<number>(50)

async function loadConfig() {
  try {
    const r = await http.get('/cache/config', { routeTag: '/settings' })
    maxSize.value = r.data.max_size_mb
  // 读取容量失败时保留默认 50 MB 且不打断设置页：没有用户主动操作可回滚，沿用拆分前加载静默口径；
  // 用户仍可重新选择容量并以 PUT 覆盖服务端值，保存失败另有 toast。
  } catch {
  }
}

async function saveConfig() {
  try {
    await http.put('/cache/config', { max_size_mb: maxSize.value })
    // 保存后回读服务端值，确保单选展示与后端实际容量一致（沿用拆分前“保存后刷新”的语义）。
    await loadConfig()
  // NEW-16：保存失败必须提示，否则用户会以为已保存；沿用拆分前既有错误提示 key。
  } catch (e) {
    appToast.error({ key: 'settings.cache.save_failed', detail: String((e as Error)?.message ?? e) })
  }
}

onMounted(loadConfig)
</script>

<template>
  <div class="cache-config" data-test="cache-config">
    <div class="config-label">{{ t('settings.cache.max_size') }}</div>
    <div
      class="config-options"
      role="radiogroup"
      :aria-label="t('settings.cache.max_size')"
    >
      <!-- 结构性单选（radio），走 AppInput bare：零样式透传，保留原生 radio 的取值与事件语义。
           事件拆成 :checked + @change：原生 radio 的 v-model 会把 :value 绑定的 number 写回 maxSize，
           而 AppInput 单行走 DOM 事件、回传字符串；这里在 @change 里直接用闭包里的 sz 赋值，
           保住 number 类型，并同时触发 saveConfig（与拆分前 @change 语义一致）。 -->
      <label v-for="sz in CAPACITY_OPTIONS" :key="sz" class="config-option">
        <AppInput
          bare
          type="radio"
          :value="sz"
          :checked="maxSize === sz"
          @change="maxSize = sz; saveConfig()"
        />
        {{ sz }} MB
      </label>
    </div>
  </div>
</template>

<style scoped>
.cache-config {
  display: flex;
  flex-direction: column;
  gap: var(--space-8);
}
.config-label {
  font-weight: var(--font-weight-semibold);
  font-size: var(--font-size-13);
  color: var(--text-heading);
}
.config-options {
  display: flex;
  gap: var(--space-12);
  flex-wrap: wrap;
}
.config-option {
  display: flex;
  align-items: center;
  gap: var(--space-4);
  cursor: pointer;
  font-size: var(--font-size-13);
  color: var(--text);
}
</style>
