// web/src/utils/queryKind.ts — 聚合搜索输入形态的轻量识别（仅聚合页使用）
//
// 与后端 `pilotstd/query/aggregation_input.detect_query_input` 同口径：
//   - number：整段输入就是一个标准号（如 `GB/T 1.1-2020`、`gb/t1.1-2020`）；
//   - mixed：名称/关键词与标准号混在一起（如 `压力容器 GB/T 48564-2026`）；
//   - keyword：解析不出标准号（名称/主题词）。
//
// 前端只是搜索框提示的启发式（后端响应里的 `query_kind` 才是权威契约），
// 因此用「中文剥离 + ASCII 片段形态」判定，不重复后端的标准号解析器。

/** 输入形态（与后端 `query_kind` 同枚举） */
export type QueryKind = 'number' | 'keyword' | 'mixed'

/** 中文字符（CJK 统一表意文字） */
const CJK_RE = /[\u3400-\u9fff]/
const CJK_GLOBAL_RE = /[\u3400-\u9fff]/g
/** 编号词元：字母/数字开头，可含 / . : - 分隔 */
const TOKEN_RE = /^[A-Za-z0-9][A-Za-z0-9/.:-]*$/
/** 纯分隔符词元（`GB/T 1.1 - 2020` 里的 `-`） */
const SEPARATOR_RE = /^[-/.:]+$/
/** 像代码的纯字母词元：全大写短词（GB/MSS/SP） */
const CODE_WORD_RE = /^[A-Z][A-Z0-9]{0,5}$/

/** ASCII 片段是否「只由标准号构成」：GB/T 1.1-2020 / MSS SP 55-2006 / gb/t 1.1 - 2020 */
function looksLikeNumberOnly(asciiText: string): boolean {
  // 纯分隔符词元（`GB/T 1.1 - 2020` 的 `-`）不计入词元数
  const tokens = asciiText.split(/\s+/).filter(token => token && !SEPARATOR_RE.test(token))
  if (!tokens.length || tokens.length > 3) return false
  let hasDigit = false
  let hasLetter = false
  for (const token of tokens) {
    if (!TOKEN_RE.test(token)) return false
    if (/\d/.test(token)) {
      hasDigit = true
      hasLetter = hasLetter || /[A-Za-z]/.test(token)
      continue
    }
    if (!/[A-Za-z]/.test(token)) continue
    hasLetter = true
    // 无数字的纯字母词元只接受「像代码」的：含分隔符（GB/T）或全大写短词（MSS/SP）；
    // 小写单词（design/pressure）说明是名称，不构成纯编号。
    if (!/[\/.:-]/.test(token) && !CODE_WORD_RE.test(token)) return false
  }
  return hasDigit && hasLetter
}

/** 识别输入形态：空串/解析不出编号 → keyword */
export function detectQueryKind(raw: string): QueryKind {
  const text = (raw ?? '').trim()
  if (!text) return 'keyword'
  const hasCjk = CJK_RE.test(text)
  // 剥离中文后看 ASCII 部分：名称（中文）+ 编号 ⇒ mixed
  const asciiText = text.replace(CJK_GLOBAL_RE, ' ').trim()
  if (!asciiText) return 'keyword'
  if (looksLikeNumberOnly(asciiText)) return hasCjk ? 'mixed' : 'number'
  // 英文名称 + 编号（如 `GB/T 1.1-2020 design`）同样算混合
  return /[A-Za-z]/.test(asciiText) && /\d/.test(asciiText) ? 'mixed' : 'keyword'
}
