// web/src/api/queryAggregate.ts — 全局聚合搜索（跨站一次检索）
//
// 后端契约：`GET /api/query/aggregate?query=<标准号或关键词>&max_sites=6`
// （v0.211.0 起存在，docker/api/query_aggregate.py）。
// - 成功：200 + AggregateResponse（items 已按标准号合并去重、按置信度排序）；
// - 关闭：409 + {"error": "aggregate disabled (query.aggregate.enabled=false)"}，
//   **不吞错**，由页面识别 409 显示「未启用」提示（不是报错弹窗）；
// - 单站失败不影响整体：200 内的 sites[].ok=false + error 供 UI 展开显示。
import http from './http'
import type { RouteTag } from '../types/route-tag'
import type { AggregateResponse } from '../types/api'

/** 候选站点上限默认值（与后端 query.aggregate.max_sites 默认一致） */
export const DEFAULT_AGGREGATE_MAX_SITES = 6

/**
 * 跨站聚合检索。
 *
 * `routeTag` 传页面路由标签，交由 http.ts 的路由级 AbortController 在切页时取消；
 * 请求被取消时拦截器 resolve(null)（见 http.ts），这里归一为 null 让调用方直接忽略，
 * 而不是把取消当成业务错误弹提示。
 */
export const getAggregateSearch = async (
  query: string,
  maxSites: number = DEFAULT_AGGREGATE_MAX_SITES,
  routeTag?: RouteTag,
): Promise<AggregateResponse | null> => {
  const config: { params: { query: string; max_sites: number }; routeTag?: RouteTag } = {
    params: { query, max_sites: maxSites },
  }
  if (routeTag) config.routeTag = routeTag
  const resp = await http.get<AggregateResponse>('/query/aggregate', config)
  return resp ? resp.data : null
}
