// historyTime：新 ISO 记录按当前 locale 显示；旧格式化字符串与非法值原样返回。
import { describe, expect, it } from 'vitest'
import { formatHistoryTime } from './historyTime'

const ISO = new Date(2026, 10, 29, 12, 0, 0).toISOString()

describe('formatHistoryTime', () => {
  it('ISO 时间点按当前 locale 格式化为不同语言文本', () => {
    expect(formatHistoryTime(ISO, 'zh-CN')).toBe(new Date(ISO).toLocaleString('zh-CN'))
    expect(formatHistoryTime(ISO, 'en')).toBe(new Date(ISO).toLocaleString('en'))
    expect(formatHistoryTime(ISO, 'zh-TW')).toBe(new Date(ISO).toLocaleString('zh-TW'))
    expect(formatHistoryTime(ISO, 'zh-CN')).not.toBe(formatHistoryTime(ISO, 'en'))
  })

  it.each([
    '2026-11-09 21:00:00',
    '11/9/2026, 9:00:00 PM',
    '2026/11/9 下午9:00:00',
    '2026-11-09',
    '2026',
  ])('旧格式化时间原样返回，不误解析：%s', (legacy) => {
    expect(formatHistoryTime(legacy, 'zh-CN')).toBe(legacy)
    expect(formatHistoryTime(legacy, 'en')).toBe(legacy)
  })

  it('形态像 ISO 但日期无效时原样返回，不显示 Invalid Date', () => {
    const bad = '2026-13-40T99:99:99Z'
    expect(formatHistoryTime(bad, 'zh-CN')).toBe(bad)
  })

  it('空值与非字符串返回空串，不抛错', () => {
    expect(formatHistoryTime('', 'zh-CN')).toBe('')
    expect(formatHistoryTime(null, 'zh-CN')).toBe('')
    expect(formatHistoryTime(undefined, 'en')).toBe('')
    expect(formatHistoryTime(12345, 'en')).toBe('')
  })
})
