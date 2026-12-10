<script lang="ts" setup>
import { nextTick, ref } from 'vue'
import SideBar from '@/components/Navigation/SideBar.vue'

interface TableItem {
  uuid: string
  key: string
  chat_id: string
  qa_type: string
  datasource_id?: number
  datasource_name?: string
}

const props = withDefaults(defineProps<{
  collapsed: boolean
  stylizingLoading: boolean
  showDefaultPage: boolean
  searchText: string
  isFocusSearchChat: boolean
  isLoadingHistory: boolean
  isLoadingMoreHistory: boolean
  tableData: TableItem[]
  currentIndex: string | null
  shouldForceScrollbar: boolean
  hasMoreHistory: boolean
}>(), {
  tableData: () => [],
  currentIndex: null,
  searchText: '',
  isFocusSearchChat: false,
})

const emit = defineEmits<{
  'update:collapsed': [value: boolean]
  'update:showDefaultPage': [value: boolean]
  'update:searchText': [value: string]
  'update:isFocusSearchChat': [value: boolean]
  'new-chat': []
  'history-click': [item: TableItem]
  'open-modal': []
  'load-history': [options?: { reset?: boolean; search?: string }]
  'history-scroll': []
  'rename-chat': [item: TableItem]
  'archive-chat': [item: TableItem]
}>()

const searchChatRef = ref<HTMLInputElement | null>(null)
const historyScrollRef = ref<HTMLElement | null>(null)

function onFocusSearchChat() {
  if (props.stylizingLoading) return
  if (props.isFocusSearchChat) {
    emit('update:isFocusSearchChat', false)
    emit('update:searchText', '')
    emit('load-history', { reset: true, search: '' })
    return
  }
  if (!props.showDefaultPage) {
    emit('new-chat')
  }
  emit('update:isFocusSearchChat', true)
  nextTick(() => searchChatRef.value?.focus())
}

function onBlurSearchChat() {
  if (props.searchText) return
  emit('update:isFocusSearchChat', false)
}

function handleSearch() {
  emit('load-history', { reset: true })
}

function handleClear() {
  emit('update:searchText', '')
  if (!props.showDefaultPage) {
    emit('new-chat')
  }
  emit('load-history', { reset: true, search: '' })
}

function handleHistoryClick(item: TableItem) {
  emit('history-click', item)
}

function handleHistoryScroll() {
  const el = historyScrollRef.value
  if (!el || !props.hasMoreHistory || props.isLoadingMoreHistory) return
  const isNearBottom = el.scrollTop + el.clientHeight >= el.scrollHeight - 10
  if (isNearBottom) {
    emit('history-scroll')
  }
}
</script>

<template>
  <div class="sidebar-container flex flex-col h-full bg-[#fcfcfc]">
    <div class="sidebar-header px-6 py-6 flex justify-between items-center">
      <div
        class="logo-area flex items-center gap-3 cursor-pointer"
        @click="emit('update:showDefaultPage', true)"
      >
        <div class="i-hugeicons:ai-chat-02 text-32 c-[#3B5CFF]"></div>
        <span class="text-24 font-bold text-[#111111] tracking-tight font-sans">助手</span>
      </div>
      <div class="header-actions flex items-center gap-5">
        <div
          class="action-icon i-hugeicons:search-01 text-24 mr-4"
          :class="stylizingLoading ? 'text-[#CCCCCC] cursor-not-allowed' : 'text-[#8A8A8A] hover:text-[#333] cursor-pointer'"
          @click="onFocusSearchChat"
        ></div>
        <div
          class="action-icon i-hugeicons:sidebar-left-01 text-24 text-[#8A8A8A] hover:text-[#333] cursor-pointer"
          @click="emit('update:collapsed', true)"
        ></div>
      </div>
    </div>

    <div class="px-6 pb-6">
      <div
        v-if="isFocusSearchChat"
        class="h-[40px] flex items-center"
      >
        <n-input
          ref="searchChatRef"
          :value="searchText"
          placeholder="搜索历史记录..."
          class="w-full !rounded-[8px] search-input-custom"
          size="medium"
          clearable
          @blur="onBlurSearchChat"
          @update:value="(val) => emit('update:searchText', val)"
          @clear="handleClear"
          @input="handleSearch"
        >
          <template #prefix>
            <div class="i-hugeicons:search-01 text-[#999] text-16"></div>
          </template>
        </n-input>
      </div>
      <button
        v-else
        class="new-chat-btn group w-full h-[40px] rounded-[8px] bg-white border border-[#E6E6E6] hover:border-[#7E6BF2] text-[#333] hover:text-[#7E6BF2] font-medium text-[14px] flex items-center justify-center gap-2 transition-all duration-300 shadow-sm hover:shadow-[0_2px_12px_rgba(126,107,242,0.1)]"
        :disabled="stylizingLoading"
        @click="emit('new-chat')"
      >
        <div class="i-hugeicons:comment-add-01 text-18"></div>
        <span>新对话</span>
      </button>
    </div>

    <div class="px-6 py-4 flex justify-between items-center mt-10 ml-10 mb-5">
      <span class="text-[#7A7A7A] text-[13px] font-semibold tracking-wide history-label">最近对话</span>
      <div
        class="i-hugeicons:settings-04 text-18"
        :class="stylizingLoading ? 'text-[#CCCCCC] cursor-not-allowed' : 'text-[#7A7A7A] cursor-pointer hover:text-gray-600'"
        @click="emit('open-modal')"
      ></div>
    </div>

    <div
      ref="historyScrollRef"
      class="flex-1 custom-scrollbar history-list-scrollbar px-4 bg-[#fcfcfc]"
      :class="shouldForceScrollbar ? 'overflow-y-scroll' : 'overflow-y-auto'"
      @scroll.passive="handleHistoryScroll"
    >
      <div
        v-if="isLoadingHistory && !tableData.length"
        class="p-4 text-center text-gray-400 text-xs loading-text"
      >
        加载中...
      </div>

      <TransitionGroup name="list" tag="div" class="relative">
        <div
          v-for="item in tableData"
          :key="item.uuid"
          class="history-item px-2 py-3.5 mb-1 rounded-lg cursor-pointer flex items-center justify-between group transition-all duration-200"
          :class="currentIndex === item.uuid ? 'bg-[#F2F0FF] text-[#7E6BF2] font-medium' : 'text-[#555] hover:bg-[#EAEBED] hover:text-[#333]'"
          @click="handleHistoryClick(item)"
        >
          <div class="flex items-center gap-2 overflow-hidden w-full">
            <div class="truncate text-[14px] w-full leading-[1.45] ml-10 mt-10 history-item-text">
              {{ item.key || '无标题对话' }}
            </div>
          </div>
          <div class="flex items-center gap-1 opacity-0 group-hover:opacity-100 transition-opacity shrink-0">
            <div
              class="i-hugeicons:edit-02 text-16 text-[#999] hover:text-[#7E6BF2]"
              title="重命名"
              @click.stop="emit('rename-chat', item)"
            ></div>
            <div
              class="i-hugeicons:archive-02 text-16 text-[#999] hover:text-[#7E6BF2]"
              title="归档"
              @click.stop="emit('archive-chat', item)"
            ></div>
          </div>
        </div>
      </TransitionGroup>

      <div
        v-if="isLoadingMoreHistory"
        class="py-2 text-center text-gray-400 text-xs loading-text"
      >
        加载更多...
      </div>
      <div
        v-if="shouldForceScrollbar && hasMoreHistory && !isLoadingMoreHistory"
        class="scroll-trigger-placeholder"
        style="height: 50px; min-height: 50px;"
      ></div>
    </div>

    <div class="sidebar-footer px-6 py-5 flex items-center justify-between bg-[#fcfcfc] mt-auto">
      <SideBar mode="avatar" theme="light" />
    </div>
  </div>
</template>

<style scoped>
.new-chat-btn {
  transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
  font-weight: 500;
  letter-spacing: -0.01em;
}

.new-chat-btn:hover:not(:disabled) {
  transform: translateY(-1px);
  box-shadow: 0 4px 12px rgba(99, 102, 241, 0.2);
  border-color: #818cf8;
  color: #6366f1;
}

.new-chat-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.history-item {
  transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
  font-weight: 400;
  letter-spacing: -0.01em;
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
  text-rendering: optimizeLegibility;
  border-radius: 12px;
}

.history-item:hover {
  background-color: #f0f1f3;
}

.history-label {
  font-weight: 600;
  letter-spacing: 0.02em;
  text-transform: uppercase;
  font-size: 11px;
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
}

.loading-text,
.history-item-text {
  font-size: 14px;
  font-weight: 400;
  line-height: 1.45;
  letter-spacing: -0.01em;
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
  text-rendering: optimizeLegibility;
}

.custom-scrollbar {
  overflow-y: auto;
}

.custom-scrollbar.overflow-y-scroll {
  overflow-y: scroll;
  min-height: 0;
}

.custom-scrollbar::-webkit-scrollbar {
  width: 6px;
}

.custom-scrollbar::-webkit-scrollbar-track {
  background: transparent;
}

.custom-scrollbar::-webkit-scrollbar-thumb {
  background: #e2e8f0;
  border-radius: 3px;
}

.custom-scrollbar::-webkit-scrollbar-thumb:hover {
  background: #c8d0dc;
}

.custom-scrollbar.history-list-scrollbar {
  scrollbar-width: none;
  -ms-overflow-style: none;
}

.custom-scrollbar.history-list-scrollbar::-webkit-scrollbar {
  width: 0;
  transition: width 0.2s ease;
}

.custom-scrollbar.history-list-scrollbar::-webkit-scrollbar-thumb {
  background: transparent;
  border-radius: 3px;
}

.custom-scrollbar.history-list-scrollbar:hover {
  scrollbar-width: thin;
  -ms-overflow-style: auto;
}

.custom-scrollbar.history-list-scrollbar:hover::-webkit-scrollbar {
  width: 3px;
}

.custom-scrollbar.history-list-scrollbar:hover::-webkit-scrollbar-thumb {
  background: #e2e8f0;
}

.custom-scrollbar.history-list-scrollbar:hover::-webkit-scrollbar-thumb:hover {
  background: #c8d0dc;
}

.search-input-custom {
  --n-border: 1px solid #e2e8f0 !important;
  --n-border-hover: 1px solid #818cf8 !important;
  --n-border-focus: 1px solid #6366f1 !important;
  --n-box-shadow-focus: 0 0 0 3px rgba(99, 102, 241, 0.08) !important;
  --n-caret-color: #6366f1 !important;
}

.search-input-custom :deep(.n-input__input-el) {
  height: 38px !important;
}

.search-input-custom :deep(.n-input__border),
.search-input-custom :deep(.n-input__state-border) {
  border-radius: 8px !important;
}
</style>
