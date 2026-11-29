<script setup lang="ts">
defineOptions({ name: 'HomeView' })
import { onMounted, watch } from 'vue'
import { GridLayout, GridItem } from 'grid-layout-plus'
import { useDashboard } from '@/composables/useDashboard'
import { useIsMobile } from '@/composables/useViewport'
import { useAppStore } from '@/stores/app'
import AppButton from '@/components/ui/AppButton.vue'

const appStore = useAppStore()
const isMobile = useIsMobile()
const { layout, fetchLayout, handleLayoutUpdated, removeCard, saveLayoutToServer } = useDashboard()

// 桌面栅格几何：行高 + 纵向间距。移动端卡片堆叠按同一比例换算高度，
// 避免同一张卡片在桌面/手机上的长宽比差太多（图表类卡片依赖确定高度）。
const GRID_ROW_HEIGHT = 30
const GRID_MARGIN_X = 12
const GRID_MARGIN_Y = 12

/** 移动端卡片高度：vgl 实际高度 = h*rowHeight + (h-1)*marginY，与桌面同比例 */
function mobileCardHeight(h: number): number {
  return Math.max(160, h * (GRID_ROW_HEIGHT + GRID_MARGIN_Y) - GRID_MARGIN_Y)
}

onMounted(fetchLayout)

// ── grid-layout-plus v1.1.1 已知缺陷 workaround ──
// 动态切换 isDraggable 时库内部微任务调度器（he/Ze）与 Vue 响应式队列不同步，
// 导致 GridItem 的 interact.js 拖拽监听器未重新绑定。解锁时通过 [...layout] 克隆
// 数组强制 GridItem 重新挂载以触发 Ze() 重跑，目录下 k.value.draggable() 正确执行。
// V-10（2026-11-23 认领，原为无主 TODO）：grid-layout-plus workaround。
// 触发条件：grid-layout-plus 升级到 > 1.1.1 后重新评估；若仍复现则保留本段
// 并在 docs/debt/03-open.md V-10 补充「已复现」记录。当前版本 ^1.1.1。
watch(
  () => appStore.dashboardLocked,
  (locked, wasLocked) => {
    if (!locked && wasLocked) {
      layout.value = [...layout.value]
    }
    if (locked && !wasLocked) {
      saveLayoutToServer()
    }
  },
)
</script>

<template>
  <div class="dashboard-container">
    <div class="dashboard-body">
      <div class="main-area">
        <!-- 移动端（≤768px）：12 列栅格缩到 390px 宽会把每张卡挤成一条，改为单列卡片堆叠 -->
        <div v-if="isMobile" class="mobile-dashboard" data-testid="mobile-dashboard">
          <div
            v-for="item in layout"
            :key="item.i"
            class="mobile-card"
            :style="{ height: mobileCardHeight(item.h) + 'px' }"
          >
            <div class="card-wrapper">
              <AppButton v-if="!appStore.dashboardLocked" class="remove-btn" @click.stop="removeCard(item.i)"
  size="s"
  type="ghost"
  bare
>&times;</AppButton>
              <component :is="item.component" class="card-inner" :title-key="item.titleKey" />
            </div>
          </div>
        </div>
        <GridLayout
          v-else
          v-model:layout="layout"
          :col-num="12"
          :row-height="GRID_ROW_HEIGHT"
          :is-draggable="!appStore.dashboardLocked"
          :is-resizable="!appStore.dashboardLocked"
          :vertical-compact="true"
          :use-css-transforms="true"
          :margin="[GRID_MARGIN_X, GRID_MARGIN_Y]"
          class="dashboard-grid"
          @update:layout="handleLayoutUpdated"
        >
          <GridItem
            v-for="item in layout"
            :key="item.i"
            :i="item.i"
            :x="item.x"
            :y="item.y"
            :w="item.w"
            :h="item.h"
            :min-w="item.minW || 2"
            :min-h="item.minH || 4"
          >
            <div class="card-wrapper">
              <AppButton v-if="!appStore.dashboardLocked" class="remove-btn" @click.stop="removeCard(item.i)"
  size="s"
  type="ghost"
  bare
>&times;</AppButton>
              <component :is="item.component" class="card-inner" :title-key="item.titleKey" />
            </div>
          </GridItem>
        </GridLayout>
      </div>
    </div>
  </div>
</template>

<style scoped>
.dashboard-container { width: 100%; height: 100%; display: flex; flex-direction: column; box-sizing: border-box; }

/* 主体 */
.dashboard-body { flex: 1; min-height: 0; display: flex; }
.main-area { flex: 1; min-width: 0; padding: var(--space-16); box-sizing: border-box; overflow: auto; }

/* 卡片 */
.card-wrapper { position: relative; width: 100%; height: 100%; }
.card-inner { width: 100%; height: 100%; }

/* 移动端卡片堆叠：单列、整宽、按桌面栅格同比例换算的固定高度 */
.mobile-dashboard {
  display: flex;
  flex-direction: column;
  gap: var(--space-12);
}
.mobile-card { position: relative; }
/* 触屏没有 hover：删除按钮改为常显，否则解锁布局后无法移除卡片 */
.mobile-card .remove-btn { opacity: 1; }
/* semantic color — consistent across all themes */
/* TODO: [Design Debt] A-52 — #fff 无精确令牌，暂不替换，待定令牌后统一处理 */
/* TODO: [Design Debt] A-52 — rgba(239,68,68,0.85) 无精确令牌，暂不替换，待定令牌后统一处理 */
/* TODO: [Design Debt] A-52 — 22px 无精确令牌，暂不替换，待定令牌后统一处理 */
.remove-btn { position: absolute; top: 6px; right: 6px; z-index: 10; width: 22px; height: 22px; border-radius: 50%; border: none; background: rgba(239,68,68,0.85); color: #fff; font-size: var(--font-size-14); cursor: pointer; opacity: 0; transition: opacity 0.2s; display: flex; align-items: center; justify-content: center; }
.card-wrapper:hover .remove-btn { opacity: 1; }
.dashboard-grid { width: 100%; min-height: 400px; }
:deep(.vgl-item--placeholder) { background: linear-gradient(135deg, var(--primary-bg), transparent); opacity: 0.6; border-radius: var(--radius-lg); border: 2px dashed var(--primary-border); }
:deep(.vgl-item) { transition: box-shadow 250ms cubic-bezier(0.4, 0, 0.2, 1); border-radius: var(--radius-lg); }
:deep(.vgl-item--dragging) { box-shadow: var(--shadow-lg); z-index: 10; transform: rotate(2deg) scale(1.02); transition: none !important; }
:deep(.vgl-item__resizer) { z-index: 100 !important; pointer-events: auto !important; opacity: 0.3; transition: opacity 0.2s; }
:deep(.vgl-item:hover .vgl-item__resizer) { opacity: 1; }
:deep(.vgl-item__content) { cursor: grab; }
:deep(.vgl-item__content:active) { cursor: grabbing; }
</style>
