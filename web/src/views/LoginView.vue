<script setup lang="ts">
defineOptions({ name: 'LoginView' })
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useAppStore } from '@/stores/app'
import { login, getLoginBackground } from '@/api'
import { notifyAuthChanged, withAppBase } from '@/api/http'
import AppButton from '@/components/ui/AppButton.vue'
import AppInput from '@/components/ui/AppInput.vue'
import { FORCE_PASSWORD_CHANGE_PATH } from '@/constants/auth'

const { t } = useI18n()

const username = ref('')
const password = ref('')
const error = ref('')
const bgUrl = ref('')
const router = useRouter()
const route = useRoute()
const store = useAppStore()
// 改密成功后由强制改密页跳回 /login?password_changed=1；该参数只控制成功提示，不影响认证。
const passwordChanged = computed(() => route.query.password_changed === '1')

// 背景图两阶段加载（解耦 + 提前）：
// 阶段1 拉取背景图 URL —— 走公开接口 /api/login-background（白名单放行，无 token 可用），
//       不再依赖 admin-only 的 /api/settings（未登录 401 / 非 admin 403 导致背景图延迟或缺失）
// 阶段2 new Image() 预加载图片，onload 后才写入 bgUrl，避免渲染时闪空白
// 在 <script setup> 顶层立即执行，早于 onMounted，随组件创建即刻发起
async function loadBackground() {
  try {
    const { url } = await getLoginBackground()
    // file:// 为桌面端本地文件路径，浏览器无法加载，跳过
    if (!url || url.startsWith('file://')) return
    // #10：后端只返回站内绝对路径（如 /api/backgrounds/x.png），反代子路径部署需补应用基址
    const resolved = withAppBase(url)
    const img = new Image()
    img.onload = () => { bgUrl.value = resolved }
    img.onerror = () => console.warn('登录页背景图加载失败，使用默认背景', resolved) // i18n-allow: 开发者日志：背景图加载失败后回退默认背景
    img.src = resolved
  } catch (err) {
    console.warn('登录页背景图 URL 获取失败，使用默认背景', err) // i18n-allow: 开发者日志：背景图 URL 获取失败后回退默认背景
  }
}
void loadBackground()

async function submit() {
  try {
    const r = await login(username.value, password.value)
    // 登录成功后让“登录前发出”的在途请求失效，避免它们 401 时把页面踢回 /login
    notifyAuthChanged()
    const mustChange = Boolean(r.must_change_password)
    // 先写 flag 再置 loggedIn：避免 watcher 对 flagged 会话去拉会被后端 403 的偏好接口。
    store.mustChangePassword = mustChange
    store.loggedIn = true
    store.username = username.value
    store.role = r.role || 'user'
    router.push(mustChange ? FORCE_PASSWORD_CHANGE_PATH : '/')
  } catch { error.value = t('login.err_invalid') }
}
</script>

<template>
  <div class="login-page" :style="bgUrl ? { backgroundImage: `url(${bgUrl})`, backgroundSize: 'cover', backgroundPosition: 'center' } : {}">
    <div class="login-card">
      <div class="login-brand"><span class="brand-icon">&#9678;</span><h1>PilotStd</h1></div>
      <p v-if="passwordChanged" class="success" role="status">{{ t('auth.force_password.success_relogin') }}</p>
      <p class="hint">{{ t('login.hint') }}</p>
      <!-- name 属性必须保留：e2e（announce-pagination.mjs / audit-ui-behavior.spec.ts）依赖 input[name=username] -->
      <AppInput v-model="username" name="username" size="l" :placeholder="t('login.username')" class="login-input" @keyup.enter="submit" />
      <AppInput v-model="password" name="password" type="password" size="l" :placeholder="t('login.password')" class="login-input" style="margin-top:var(--space-8)" @keyup.enter="submit" />
<AppButton
        :label="t('login.submit_spaced')"
        native-type="submit"
        @click="submit"
        style="width:100%;margin-top:var(--space-8)"
        size="m"
        type="primary"
      />
      <p v-if="error" class="error">{{ error }}</p>
    </div>
  </div>
</template>

<style scoped>
/* 未配置背景图或加载失败时的默认渐变兜底 */
/* TODO: [Design Debt] A-52 — linear-gradient(135deg, #667eea 0%, #764ba2 100%) 无精确令牌，暂不替换，待定令牌后统一处理 */
.login-page { display: flex; justify-content: center; align-items: center; min-height: 100vh; background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); }
/* TODO: [Design Debt] A-52 — 44px 36px 无精确令牌，暂不替换，待定令牌后统一处理 */
.login-card { width: 340px; padding: 44px 36px; background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius-lg); text-align: center; }
.login-brand { display: flex; align-items: center; justify-content: center; gap: var(--space-8); margin-bottom: var(--space-4); }
.brand-icon { color: var(--accent); font-size: var(--font-size-22); }
.login-brand h1 { font-size: var(--font-size-20); font-weight: var(--font-weight-semibold); color: var(--text-heading); }
/* 布局只留尺寸/间距；输入框的四态与内边距由 <AppInput size="l"> 承担（ui-system.md §11.4） */
.login-input { width: 100%; margin-top: var(--space-12); box-sizing: border-box; }
.error { color: var(--danger); font-size: var(--font-size-13); margin-top: var(--space-8); }
.success { color: var(--success-text); font-size: var(--font-size-13); margin-bottom: var(--space-8); }
</style>
