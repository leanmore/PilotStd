<script setup lang="ts">
// OBS-08 强制改密页：DB 标记为 1 的会话由后端强制拦截，本页只提供改密与退出，不提供跳过/稍后入口。
defineOptions({ name: 'ForcePasswordChangeView' })
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { changePassword } from '@/api/auth'
import http, { notifyAuthChanged } from '@/api/http'
import { useAppStore } from '@/stores/app'
import AppButton from '@/components/ui/AppButton.vue'
import AppInput from '@/components/ui/AppInput.vue'
import { passwordPolicyIssue } from '@/utils/passwordPolicy'

const { t } = useI18n()
const router = useRouter()
const store = useAppStore()

const oldPassword = ref('')
const newPassword = ref('')
const confirmPassword = ref('')
const error = ref('')
const submitting = ref(false)
const loggingOut = ref(false)

async function submit() {
  // 防重复提交：改密成功会撤销全部会话，第二次请求只会得到 401 并覆盖成功提示。
  if (submitting.value) return
  error.value = ''
  // 必填校验先于策略校验：缺失旧密码无法验证身份，也避免把空串误报为长度不足。
  if (!oldPassword.value || !newPassword.value || !confirmPassword.value) {
    error.value = t('auth.force_password.err_required')
    return
  }
  // 与后端 _validate_password 同序同规则（passwordPolicy.ts 是唯一前端真相源），不额外放宽/收紧。
  const policyIssue = passwordPolicyIssue(newPassword.value)
  if (policyIssue) {
    error.value = t(`register.${policyIssue}`)
    return
  }
  // 两次输入必须一致，避免用户因手误把新密码设成未预期的值。
  if (newPassword.value !== confirmPassword.value) {
    error.value = t('auth.force_password.err_mismatch')
    return
  }
  submitting.value = true
  try {
    await changePassword(oldPassword.value, newPassword.value)
    // 后端 change_password 已清除 flag=0 并撤销该用户全部会话（含当前）；本地同步清态后回登录页重新认证。
    notifyAuthChanged()
    store.clearUser()
    await router.push({ path: '/login', query: { password_changed: '1' } })
  } catch {
    // 400=旧密码错误或后端策略拒绝；后端 detail 仅 zh-CN，本页用三语本地化的合并提示覆盖该分支。
    error.value = t('auth.force_password.err_rejected')
  } finally {
    submitting.value = false
  }
}

async function logout() {
  if (loggingOut.value) return
  loggingOut.value = true
  try {
    await http.post('/logout', undefined, { skipGlobalAuthRedirect: true })
  } catch { // 服务端登出失败也必须清本地状态并回登录页，否则用户会被困在强制改密页。
  }
  notifyAuthChanged()
  store.clearUser()
  loggingOut.value = false
  await router.push('/login')
}
</script>

<template>
  <div class="force-page">
    <div class="force-card">
      <div class="force-brand"><span class="brand-icon">&#9678;</span><h1>PilotStd</h1></div>
      <h2 class="force-title">{{ t('auth.force_password.title') }}</h2>
      <p class="force-hint">{{ t('auth.force_password.hint') }}</p>
      <form class="force-form" @submit.prevent="submit">
        <AppInput
          v-model="oldPassword"
          name="old_password"
          type="password"
          size="l"
          autocomplete="current-password"
          :aria-label="t('auth.force_password.old_password')"
          :placeholder="t('auth.force_password.old_password')"
        />
        <AppInput
          v-model="newPassword"
          name="new_password"
          type="password"
          size="l"
          autocomplete="new-password"
          :aria-label="t('auth.force_password.new_password')"
          :placeholder="t('auth.force_password.new_password')"
        />
        <AppInput
          v-model="confirmPassword"
          name="confirm_password"
          type="password"
          size="l"
          autocomplete="new-password"
          :aria-label="t('auth.force_password.confirm_password')"
          :placeholder="t('auth.force_password.confirm_password')"
        />
        <p class="force-policy">{{ t('auth.force_password.policy_hint') }}</p>
        <p v-if="error" class="force-error" role="alert">{{ error }}</p>
        <AppButton
          :label="t('auth.force_password.submit')"
          native-type="submit"
          :loading="submitting"
          :disabled="loggingOut"
          block
          size="m"
          type="primary"
        />
      </form>
      <AppButton
        class="force-logout"
        :label="t('auth.force_password.logout')"
        :loading="loggingOut"
        :disabled="submitting"
        block
        size="m"
        type="secondary"
        @click="logout"
      />
    </div>
  </div>
</template>

<style scoped>
.force-page {
  display: flex;
  justify-content: center;
  padding: var(--space-40) var(--space-16);
}
.force-card {
  /* 组件局部布局令牌：此处是唯一消费点，复用全局主题令牌反而引入无语义宽度变量。 */
  --force-card-width: 420px;
  width: min(var(--force-card-width), 100%);
  padding: var(--space-32);
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  box-sizing: border-box;
}
.force-brand { display: flex; align-items: center; justify-content: center; gap: var(--space-8); }
.brand-icon { color: var(--accent); font-size: var(--font-size-22); }
.force-brand h1 { margin: var(--space-2); font-size: var(--font-size-20); font-weight: var(--font-weight-semibold); color: var(--text-heading); }
.force-title { margin: var(--space-16) 0 var(--space-8); text-align: center; font-size: var(--font-size-17); color: var(--text-heading); }
.force-hint { margin: 0 0 var(--space-16); text-align: center; font-size: var(--font-size-13); color: var(--text-dim); }
.force-form { display: flex; flex-direction: column; gap: var(--space-12); }
.force-policy { margin: var(--space-4) 0 0; font-size: var(--font-size-12); color: var(--text-dim); }
.force-error { margin: var(--space-4) 0 0; font-size: var(--font-size-13); color: var(--danger); }
.force-logout { margin-top: var(--space-12); }
</style>
