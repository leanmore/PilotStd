// web/src/api/downloadCapabilities.ts — 下载能力批量标注（只读）
//
// 后端契约：`GET /api/download/capabilities?numbers=<逗号分隔>&source_sites=<逗号分隔，可选>`
// （v0.227.0 起，docker/api/download.py；数据源为 v77 三表 + 代码兜底）。
// - 成功：200 + {capabilities: {标准号: {downloadable,type,adapter,reason,requires_hcno}}}
// - 纯读端点：不写库、不下载、不发任何外部请求；失败由调用方降级（标注是辅助信息）。
import http from './http'
import type { RouteTag } from '../types/route-tag'
import type { DownloadCapabilitiesResponse } from '../types/api'

/** 与后端 `_CAPABILITIES_MAX_NUMBERS` 一致的上限（超限后端 400） */
export const MAX_CAPABILITY_NUMBERS = 200

/**
 * 批量查询标准号的下载能力。
 *
 * `numbers` 会去空白、去重并截断到上限；`sourceSites` 可选，按下标与 numbers 对齐。
 * 请求被路由切换取消时拦截器 resolve(null)，这里返回 null 由调用方忽略；
 * 空列表直接返回空结果、不发请求。
 */
export const getDownloadCapabilities = async (
  numbers: string[],
  routeTag?: RouteTag,
  sourceSites: string[] = [],
): Promise<DownloadCapabilitiesResponse | null> => {
  const unique = [...new Set(numbers.map(n => n.trim()).filter(Boolean))].slice(0, MAX_CAPABILITY_NUMBERS)
  if (!unique.length) return { capabilities: {} }
  const params: { numbers: string; source_sites?: string } = { numbers: unique.join(',') }
  if (sourceSites.length) params.source_sites = sourceSites.join(',')
  const config = routeTag ? { params, routeTag } : { params }
  const resp = await http.get<DownloadCapabilitiesResponse>('/download/capabilities', config)
  return resp ? resp.data : null
}
