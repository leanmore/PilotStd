/** 与 docker/users.py::_validate_password 同序的密码强度规则：先长度，再字母、数字。 */
export type PasswordPolicyIssue = 'password_too_short' | 'password_need_letter' | 'password_need_digit'

export const MIN_PASSWORD_LENGTH = 8 // 与后端 MIN_PASSWORD_LEN=8 同步；仅用于与后端同序规则，不放宽。

export function passwordPolicyIssue(password: string): PasswordPolicyIssue | null {
  // 长度口径与后端 MIN_PASSWORD_LEN 一致；不在这里做 trim，密码按原样计长。
  if (password.length < MIN_PASSWORD_LENGTH) return 'password_too_short'
  // Python str.isalpha()/isdigit() 包含 Unicode 字母/数字；用 Unicode 属性保持跨端同口径。
  if (!/\p{L}/u.test(password)) return 'password_need_letter'
  if (!/\p{Nd}/u.test(password)) return 'password_need_digit' // 仅缺数字才报数字缺失，避免提前误报长度/字母。
  return null
}
