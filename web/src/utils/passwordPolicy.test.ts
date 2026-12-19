import { describe, expect, it } from 'vitest'
import en from '@/locales/en.json'
import zhCN from '@/locales/zh-CN.json'
import zhTW from '@/locales/zh-TW.json'
import { passwordPolicyIssue } from './passwordPolicy'

describe('passwordPolicyIssue 与后端 _validate_password 同序', () => {
  it.each([
    ['abc', 'password_too_short'],
    ['abcdefgh', 'password_need_digit'],
    ['12345678', 'password_need_letter'],
    ['abcd1234', null],
    ['较长密码abc1', null],
  ])('%s → %s', (password, expected) => {
    expect(passwordPolicyIssue(password)).toBe(expected)
  })

  it('三语均有三条提示，长度/字母/数字文案不与后端语义冲突', () => {
    for (const messages of [en, zhCN, zhTW]) {
      expect(messages.register.password_too_short).toContain('8')
      expect(messages.register.password_need_letter).toBeTruthy()
      expect(messages.register.password_need_digit).toBeTruthy()
    }
    expect(en.register.password_need_letter).toContain('letter')
    expect(en.register.password_need_digit).toContain('digit')
    expect(zhCN.register.password_need_letter).toContain('字母')
    expect(zhCN.register.password_need_digit).toContain('数字')
  })
})
