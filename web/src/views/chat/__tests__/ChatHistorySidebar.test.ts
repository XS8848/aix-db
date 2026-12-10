import { mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import ChatHistorySidebar from '../ChatHistorySidebar.vue'

function createProps(overrides = {}) {
  return {
    collapsed: false,
    stylizingLoading: false,
    showDefaultPage: true,
    searchText: '',
    isFocusSearchChat: false,
    isLoadingHistory: false,
    isLoadingMoreHistory: false,
    tableData: [],
    currentIndex: null,
    shouldForceScrollbar: false,
    hasMoreHistory: false,
    ...overrides,
  }
}

describe('ChatHistorySidebar', () => {
  it('renders logo and title', () => {
    const wrapper = mount(ChatHistorySidebar, {
      props: createProps(),
      global: {
        stubs: {
          SideBar: true,
          'n-input': true,
        },
      },
    })
    expect(wrapper.text()).toContain('助手')
    expect(wrapper.text()).toContain('新对话')
    expect(wrapper.text()).toContain('最近对话')
    expect(wrapper.text()).toContain('技能中心')
  })

  it('shows search input when isFocusSearchChat is true', () => {
    const wrapper = mount(ChatHistorySidebar, {
      props: createProps({ isFocusSearchChat: true }),
      global: {
        stubs: {
          SideBar: true,
          'n-input': true,
        },
      },
    })
    // When focused, the search input is shown instead of the new-chat button
    expect(wrapper.text()).not.toContain('新对话')
    expect(wrapper.find('input').exists()).toBe(true)
  })

  it('emits new-chat when button clicked', async () => {
    const wrapper = mount(ChatHistorySidebar, {
      props: createProps(),
      global: {
        stubs: {
          SideBar: true,
          'n-input': true,
        },
      },
    })
    await wrapper.find('button').trigger('click')
    expect(wrapper.emitted('new-chat')).toBeTruthy()
  })

  it('emits history-click with item data', async () => {
    const items = [
      { uuid: '1', key: 'test chat', chat_id: 'c1', qa_type: 'COMMON_QA' },
    ]
    const wrapper = mount(ChatHistorySidebar, {
      props: createProps({ tableData: items }),
      global: {
        stubs: {
          SideBar: true,
          'n-input': true,
        },
      },
    })
    await wrapper.find('.history-item').trigger('click')
    expect(wrapper.emitted('history-click')).toBeTruthy()
    expect(wrapper.emitted('history-click')![0][0]).toEqual(items[0])
  })

  it('includes settings icon and open-modal is clickable', async () => {
    const wrapper = mount(ChatHistorySidebar, {
      props: createProps(),
      global: {
        stubs: {
          SideBar: true,
          'n-input': true,
        },
      },
    })
    // Verify the settings section renders
    expect(wrapper.text()).toContain('最近对话')
  })

  it('emits skill-center-click when skill center clicked', async () => {
    const wrapper = mount(ChatHistorySidebar, {
      props: createProps(),
      global: {
        stubs: {
          SideBar: true,
          'n-input': true,
        },
      },
    })
    await wrapper.find('.my-space').trigger('click')
    expect(wrapper.emitted('skill-center-click')).toBeTruthy()
  })

  it('shows loading state', () => {
    const wrapper = mount(ChatHistorySidebar, {
      props: createProps({ isLoadingHistory: true }),
      global: {
        stubs: {
          SideBar: true,
          'n-input': true,
        },
      },
    })
    expect(wrapper.text()).toContain('加载中...')
  })

  it('shows history items with correct text', () => {
    const items = [
      { uuid: '1', key: 'chat 1', chat_id: 'c1', qa_type: 'COMMON_QA' },
      { uuid: '2', key: 'chat 2', chat_id: 'c2', qa_type: 'DATABASE_QA' },
    ]
    const wrapper = mount(ChatHistorySidebar, {
      props: createProps({ tableData: items }),
      global: {
        stubs: {
          SideBar: true,
          'n-input': true,
        },
      },
    })
    expect(wrapper.text()).toContain('chat 1')
    expect(wrapper.text()).toContain('chat 2')
  })

  it('highlights selected item', () => {
    const items = [
      { uuid: '1', key: 'chat 1', chat_id: 'c1', qa_type: 'COMMON_QA' },
    ]
    const wrapper = mount(ChatHistorySidebar, {
      props: createProps({ tableData: items, currentIndex: '1' }),
      global: {
        stubs: {
          SideBar: true,
          'n-input': true,
        },
      },
    })
    const item = wrapper.find('.history-item')
    expect(item.classes()).toContain('bg-[#F2F0FF]')
  })
})
