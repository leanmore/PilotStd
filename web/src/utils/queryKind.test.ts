// queryKind.test.ts — 聚合搜索输入形态提示的启发式（仅聚合页）
//
// 与后端 `query_kind` 同口径的常见输入矩阵：标准号 → 精确查询提示；
// 名称/关键词 → 关键词提示；名称+编号混合 → 混合提示。
import { describe, expect, it } from 'vitest'
import { detectQueryKind } from './queryKind'

describe('detectQueryKind 输入形态识别', () => {
  it('标准号形态 → number（含大小写/紧凑/分隔符变体）', () => {
    for (const text of [
      'GB/T 1.1-2020',
      'gb/t1.1-2020',
      'gb/t 1.1 - 2020',
      'GB 50011',
      'DB50/T 950-2026',
      'ISO 9001:2015',
      'MSS SP 55-2006',
      'ASME VIII.1-2021',
    ]) {
      expect(detectQueryKind(text), text).toBe('number')
    }
  })

  it('名称/关键词形态 → keyword（含英文、纯数字片段、空串）', () => {
    for (const text of ['压力容器', 'Pressure vessel', '1.1', 'GB', '2020', '']) {
      expect(detectQueryKind(text), text).toBe('keyword')
    }
  })

  it('名称 + 编号混合形态 → mixed（中文前置/后置、英文尾随）', () => {
    for (const text of [
      'GB/T 1.1-2020 压力容器',
      '压力容器 GB/T 1.1-2020',
      'GB 50011 建筑抗震设计规范',
      'GB/T 1.1-2020 design',
      '压力容器GB/T1.1-2020',
    ]) {
      expect(detectQueryKind(text), text).toBe('mixed')
    }
  })

  it('前后空白不影响判定', () => {
    expect(detectQueryKind('  GB/T 1.1-2020  ')).toBe('number')
    expect(detectQueryKind('  压力容器  ')).toBe('keyword')
  })
})
