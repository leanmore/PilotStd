<script setup lang="ts">
// 聚合搜索结果行操作：收藏走 useFavorite，下载走 postDownload。
defineOptions({ name: 'AggregateItemActions' })

import { useI18n } from 'vue-i18n'
import AppButton from '@/components/ui/AppButton.vue'

withDefaults(
  defineProps<{
    favorited?: boolean
    favoriteLoading?: boolean
    canFavorite?: boolean
    downloadable?: boolean
    downloading?: boolean
  }>(),
  {
    favorited: false,
    favoriteLoading: false,
    canFavorite: false,
    downloadable: true,
    downloading: false,
  },
)

const emit = defineEmits<{
  favorite: []
  download: []
}>()

const { t } = useI18n()
</script>

<template>
  <div class="agg-actions">
    <AppButton
      v-if="canFavorite"
      :icon="favorited ? 'pi pi-star-fill' : 'pi pi-star'"
      :loading="favoriteLoading"
      :title="favorited ? t('aggregate_search.unfavorite') : t('aggregate_search.favorite')"
      :aria-label="favorited ? t('aggregate_search.unfavorite') : t('aggregate_search.favorite')"
      :aria-pressed="favorited"
      size="s"
      type="secondary"
      rounded
      @click.stop="emit('favorite')"
    />
    <AppButton
      icon="pi pi-download"
      :label="t('aggregate_search.download')"
      :loading="downloading"
      :disabled="!downloadable || downloading"
      size="s"
      type="secondary"
      @click.stop="emit('download')"
    />
  </div>
</template>

<style scoped>
.agg-actions {
  display: inline-flex;
  align-items: center;
  gap: var(--space-6);
}
</style>
