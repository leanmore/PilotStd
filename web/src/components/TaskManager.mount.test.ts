// TaskManager 挂载测试（P2-08）：真实 setup/loadTasks/子 Tab 切换
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { shallowMount, flushPromises } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import zhCN from '@/locales/zh-CN.json'
import TaskManager from './TaskManager.vue'

const { get, post } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))

vi.mock('@/api/http', () => ({ default: { get, post } }))
vi.mock('@/lib/storage', () => ({ getItem: () => null, setItem: vi.fn() }))

function makeI18n() {
  return createI18n({ legacy: false, locale: 'zh-CN', messages: { 'zh-CN': zhCN } })
}

const ButtonStub = {
  name: 'AppButton',
  props: ['label', 'icon', 'loading'],
  emits: ['click'],
  template: '<button @click="$emit(\'click\')"><slot />{{ label }}</button>',
}
const TableStub = { name: 'AppTable', template: '<div class="table-stub"><slot /></div>' }
const SelectStub = {
  name: 'AppSelectButton',
  props: ['modelValue', 'options'],
  emits: ['update:modelValue', 'change'],
  template: '<select class="select-stub"><option v-for="o in options" :key="o.value">{{ o.label }}</option></select>',
}
const EmptyStub = { name: 'Stub', template: '<div><slot /></div>' }

function mount() {
  return shallowMount(TaskManager, {
    global: {
      plugins: [makeI18n()],
      stubs: {
        AppButton: ButtonStub,
        AppTable: TableStub,
        AppSelectButton: SelectStub,
        AppDialog: EmptyStub,
        AppTag: EmptyStub,
        Tag: EmptyStub,
        ProgressBar: EmptyStub,
        Column: EmptyStub,
      },
    },
  })
}

describe('TaskManager mount (P2-08)', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    get.mockResolvedValue({ data: { items: [], total: 1 } })
    post.mockResolvedValue({ data: {} })
  })

  it('onMounted 调 /tasks 并显示总数', async () => {
    const wrapper = mount()
    await flushPromises()
    expect(get).toHaveBeenCalledWith('/tasks', {
      params: { page: 1, page_size: 30 },
      routeTag: '/settings',
    })
    expect(wrapper.text()).toContain('1')
  })

  it('切到管道历史 tab 调 /tasks/runs', async () => {
    const wrapper = mount()
    await flushPromises()
    const tabs = wrapper.findAllComponents(ButtonStub)
    await tabs[1].trigger('click')
    await flushPromises()
    expect(get).toHaveBeenCalledWith('/tasks/runs', { params: { page: 1, page_size: 20 } })
  })

  it('筛选失败状态时带 status 参数', async () => {
    const wrapper = mount()
    await flushPromises()
    const select = wrapper.findComponent(SelectStub)
    select.vm.$emit('update:modelValue', 'failed')
    select.vm.$emit('change')
    await flushPromises()
    expect(get).toHaveBeenLastCalledWith('/tasks', {
      params: { page: 1, page_size: 30, status: 'failed' },
      routeTag: '/settings',
    })
  })
})
