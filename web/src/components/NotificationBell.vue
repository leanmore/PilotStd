<script setup lang="ts">
defineOptions({ name: 'NotificationBell' })
// 文案全部走 i18n（notification.bell.*），不硬编码中文
import { nextTick, ref, computed } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import Popover from 'primevue/popover'
import Divider from 'primevue/divider'
import { useNotification } from '@/composables/useNotification'
import AppButton from '@/components/ui/AppButton.vue'

const router = useRouter()
const { t, locale } = useI18n()
const { messages, markAsRead } = useNotification()
const emit = defineEmits<{ (e: 'popover-show'): void; (e: 'popover-hide'): void }>()
const popoverRef = ref<InstanceType<typeof Popover> | null>(null)

// 同一事件会按启用渠道各写一条 notification_log；铃铛按“事件”展示，不展示渠道副本。
const eventKey = (m: { event_type: string; standard_number?: string | null; sent_at: string; title: string; body: string }) =>
  [m.event_type, m.standard_number || '', m.sent_at, m.title, m.body].join('|')

const recentMessages = computed(() => {
  const seen = new Set<string>()
  return messages.value
    .filter((m) => {
      const key = eventKey(m)
      if (seen.has(key)) return false
      seen.add(key)
      return true
    })
    .slice(0, 10)
})

// 角标也按事件去重，避免“两个渠道 = 两条未读”的虚高
const bellUnreadCount = computed(() => {
  const seen = new Set<string>()
  return messages.value.filter((m) => {
    if (m.is_read) return false
    const key = eventKey(m)
    if (seen.has(key)) return false
    seen.add(key)
    return true
  }).length
})

const formatTime = (isoString: string) => {
  const date = new Date(isoString)
  const now = new Date()
  const diff = now.getTime() - date.getTime()
  if (diff < 60000) return t('notification.bell.just_now')
  if (diff < 3600000) return t('notification.bell.minutes_ago', { n: Math.floor(diff / 60000) })
  if (diff < 86400000) return t('notification.bell.hours_ago', { n: Math.floor(diff / 3600000) })
  return date.toLocaleDateString(locale.value)
}

const togglePopover = (event: Event) => {
  popoverRef.value?.toggle(event)
}

const handleItemClick = async (msg: { id?: number; is_read?: boolean; link_url?: string; event_type: string; standard_number?: string | null; sent_at: string; title: string; body: string }) => {
  if (!msg.is_read) {
    // 同一事件的其他渠道副本一并标记，否则刷新后仍会以未读副本出现
    const key = eventKey(msg)
    const siblings = messages.value.filter((m) => !m.is_read && eventKey(m) === key)
    await Promise.all(siblings.map((m) => markAsRead(m.id)))
  }
  router.push({
    path: '/notification-logs',
    query: { highlight: String(msg.id) },
  })
  popoverRef.value?.hide()
}

const markAllAsRead = async () => {
  await markAsRead()
  // 标记后 badge/按钮状态变化会触发 PrimeVue Popover 重排；等 DOM 更新后按当前触发器重新对齐，
  // 否则弹层会停留在旧坐标（用户反馈：点击已读后通知栏偏到页面左侧）。
  await nextTick()
  const popover = popoverRef.value as unknown as { alignOverlay?: () => void } | null
  popover?.alignOverlay?.()
}

const goToLogs = () => {
  router.push('/notification-logs')
  popoverRef.value?.hide()
}
</script>

<template>
  <div class="notification-bell">
    <AppButton
      :icon="bellUnreadCount > 0 ? 'pi pi-bell' : 'pi pi-bell'"
      :badge="bellUnreadCount > 0 ? String(bellUnreadCount) : undefined"
      badge-severity="danger"
      @click="togglePopover"
      :aria-label="t('notification.bell.title')"
      size="m"
      :type="bellUnreadCount > 0 ? 'primary' : 'secondary'"
      rounded
    />

    <Popover ref="popoverRef" class="notification-popover" @show="emit('popover-show')" @hide="emit('popover-hide')">
      <div class="notification-dropdown">
        <div class="dropdown-header">
          <span class="header-title">{{ t('notification.bell.title') }}</span>
          <AppButton
            v-show="bellUnreadCount > 0"
            class="mark-all-button"
            :label="t('notification.bell.mark_all_read')"
            @click="markAllAsRead"
            size="s"
            type="ghost"
          />
        </div>
        <Divider class="header-divider" />
        <div class="dropdown-list">
          <div
            v-for="msg in recentMessages"
            :key="msg.id || msg.sent_at"
            class="notification-item"
            :class="{ unread: !msg.is_read, read: msg.is_read, warning: msg.level === 'warning', error: msg.level === 'error' }"
            @click="handleItemClick(msg)"
          >
            <div v-if="!msg.is_read" class="item-dot"></div>
            <div class="item-content">
              <div class="item-title">{{ msg.title }}</div>
              <div class="item-body" :title="msg.body">{{ msg.body }}</div>
              <div class="item-time">{{ formatTime(msg.sent_at) }}</div>
            </div>
          </div>
          <div v-if="recentMessages.length === 0" class="empty-state">
            {{ t('notification.bell.empty') }}
          </div>
        </div>
        <Divider class="footer-divider" />
        <div class="dropdown-footer">
          <AppButton
            :label="t('notification.bell.view_all')"
            @click="goToLogs"
            size="s"
            type="ghost"
          />
        </div>
      </div>
    </Popover>
  </div>
</template>

<style scoped>
.notification-bell {
  display: inline-flex;
  align-items: center;
  /* 固定锚点宽度：badge 从有到无时按钮不能变窄，否则 PrimeVue Popover 会向左重算 */
  width: 2.5rem;
  justify-content: center;
}

.notification-bell :deep(.p-button) {
  width: 2.5rem;
  min-width: 2.5rem;
  justify-content: center;
}

.notification-dropdown {
  display: flex;
  flex-direction: column;
  background: var(--surface);
  border-radius: var(--ds-radius-md);
  /* 固定宽度：标记全部已读时按钮显隐不能改变弹层宽度，否则 PrimeVue 会重算位置并“跳”到左边 */
  width: 360px;
  max-width: min(400px, calc(100vw - 32px));
}

.dropdown-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: var(--space-12) var(--space-16);
}

.header-title {
  font-weight: var(--font-weight-semibold);
  font-size: var(--font-size-14);
}

.header-divider,
.footer-divider {
  margin: 0;
}

.dropdown-list {
  flex: 1;
  overflow-y: auto;
  max-height: 320px;
}

.notification-item {
  display: flex;
  align-items: flex-start;
  padding: var(--space-10) var(--space-16);
  cursor: pointer;
  border-bottom: 1px solid var(--border);
  transition: background 0.2s;
}

.notification-item:hover {
  background: var(--selected);
}

.notification-item.warning .item-dot { background: var(--warning); }
.notification-item.error .item-dot { background: var(--danger); }
.notification-item.unread {
  background: var(--primary-bg);
}

.notification-item.read {
  opacity: 0.65;
}

.item-dot {
  width: 8px;
  /* TODO: [Design Debt] A-52 — `height: 8px` 无对应尺寸令牌（状态圆点），暂不替换，待定令牌后统一处理 */
  height: var(--size-8);
  border-radius: 50%;
  background: var(--primary);
  margin-right: var(--space-12);
  margin-top: var(--space-6);
  flex-shrink: 0;
}

.item-content {
  flex: 1;
  min-width: 0;
}

.item-title {
  font-weight: var(--font-weight-medium);
  font-size: var(--font-size-14);
  color: var(--text);
}

.item-body {
  font-size: var(--font-size-13);
  color: var(--text-secondary);
  margin-top: var(--space-2);
  /* 标准号+名称较长：最多两行，悬停看完整正文 */
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  overflow-wrap: anywhere;
}

.item-time {
  font-size: var(--font-size-12);
  color: var(--text-secondary);
  margin-top: var(--space-4);
}

.empty-state {
  padding: var(--space-40) var(--space-20);
  text-align: center;
  color: var(--text-secondary);
}

.dropdown-footer {
  padding: var(--space-8) var(--space-16);
  text-align: center;
}
</style>
