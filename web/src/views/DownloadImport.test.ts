// DownloadImport 测试（Q24 手动导入下载列表）
//
// 契约：文本域一行一个标准号；空输入时提交按钮禁用；提交后按 valid/invalid/duplicates
// 统计并渲染下载结果；无效条目可展开/收起；清空按钮同时清输入与结果；上传文件把内容追加到文本域。
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import PrimeVue from 'primevue/config'
import zhCN from '@/locales/zh-CN.json'
import zhTW from '@/locales/zh-TW.json'
import en from '@/locales/en.json'
import { postDownloadImport } from '@/api/download'
import DownloadImport from './DownloadImport.vue'

vi.mock('@/api/download', () => ({ postDownloadImport: vi.fn() }))

type ImportResult = {
  valid: string[]; invalid: string[]; duplicates: string[]; total: number
  success: number; failed: number; skipped: number
  results: Array<{ standard_number: string; standard_name: string; status: string; saved_path: string; error: string }>
}

function makeResult(over: Partial<ImportResult> = {}): ImportResult {
  return {
    valid: ['GB/T 1', 'ISO 9001'], invalid: ['BAD-1'], duplicates: ['GB/T 1'],
    total: 4, success: 2, failed: 0, skipped: 0,
    results: [{ standard_number: 'GB/T 1', standard_name: '标准一', status: 'success', saved_path: '/s/1.pdf', error: '' }],
    ...over,
  }
}

function mountView(locale = 'zh-CN') {
  return mount(DownloadImport, {
    global: {
      plugins: [
        PrimeVue,
        createI18n({
          legacy: false,
          locale,
          messages: { 'zh-CN': zhCN, 'zh-TW': zhTW, en },
        }),
      ],
      stubs: { AppTable: true, Column: true },
    },
  })
}

function button(wrapper: ReturnType<typeof mount>, label: string) {
  return wrapper.findAll('button').find((b) => b.text().includes(label))
}

function fileInput(wrapper: ReturnType<typeof mount>) {
  return wrapper.find('input[type="file"]')
}

describe('DownloadImport 手动导入', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(postDownloadImport).mockResolvedValue({ data: makeResult() } as never)
  })

  it('初始状态：提交按钮禁用、无结果区', async () => {
    const wrapper = mountView()
    expect(wrapper.text()).toContain('手动导入下载列表')
    expect(button(wrapper, '提交下载')!.attributes('disabled')).toBeDefined()
    expect(wrapper.find('.result-area').exists()).toBe(false)
  })

  it('提交时把文本域原文传给 postDownloadImport，并渲染三档统计', async () => {
    const wrapper = mountView()
    await wrapper.find('textarea').setValue('GB/T 1\nISO 9001')
    await button(wrapper, '提交下载')!.trigger('click')
    await flushPromises()

    expect(postDownloadImport).toHaveBeenCalledWith('GB/T 1\nISO 9001')
    expect(wrapper.find('.result-area').exists()).toBe(true)
    const text = wrapper.text()
    expect(text).toContain('有效')
    expect(text).toContain('无效')
    expect(text).toContain('重复')
    expect(text).toContain('下载结果')
  })

  it('无效条目默认收起，点击后展开列表再收起', async () => {
    const wrapper = mountView()
    await wrapper.find('textarea').setValue('GB/T 1')
    await button(wrapper, '提交下载')!.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('查看无效条目 (1)')
    expect(wrapper.text()).not.toContain('BAD-1')
    await button(wrapper, '查看无效条目')!.trigger('click')
    expect(wrapper.text()).toContain('BAD-1')
    expect(wrapper.text()).toContain('收起无效条目')
    await button(wrapper, '收起无效条目')!.trigger('click')
    expect(wrapper.text()).not.toContain('BAD-1')
  })

  it('无下载明细（results 为空）时不渲染结果表格标题', async () => {
    vi.mocked(postDownloadImport).mockResolvedValue({ data: makeResult({ results: [] }) } as never)
    const wrapper = mountView()
    await wrapper.find('textarea').setValue('GB/T 1')
    await button(wrapper, '提交下载')!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).not.toContain('下载结果')
  })

  it('清空按钮同时清空输入与结果', async () => {
    const wrapper = mountView()
    await wrapper.find('textarea').setValue('GB/T 1')
    await button(wrapper, '提交下载')!.trigger('click')
    await flushPromises()
    await button(wrapper, '清空')!.trigger('click')

    expect((wrapper.find('textarea').element as HTMLTextAreaElement).value).toBe('')
    expect(wrapper.find('.result-area').exists()).toBe(false)
  })

  it('接口失败只清空结果，不抛异常（提交按钮恢复可用）', async () => {
    vi.mocked(postDownloadImport).mockRejectedValue(new Error('500'))
    const wrapper = mountView()
    await wrapper.find('textarea').setValue('GB/T 1')
    await button(wrapper, '提交下载')!.trigger('click')
    await flushPromises()

    expect(wrapper.find('.result-area').exists()).toBe(false)
    expect(button(wrapper, '提交下载')!.attributes('disabled')).toBeUndefined()
  })

  it('上传 CSV/TXT：按行 trim、去空行后追加到文本域', async () => {
    class FakeFileReader {
      // 借用 lib 的 onload 签名（参数名不落进本文件，避免 no-unused-vars 误报）
      onload: FileReader['onload'] = null
      readAsText() {
        this.onload?.({ target: { result: 'GB/T 2\n\n  ISO 9001  \n' } } as ProgressEvent<FileReader>)
      }
    }
    vi.stubGlobal('FileReader', FakeFileReader)
    const wrapper = mountView()
    const vm = wrapper.vm as unknown as { handleFileUpload: () => void }
    const input = { files: [new File(['x'], 'list.txt')], value: 'C:/list.txt' }
    vm.handleFileUpload({ target: input } as unknown as Event)
    await flushPromises()

    expect((wrapper.find('textarea').element as HTMLTextAreaElement).value).toBe('GB/T 2\nISO 9001')
    expect(input.value).toBe('')
  })

  it('提交失败：展示错误提示，不静默（D-8 回归）', async () => {
    vi.mocked(postDownloadImport).mockRejectedValue({ response: { data: { detail: '文件格式不支持' } } })
    const wrapper = mountView()
    await flushPromises()

    await wrapper.find('textarea').setValue('GB/T 1-2020')
    await wrapper.findAll('button').find((b) => b.text().includes('提交'))!.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('文件格式不支持')
  })
})

// 缺陷回归：原生 <input type="file"> 的按钮/空态文案由浏览器语言决定（"Browse…" /
// "No file selected."），无法 i18n。修复=隐藏原生控件 + i18n 的 AppButton 触发 click()，
// 文件名/空态由 t() 受控渲染。
describe('DownloadImport 自定义文件选择控件（i18n）', () => {
  // FileReader 是异步回调；测试用同步假实现，避免依赖 jsdom 的读取时序
  class FakeFileReader {
    onload: FileReader['onload'] = null
    readAsText() {
      this.onload?.({ target: { result: 'GB/T 2\n\n  ISO 9001  \n' } } as ProgressEvent<FileReader>)
    }
  }

  beforeEach(() => {
    vi.stubGlobal('FileReader', FakeFileReader)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  function selectFile(wrapper: ReturnType<typeof mount>, file: File) {
    const input = fileInput(wrapper)
    Object.defineProperty(input.element, 'files', { value: [file], configurable: true })
    return input.trigger('change')
  }

  it('隐藏原生 file input，不再暴露浏览器默认文案；按钮与空态走 i18n', () => {
    const wrapper = mountView()
    const input = fileInput(wrapper)

    expect(input.exists()).toBe(true)
    // hidden 属性（UA 样式 display:none）——不写内联 style，避免触发 G-055 视觉字面量
    expect(input.attributes('hidden')).toBeDefined()
    const text = wrapper.text()
    expect(button(wrapper, '选择文件')).toBeTruthy()
    expect(wrapper.find('.file-name').text()).toBe('未选择文件')
    expect(text).not.toContain('Browse…')
    expect(text).not.toContain('No file selected.')
  })

  it('点击「选择文件」触发隐藏 input 的 click；按钮是原生 <button>（键盘可达）', async () => {
    const wrapper = mountView()
    const input = fileInput(wrapper)
    const clickSpy = vi.spyOn(input.element as HTMLInputElement, 'click')
    const chooseBtn = button(wrapper, '选择文件')!

    expect(chooseBtn.element.tagName).toBe('BUTTON')
    await chooseBtn.trigger('click')

    expect(clickSpy).toHaveBeenCalledTimes(1)
  })

  it('选择文件后展示「已选文件：{name}」，并把内容追加到文本域', async () => {
    const wrapper = mountView()
    await wrapper.find('textarea').setValue('GB/T 1')

    await selectFile(wrapper, new File(['x'], 'list.txt', { type: 'text/plain' }))
    await flushPromises()

    expect(wrapper.find('.file-name').text()).toBe('已选文件：list.txt')
    expect((wrapper.find('textarea').element as HTMLTextAreaElement).value).toBe(
      'GB/T 1\nGB/T 2\nISO 9001',
    )
  })

  it('再次选择另一个文件时文件名展示同步更新', async () => {
    const wrapper = mountView()
    await selectFile(wrapper, new File(['x'], 'first.txt'))
    await flushPromises()
    await selectFile(wrapper, new File(['x'], 'second.csv'))
    await flushPromises()

    expect(wrapper.find('.file-name').text()).toBe('已选文件：second.csv')
  })

  it.each([
    ['zh-TW', '選擇檔案', '未選擇檔案'],
    ['en', 'Choose File', 'No file selected'],
  ])('locale=%s：按钮与空态文案跟随语言', (locale, chooseText, emptyText) => {
    const wrapper = mountView(locale)

    expect(button(wrapper, chooseText)).toBeTruthy()
    expect(wrapper.find('.file-name').text()).toBe(emptyText)
  })

  it('英文环境下选择文件后展示 Selected file: {name}', async () => {
    const wrapper = mountView('en')
    await selectFile(wrapper, new File(['x'], 'list.txt'))
    await flushPromises()

    expect(wrapper.find('.file-name').text()).toBe('Selected file: list.txt')
  })

  it('清空按钮把文件展示复位为 i18n 空态', async () => {
    const wrapper = mountView()
    await selectFile(wrapper, new File(['x'], 'list.txt'))
    await flushPromises()
    expect(wrapper.find('.file-name').text()).toBe('已选文件：list.txt')

    await button(wrapper, '清空')!.trigger('click')

    expect(wrapper.find('.file-name').text()).toBe('未选择文件')
  })
})
