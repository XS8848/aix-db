<script lang="ts" setup>
import FileListItem from '@/views/file/file-list-item.vue'
import MarkdownPreview from '@/components/MarkdownPreview/index.vue'
import StarSpinner from './StarSpinner.vue'

interface FileKey {
  source_file_key: string
  parse_file_key: string
  file_size: string
}

interface ChartData {
  template_code?: string
  columns?: string[]
  data?: any[]
  recommended_questions?: string[]
}

interface ConversationItem {
  uuid: string
  chat_id: string
  qa_type: string
  question: string
  role: 'user' | 'assistant'
  reader: ReadableStreamDefaultReader | null
  file_key: FileKey[]
  chartData?: ChartData | null
  record_id?: number
  t16Think?: any[]
}

interface StepProgress {
  stepName: string
  status: string
  progressId: string
}

const props = withDefaults(defineProps<{
  item: ConversationItem
  visibleIndex: number
  contentLoading: boolean
  progressDisplay: boolean
  stepProgress?: StepProgress | null
  isInit: boolean
  isView: boolean
  modelForStream: string
  scrollToBottomIfAtBottom: () => void
}>(), {
  stepProgress: null,
  chartData: null,
  recordId: undefined,
})

const emit = defineEmits<{
  failed: []
  completed: []
  'chart-ready': []
  'recycle-qa': []
  'generate-report': []
  'progress-display-change': [hasProgress: boolean]
  'step-progress': [progress: any]
  'begin-read': []
  suggested: [question: string]
}>()

function generateRandomSuffix() {
  return Math.floor(Math.random() * 10000)
}
</script>

<template>
  <div class="mb-4">
    <!-- User Message -->
    <div
      v-if="item.role === 'user'"
      class="flex flex-col items-end space-y-2 w-full max-w-[890px] mx-auto"
    >
      <div
        :style="{
          'margin-left': '0',
          'margin-right': '0',
          'padding': '15px 0',
          'border-radius': '5px',
          'text-align': 'center',
          'max-width': '100%',
        }"
      >
        <n-space justify="center">
          <div
            :style="{
              'fontSize': '16px',
              'fontFamily': `'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', 'Helvetica Neue', Arial, 'Noto Sans SC', sans-serif, 'Apple Color Emoji', 'Segoe UI Emoji'`,
              'fontWeight': '400',
              'color': '#1a1a1a',
              'backgroundColor': '#f5f7ff',
              'borderRadius': '12px',
              'max-width': '800px',
              'text-align': 'left',
              'padding': '12px 20px',
              'line-height': 1.625,
              'letter-spacing': '0',
              'word-wrap': 'break-word',
              'word-break': 'break-all',
              'white-space': 'pre-wrap',
              '-webkit-font-smoothing': 'antialiased',
              '-moz-osx-font-smoothing': 'grayscale',
            }"
          >
            {{ item.question }}
          </div>
        </n-space>
      </div>

      <div
        v-if="item.file_key && item.file_key.length > 0"
        class="upload-wrapper-list flex flex-wrap gap-10 items-center pb-5"
        style="margin-left: 0; margin-right: 0; width: 100%; justify-content: flex-end;"
      >
        <FileListItem
          v-for="(file, fileIndex) in item.file_key"
          :key="fileIndex"
          :file="file"
        />
      </div>
    </div>

    <!-- Assistant Message -->
    <div
      v-if="item.role === 'assistant'"
      class="max-w-[890px] w-full mx-auto"
    >
      <!-- Loading animation + step progress -->
      <div
        v-if="contentLoading && !progressDisplay"
        class="flex items-center gap-2 mb-2"
      >
        <StarSpinner :size="24" />
        <transition name="step-fade" mode="out-in">
          <div
            v-if="stepProgress"
            :key="`step-${visibleIndex}-${stepProgress.progressId}`"
            class="step-progress-text"
          >
            {{ stepProgress.stepName }}
          </div>
        </transition>
      </div>

      <!-- Step progress only (when content is visible but steps still updating) -->
      <div
        v-else-if="stepProgress && progressDisplay"
        class="flex items-center gap-2 mb-2"
      >
        <transition name="step-fade" mode="out-in">
          <div
            :key="`step-${visibleIndex}-${stepProgress.progressId}`"
            class="step-progress-text"
          >
            {{ stepProgress.stepName }}
          </div>
        </transition>
      </div>

      <MarkdownPreview
        :reader="item.reader"
        :model="modelForStream"
        :is-init="isInit"
        :is-view="isView"
        :qa-type="`${item.qa_type}`"
        :chart-id="`${visibleIndex}devID${generateRandomSuffix()}`"
        :chart-data="item.chartData || null"
        :record-id="item.record_id"
        :t16-think="item.t16Think"
        :parent-scoll-bottom-method="scrollToBottomIfAtBottom"
        @failed="emit('failed')"
        @completed="emit('completed')"
        @chartready="emit('chart-ready')"
        @recycle-qa="emit('recycle-qa')"
        @generate-report="emit('generate-report')"
        @progress-display-change="(hasProgress: boolean) => emit('progress-display-change', hasProgress)"
        @step-progress="(progress: any) => emit('step-progress', progress)"
        @begin-read="emit('begin-read')"
        @suggested="(question: string) => emit('suggested', question)"
      />
    </div>
  </div>
</template>

<style scoped>
.step-progress-text {
  color: #818cf8;
  font-size: 14px;
  font-weight: 500;
  white-space: nowrap;
  line-height: 24px;
  letter-spacing: -0.01em;
}

.step-fade-enter-active,
.step-fade-leave-active {
  transition: opacity 0.25s ease, transform 0.25s ease;
}

.step-fade-enter-from {
  opacity: 0;
  transform: translateX(-8px);
}

.step-fade-leave-to {
  opacity: 0;
  transform: translateX(8px);
}

.step-fade-enter-to,
.step-fade-leave-from {
  opacity: 1;
  transform: translateX(0);
}
</style>
