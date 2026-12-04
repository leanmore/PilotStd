/**
 * 标准号解析为结构化字段（回落方案，仅当 scan 结果中无 logical_code/number/year 时使用）
 * @example "GB/T 19001—2020" → { logical_code: "GB/T", number: 19001, year: 2020 }
 *
 * v0.265.0 与后端 `core/std_code_alias.py` 最小对齐：
 * - 支持多段前缀（`BS EN 1092.1-2018`、`ANSI API 610-2004`）——此前只认单段前缀，回落解析失败；
 * - 已知别名归一到 canonical 代号（`ANSI/API`/`ANSI API`/`API STD` → `API`、
 *   `NBSHT` → `NB/SH/T`、`JBZQ` → `JB/ZQ`、`TCCSAS` → `T/CCSAS`）；
 * - 其余边界（大小写/全角/无年份/贪心边界）保持原行为，不在前端扩大解析范围。
 */
const ALIAS_CANONICAL: Record<string, string> = {
  'ANSI/API': 'API',
  'ANSI API': 'API',
  'API STD': 'API',
  'API SPEC': 'API',
  NBSHT: 'NB/SH/T',
  JBZQ: 'JB/ZQ',
  TCCSAS: 'T/CCSAS',
}

export function parseStandardNumber(stdNum: string): {
  logical_code: string; number: number; year: number
} | null {
  if (!stdNum) return null

  // 匹配模式：字母前缀（允许空格分隔的多段）+ 空格 + 数字 + 分隔符(—/-/:) + 四位年份
  // 覆盖：GB/T 19001—2020、GB 12345-2020、ISO 9001:2015、DB31/T 123—2022、
  //       BS EN 1092.1-2018、ANSI API 610-2004
  const match = stdNum.match(/^([A-Z][A-Z0-9/]+(?:\s+[A-Z][A-Z0-9/]*)*)\s*(\d+(?:\.\d+)?)\s*[—\-:]\s*(\d{4})$/)
  if (!match) return null

  const number = parseInt(match[2], 10)
  const year = parseInt(match[3], 10)

  if (isNaN(number) || isNaN(year)) return null

  const code = match[1].trim()
  return {
    logical_code: ALIAS_CANONICAL[code] ?? code,
    number,
    year,
  }
}
