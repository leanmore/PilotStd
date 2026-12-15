// web/src/composables/useAggregateActions.ts
// 聚合搜索行操作：收藏（useFavorite）+ 下载（postDownload），保持视图行数余量。
import { ref } from 'vue'
import { postDownload } from '@/api'
import { getApiErrorMessage } from '@/api/http'
import { useAppToast } from '@/composables/useAppToast'
import { useFavorite, type FavoriteTarget } from '@/composables/useFavorite'
import type { AggregateItem } from '@/types/api'

export function useAggregateActions() {
  const favoriteRecords = ref<FavoriteTarget[]>([])
  const downloading = ref<Record<string, boolean>>({})
  const { favMap, isFavLoading, toggleFavorite, loadFavStatuses } = useFavorite(favoriteRecords)
  const notify = useAppToast()

  function favoriteId(item: AggregateItem): number {
    return item.record_id ?? item.announcement_record_id ?? -1
  }

  function resetFavorites(): void {
    favoriteRecords.value = []
  }

  function refreshFavorites(list: AggregateItem[]): void {
    favoriteRecords.value = list.map(item => ({ id: favoriteId(item) })).filter(item => item.id >= 0)
    if (favoriteRecords.value.length) void loadFavStatuses()
  }

  async function onToggleFavorite(item: AggregateItem): Promise<void> {
    const id = favoriteId(item)
    if (id >= 0) await toggleFavorite({ id })
  }

  async function onDownload(item: AggregateItem): Promise<void> {
    if (downloading.value[item.standard_number]) return
    downloading.value = { ...downloading.value, [item.standard_number]: true }
    try {
      const runId = `aggregate-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
      await postDownload([item.standard_number], runId)
      notify.success({ key: 'aggregate_search.download_submitted' })
    } catch (err) {
      notify.error({ key: 'aggregate_search.download_failed', detail: getApiErrorMessage(err) })
    } finally {
      const next = { ...downloading.value }
      delete next[item.standard_number]
      downloading.value = next
    }
  }

  function itemActionProps(item: AggregateItem) {
    const id = favoriteId(item)
    return {
      favorited: favMap.value[id] ?? false,
      favoriteLoading: isFavLoading(id),
      canFavorite: id >= 0,
      downloadable: item.downloadable !== false,
      downloading: downloading.value[item.standard_number] ?? false,
    }
  }

  return { favoriteId, resetFavorites, refreshFavorites, onToggleFavorite, onDownload, itemActionProps }
}
