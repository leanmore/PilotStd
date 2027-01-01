<script setup lang="ts">
/**
 * SettingsTabSystem — 系统管理 Tab
 * Q18: 文件监控已迁移至 SettingsTabSchedule
 * 仅保留缓存容量配置；缓存统计/清理与任务队列/调度/维护操作均收敛到“运行与维护”页。
 */
import { useI18n } from 'vue-i18n'
import CacheConfig from '@/components/CacheConfig.vue'

defineOptions({ name: 'SettingsTabSystem' })

const { t } = useI18n()

interface SystemSections {
  cacheManager: boolean
}

const props = defineProps<{
  sections: SystemSections
}>()

const emit = defineEmits<{
  (e: 'update:sections', value: SystemSections): void
}>()

function toggle(key: keyof SystemSections) {
  emit('update:sections', { ...props.sections, [key]: !props.sections[key] })
}
</script>

<template>
  <div class="mt-2 system-sections">
    <!-- 缓存容量配置（统计与清理在运行与维护 → 维护操作） -->
    <div class="collapsible-card">
      <div class="collapsible-header" @click="toggle('cacheManager')">
        <span class="collapsible-title">{{ t('settings.system.cache_title') }}</span>
        <i :class="sections.cacheManager ? 'pi pi-chevron-up' : 'pi pi-chevron-down'" class="collapsible-icon" />
      </div>
      <transition name="collapsible">
        <div v-show="sections.cacheManager" class="collapsible-content">
          <CacheConfig />
        </div>
      </transition>
    </div>

  </div>
</template>

<style scoped>
@import './shared.css';
</style>
