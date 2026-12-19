// web/src/composables/useFavorite.ts
// 收藏状态管理 —— 收藏状态（是否收藏）与下载状态（下到哪一步）解耦维护

import { ref, type Ref } from 'vue'
import { addFavorite, getBatchFavoriteStatus, removeFavorite, type BatchFavoriteStatus } from '@/api/announce'
import { isFavorited } from '@/utils/downloadStatus'
import { i18n } from '@/i18n'
import { useAppToast } from '@/composables/useAppToast'

/** 非组件模块：toast 文案在调用瞬间用全局实例解析（一次性，无需响应式） */
function t(key: string, named?: Record<string, unknown>): string {
  return named ? (i18n.global.t as (k: string, n: Record<string, unknown>) => string)(key, named) : (i18n.global.t as (k: string) => string)(key)
}

export interface FavoriteTarget {
  id: number
}

export function useFavorite(records: Ref<FavoriteTarget[]>) {
  const notify = useAppToast()

  // 收藏状态：recordId → isFavorited（判定只看后端是否返回收藏对象，见 isFavorited）
  const favMap = ref<Record<number, boolean>>({})
  // 下载状态：recordId → 收藏对象（含 download_status/download_error/last_attempt），供页面渲染进度标签
  const favStatusMap = ref<Record<number, BatchFavoriteStatus>>({})
  // 请求中防抖标记
  const favLoadingMap = ref<Record<number, boolean>>({})

  function isFavLoading(recordId: number) {
    return !!favLoadingMap.value[recordId]
  }

  // ── 乐观更新 + 回滚 ──

  // [FIX-401] 分层错误提示：优先展示后端 detail；断网/超时由全局拦截器统一提示，此处不重复弹窗
  function handleFavoriteError(e: unknown): string | null {
    const err = e as { response?: { status?: number; data?: { detail?: unknown } } }
    if (!err?.response) return null
    const detail = err.response.data?.detail
    if (typeof detail === 'string' && detail) return detail
    return t('favorites.op_failed', { code: err.response.status ?? t('favorites.unknown') })
  }

  async function toggleFavorite(record: FavoriteTarget) {
    const id = record.id
    if (favLoadingMap.value[id]) return  // 防重复提交

    const wasFavorited = !!favMap.value[id]
    favLoadingMap.value[id] = true

    if (wasFavorited) {
      // ── 取消收藏（乐观）──
      favMap.value[id] = false
      const prevStatus = favStatusMap.value[id]
      delete favStatusMap.value[id]
      try {
        await removeFavorite(id)
        notify.success({ summary: t('favorites.unfaved') })
      } catch (e) {
        favMap.value[id] = true  // 回滚
        if (prevStatus) favStatusMap.value[id] = prevStatus
        const msg = handleFavoriteError(e)
        if (msg) notify.error({ summary: msg })
      } finally {
        favLoadingMap.value[id] = false
      }
    } else {
      // ── 收藏（乐观）──
      favMap.value[id] = true
      // 新收藏尚未取到队列行：先放占位对象，使状态标签显示"未加入队列"而不是空白
      favStatusMap.value[id] = {
        favorite_id: 0,
        status: 'pending',
        download_status: null,
        download_error: null,
        last_attempt: null,
        download_updated_at: null,
      }
      try {
        await addFavorite(id)
        notify.success({ summary: t('favorites.faved') })
      } catch (e) {
        favMap.value[id] = false  // 回滚
        delete favStatusMap.value[id]
        const msg = handleFavoriteError(e)
        if (msg) notify.error({ summary: msg })
      } finally {
        favLoadingMap.value[id] = false
      }
    }
  }

  // ── 批量加载收藏状态（分片 + 并发控制，适配后端 max_length=500）──

  async function loadFavStatuses() {
    if (!records.value.length) return

    const ids = records.value.map(r => r.id)
    const BATCH_SIZE = 500
    const CONCURRENCY = 3

    try {
      let merged: Record<string, any> = {}

      if (ids.length <= BATCH_SIZE) {
        const res = await getBatchFavoriteStatus(ids)
        merged = res.statuses || {}
      } else {
        const chunks: number[][] = []
        for (let i = 0; i < ids.length; i += BATCH_SIZE) {
          chunks.push(ids.slice(i, i + BATCH_SIZE))
        }
        for (let i = 0; i < chunks.length; i += CONCURRENCY) {
          const batch = chunks.slice(i, i + CONCURRENCY)
          const results = await Promise.all(batch.map(c => getBatchFavoriteStatus(c)))
          results.forEach(r => Object.assign(merged, r.statuses || {}))
        }
      }

      for (const r of records.value) {
        const data = merged[String(r.id)] as BatchFavoriteStatus | null | undefined
        // 判定只看"后端是否返回收藏对象"：下载 failed/abandoned 依然是有效收藏
        favMap.value[r.id] = isFavorited(data)
        if (isFavorited(data)) {
          favStatusMap.value[r.id] = data as BatchFavoriteStatus
        } else {
          delete favStatusMap.value[r.id]
        }
      }
    // 批量收藏状态任一分片请求失败都会让整段 try 落到这里：所有记录统一降级为未收藏、删掉 favStatus，只留 console.warn 不给用户提示。
    // 列表仍能打开，但已收藏项会暂时显示空心，下次加载成功才恢复。
    } catch (e) {
      console.warn('[Favorite] 批量获取状态失败，降级为未收藏', e) // i18n-allow: 开发者日志：批量状态获取失败并降级
      records.value.forEach(r => {
        favMap.value[r.id] = false
        delete favStatusMap.value[r.id]
      })
    }
  }

  return {
    favMap,
    favStatusMap,
    favLoadingMap,
    isFavLoading,
    toggleFavorite,
    loadFavStatuses,
  }
}
