// web/src/types/api.ts — 后端 API 返回值的 TypeScript 接口定义
// 与 docker/api/models.py 和 pilotstd/query/models.py 保持同步

// ── 查询 ──────────────────────────────────────────────

/** 单条标准查询结果，对应 pilotstd/query/models.py QueryResult */
export interface QueryResult {
  standard_number: string
  standard_name: string
  status: string // 数据值（中文，向后兼容）
  /** 稳定英文状态键（后端 status_key）：active/upcoming/withdrawn/…；前端只比较它 */
  status_key?: string
  replaces: string
  implementation_date: string
  responsible_dept: string
  is_adopted: boolean
  match_status: string // exact / newer / older / code_only / mismatch
  source_site: string
  publish_date: string
  abolition_date: string
  hcno: string
  split_into: string
  is_downloadable: boolean
  error_message: string
  /** 四分类（0.240.0）：matched / not_found / unrecognized / site_failed */
  result_kind?: string
  /** 输入形态（0.241.0）：number / mixed_with_name / name_only / unrecognized */
  input_kind?: string
  /** 用户原始输入（回显 / 名称搜索深链的 q 参数） */
  raw_input?: string
  /** 未识别输入的可读引导（Q-07，0.246.0；仅 result_kind=unrecognized 有值） */
  guidance?: string
  /** 聚合页深链 `/aggregate?q=<原文 URL 编码>`（Q-07，0.246.0） */
  guidance_url?: string
}

/** 批量查询响应（实际 API 返回 shape） */
export interface QueryResponse {
  stats: {
    total?: number
    found: number
    downloadable: number
    not_found?: number
  }
  results: QueryResult[]
}

// ── 全局聚合搜索（P2，GET /api/query/aggregate，v0.211.0 起）──
// 契约来源：docker/api/query_aggregate.py 的 AggregateResponse。

/** 聚合条目的置信度：精确命中标准号 / 关键词模糊命中 */
export type AggregateConfidence = 'exact' | 'keyword'

/** 输入形态：标准号精确查询 / 名称关键词搜索 / 名称+编号混合 */
export type AggregateQueryKind = 'number' | 'keyword' | 'mixed'

/** 空结果与部分失败归因（正常有结果且无失败时为空串） */
export type AggregateReason = '' | 'not_found_any' | 'all_sites_failed' | 'partial_sites_failed'

/** 站点失败分类机器键（前端按它走三语标签；空串 = 成功） */
export type AggregateSiteErrorKind = '' | 'timeout' | 'adapter_unavailable' | 'exception' | 'unknown'

/** 合并去重后的单条标准（同号多站合并为一条，sources 记录命中站点） */
export interface AggregateItem {
  standard_number: string
  standard_name: string
  /** 数据值（中文，向后兼容）；展示优先用 status_key 走 i18n */
  status: string
  /** 稳定英文状态键（active/upcoming/withdrawn/…），前端只比较它 */
  status_key: string
  confidence: AggregateConfidence | string
  sources: string[]
  /** R7 排序可解释性：加权总分（后端聚合排序用） */
  rank_score: number
  /** R7 排序理由机器键：`<status>[/<N>sites][/downloadable]`，由前端三语本地化 */
  rank_reason: string
  /**
   * C-03 内联下载能力：新后端每条一次给全，前端优先用这些字段渲染徽标；
   * 缺失或为 null（旧后端 / 能力服务降级）时回退 `GET /api/download/capabilities` 批量查询。
   */
  downloadable?: boolean | null
  /** full_text / metadata_only / requires_login / unsupported */
  download_type?: string | null
  requires_hcno?: boolean | null
  /** 本地公告缓存命中的公告字段（外部站点结果为空） */
  announcement_no?: string
  publish_date?: string
  abolition_date?: string
  announcement_title?: string
  announcement_record_id?: number | null
  /** 收藏操作使用的公告记录 id（与 announcement_record_id 同值） */
  record_id?: number | null
}

/**
 * 本地归档 PDF 正文命中（GET /api/query/aggregate 的 `local_pdf_hits[]`）。
 *
 * 与外部站点 `items[]` 分开展示、不参与外部合并去重；打开的是本地当前 PDF。
 * 旧后端不返回该字段，前端按空数组兼容。
 */
export interface LocalPdfHit {
  /** 归档 PDF 血缘 id：打开链接的路径参数，前端必须 encodeURIComponent */
  lineage_id: string
  /** 标准号（可能为空串，展示回退 file_name） */
  standard_number: string
  /** 标准名称（可能为空串） */
  standard_name: string
  /** 数据值（可能为空串；前端按 aggregate_search.status.* 三语展示，空值显示「未知」） */
  status: string
  /** 命中页码（1-based） */
  page_no: number
  /** 纯文本片段（不含 HTML，最多约 160 字符） */
  snippet: string
  /** PDF 文件名 */
  file_name: string
}

/** 单站检索摘要（ok=false 时 error 非空，供「N 个站点暂不可用」展开） */
export interface AggregateSite {
  site: string
  ok: boolean
  elapsed_ms: number
  count: number
  error: string
  /** 失败分类机器键（旧后端无此字段；stats.sites_detail 必有） */
  error_kind?: AggregateSiteErrorKind | string
}

/** 站点级明细（`stats.sites_detail[]`）：比 sites[] 多失败分类与脱敏错误摘要 */
export interface AggregateSiteDetail {
  site: string
  ok: boolean
  elapsed_ms: number
  count: number
  /** 失败分类机器键：timeout / adapter_unavailable / exception / unknown（成功为空串） */
  error_kind: AggregateSiteErrorKind | string
  /** 脱敏并截断后的错误摘要（排查用，不在主视觉） */
  error: string
}

/**
 * 本地正文索引覆盖率 / B 作业状态（2026-12-29 P2-05；`stats.local_pdf_coverage`）。
 *
 * 后端口径：分母为 file_index 中 active 的 PDF（不代表文件系统全量扫描）；
 * `indexed_active_pdfs` 为已有 ACTIVE lineage + 当前 sha256 + 文本索引的文件数；
 * `jobs` 为 `archive_pdf_job` 按状态的计数。DB 不可用/异常时整个对象为 null（前端隐藏摘要）。
 */
export interface LocalPdfCoverageJobs {
  pending: number
  processing: number
  completed: number
  partial: number
  skipped: number
  failed: number
}

export interface LocalPdfCoverage {
  total_active_pdfs: number
  indexed_active_pdfs: number
  unindexed_active_pdfs: number
  indexed_pages: number
  indexed_chars: number
  /** 后端保证六个状态键齐全；类型放宽为可选，避免旧/降级响应缺键导致渲染异常 */
  jobs?: Partial<LocalPdfCoverageJobs>
}

/** 聚合级指标：候选站点总数/成功数/失败数与合并后条目数 */
export interface AggregateStats {
  sites_total: number
  sites_ok: number
  sites_failed: number
  items: number
  /** 站点级明细（2026-11-30 新增，可选以兼容旧后端） */
  sites_detail?: AggregateSiteDetail[]
  /** 本地命中条数（新后端 `local_pdf_hits` 同批附加；旧后端无） */
  local_pdf_hits?: number
  /**
   * 本地检索状态（2026-12-29 P3-07/P2-08；`stats.local_pdf_state`）：
   * - ok：检索正常完成（命中可能为 0）；
   * - disabled：本地正文检索关闭；unavailable：本机数据库未就绪；
   * - timeout：检索超时（error=local_search_timeout）；error：检索失败（如 local_search_failed /
   *   local_search_settings_invalid）。
   * 旧后端无该字段（按兼容处理，走既有空态/命中逻辑）；非 ok 时 `local_pdf_hits` 仍为 []。
   */
  local_pdf_state?: LocalPdfState | null
  /** 本地正文索引覆盖率/B 作业状态（2026-12-29 新增；旧后端无，DB 异常为 null） */
  local_pdf_coverage?: LocalPdfCoverage | null
  /** R7 排序前后对比（新增可选字段）：位置变化的条目数 */
  rank_moved?: number
  /** R7 排序前后对比（新增可选字段）：头部是否易主（0/1） */
  rank_top_changed?: number
}

/** 本地检索状态码（后端闭集；类型放宽为 string 以兼容未来新增状态并安全降级） */
export type LocalPdfStateStatus = 'ok' | 'disabled' | 'unavailable' | 'timeout' | 'error'

/** 本地检索状态（`stats.local_pdf_state`）；error 为机器码，不直接作为 UI 文案 */
export interface LocalPdfState {
  status: LocalPdfStateStatus | string
  /** local_search_timeout / local_search_failed / local_search_settings_invalid / "" */
  error?: string
}

/** 聚合搜索成功响应（关闭时后端返回 409 + {"error": "..."}，不走本结构） */
export interface AggregateResponse {
  enabled: boolean
  query: string
  /** 输入形态（可选以兼容旧后端；新后端必回传） */
  query_kind?: AggregateQueryKind | string
  /** 编号形态规范化后的精确匹配键；keyword/mixed 保留原文 */
  normalized_query?: string
  /** 空结果/部分失败归因机器键 */
  reason?: AggregateReason | string
  elapsed_ms: number
  items: AggregateItem[]
  /**
   * 本地归档 PDF 正文命中（2026-12-27 新增，可选以兼容旧后端）。
   * 即使外部站点无结果，只要本字段非空页面就不能显示「没有结果」空状态。
   */
  local_pdf_hits?: LocalPdfHit[]
  sites: AggregateSite[]
  stats: AggregateStats
}

// ── 下载能力标注（GET /api/download/capabilities，v0.227.0 起）──
// 契约来源：docker/api/download.py 的 DownloadCapabilitiesResponse。
// `type` 是稳定机器键（full_text/metadata_only/requires_login/unsupported），
// 前端按它走 i18n 徽标；`reason` 只用于排查，不翻译。

/** 下载类型：全文可下 / 仅元数据 / 需登录 / 无适配器 */
export type DownloadCapabilityType = 'full_text' | 'metadata_only' | 'requires_login' | 'unsupported'

/** 单条标准的下载能力（`requires_hcno` 是 GB 全文的已知边界） */
export interface DownloadCapability {
  downloadable: boolean
  type: DownloadCapabilityType | string
  adapter: string
  reason: string
  requires_hcno?: boolean
}

/** 批量能力标注响应：标准号 → 能力（键即请求里的标准号，原样回显） */
export interface DownloadCapabilitiesResponse {
  capabilities: Record<string, DownloadCapability>
}

// ── 扫描 ──────────────────────────────────────────────
/** 扫描文件条目 */
export interface FileItem {
  name: string
  full_path: string
  size: number
  status: string
}

/** 扫描结果响应 */
export interface ScanResponse {
  run_id: string
  total: number
  pdf_count: number
  word_count: number
  dup_skipped: number
  skipped_dirs: number
  files: FileItem[]
}

// ── 文件浏览 ──────────────────────────────────────────

/** 文件/目录条目 */
export interface DirItem {
  name: string
  type: 'dir' | 'file'
  path: string
  size: number
}

/** 文件列表响应 */
export interface ListFilesResponse {
  path: string
  files: DirItem[]
}

// ── 下载 ──────────────────────────────────────────────

/** 单个下载结果 */
export interface DownloadResult {
  standard_number: string
  status: string
  saved_path: string
}

/** 批量下载统计 */
export interface DownloadStats {
  total: number
  success: number
  failed: number
  skipped: number
  skipped_exists: number
}

/** 批量下载响应 */
export interface DownloadResponse {
  stats: DownloadStats
  results: DownloadResult[]
}

// ── 用户 ──────────────────────────────────────────────

export interface User {
  id: number
  username: string
  role: string
}

export interface UserListResponse {
  users: User[]
}

// ── 公告 ──────────────────────────────────────────────

export interface AnnounceItem {
  announce_no: string
  announcement_title: string
  standard_count: number | null
  publish_date: string
  source_site: string
  /** ✅ #47: 标准类型，由后端从 source_site 映射，前端三栏分组使用 */
  standard_type: 'gb' | 'hb' | 'db' | 'other'
}

/** 公告响应包装 */
export interface AnnounceResponse {
  results: AnnounceItem[]
  /** 服务端分页元信息（2026-11-20 起；旧响应无此字段时按 results.length 兜底） */
  total?: number
  page?: number
  page_size?: number
}

// ── Phase 3: 公告详情 ──────────────────────────────────

export interface Announcement {
  id: number
  announce_no: string
  title: string
  publish_date: string
  source_url: string
  attachment_url: string
  site_name: string
  content: string
  source: string
  source_type: string
  parse_status: string
}

export interface AnnouncementRecord {
  id: number
  announcement_id: number
  announce_no: string
  row_index: number
  standard_number: string
  std_name: string
  implement_date: string | null
  expiry_date: string | null
  superseded_by: string | null
  status: 'draft' | 'pending_review' | 'approved' | 'rejected'
  confidence: number
  raw_text: string | null
  parser_engine: string | null
  source_type: string
  created_at: string
  updated_at: string
}

export interface AnnouncementDetail {
  announcement: Announcement
  records: AnnouncementRecord[]
  parse_status: 'pending' | 'parsing' | 'completed' | 'failed'
}

// ── 整理 ──────────────────────────────────────────────

export interface NormalizeResult {
  source_path: string
  new_filename: string
}

// ── 待确认 ────────────────────────────────────────────

/**
 * 待确认行（`GET /api/pending` 的 items 元素）。
 *
 * `in_local_index` / `source_known` / `reason_key` / `age_days` 是 0.255.0 起后端
 * **读侧计算字段**（不落库）：`source_known=false` ⇒ 前端显示「未知来源」（不要在 UI 里
 * 用 `source_site || 'STD'` 兜底）；`in_local_index=true` ⇒ 展示「本地已有」徽标。
 */
export interface PendingItem {
  id: number
  standard_number: string
  standard_name: string
  status: string
  source_site: string
  file_path: string
  /** 来源站点是否已知（后端按 `source_site` 是否为空计算；旧后端缺省） */
  source_known?: boolean
  /** 该标准号在 `file_index` 是否已有同号文件（与 data_reconcile 同口径） */
  in_local_index?: boolean
  /** 归一后的原因机器键：file_missing / archive_conflict / already_local / 阶段键 */
  reason_key?: string
  /** 距写入 pending 的天数（解析失败为 0） */
  age_days?: number
}

// ── 统计 ──────────────────────────────────────────────

export interface StatusStats {
  current: number
  expired: number
  pending: number
  upcoming: number
  [key: string]: number
}

// ── 设置 ──────────────────────────────────────────────

export interface Settings {
  version: string
  storage: {
    scan_paths?: string[]
    [key: string]: unknown
  }
  organize: Record<string, unknown>
  scan: Record<string, unknown>
  query: Record<string, unknown>
  appearance: {
    login_bg?: string
    [key: string]: unknown
  }
  login_bg_url?: string
  [key: string]: unknown
}

// ── 清理 ──────────────────────────────────────────────

export interface CleanResponse {
  cleaned: number
  removed: number
}

// ── 上传 ──────────────────────────────────────────────

export interface UploadResponse {
  url: string
  filename?: string
}

// ── 登录页背景图 ──────────────────────────────────────
// 对应公开接口 GET /api/login-background（无需登录态，仅暴露 url 单字段）

export interface LoginBackgroundResponse {
  url: string
}

// ── 站点配置 ──────────────────────────────────────────

/** Phase 3.1: 站点配置（对应 GET/PUT /api/settings/sites） */
export interface SiteConfig {
  name: string
  label: string
  url: string
  priority: number
  maxRequests: number
  dailyLimit: number
  coolingSeconds: number
  requestInterval?: number  // 单次查询间隔（秒），Phase 3.1 新增
  remainingQuota: number | null
  coolingRemaining: number | null
}

export interface SuccessResponse {
  ok?: boolean
  message?: string
  username?: string
  role?: string
  must_change_password?: boolean
}
