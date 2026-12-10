<script lang="ts" setup>
import type { InputInst, UploadFileInfo } from 'naive-ui'
import { UAParser } from 'ua-parser-js'

const props = withDefaults(defineProps<{
  inputText: string
  stylizingLoading: boolean
  qaType: string
  selectedDatasource: any | null
  showQuickQuestionPopover: boolean
  quickQuestions: string[]
  quickQuestionLoading: boolean
  datasourceList: any[]
}>(), {
  inputText: '',
  selectedDatasource: null,
  quickQuestions: () => [],
  datasourceList: () => [],
})

const emit = defineEmits<{
  'update:inputText': [value: string]
  'update:showQuickQuestionPopover': [value: boolean]
  'submit': []
  'ctrl-enter': [event: KeyboardEvent]
  'select-datasource': []
  'quick-question-trigger': []
  'quick-question-ask': [question: string]
  'quick-question-load': [force?: boolean]
}>()

const refInputTextString = ref<InputInst | null>(null)

const parser = new UAParser()
const isMacos = parser.getOS().name.includes('Mac')

const placeholder = computed(() => {
  if (props.stylizingLoading) return `输入任意问题...`
  return `输入任意问题, 按 ${isMacos ? 'Command' : 'Ctrl'} + Enter 键快捷开始...`
})

const canSubmit = computed(() => {
  if (props.stylizingLoading) return true
  if (!props.inputText.trim()) return false
  if (props.qaType === 'DATABASE_QA') return !!props.selectedDatasource?.id
  return true
})

const datasourceIconModules = import.meta.glob('@/assets/datasource/*', {
  eager: true,
  query: '?url',
  import: 'default',
}) as Record<string, string>

const datasourceIconNameMap: Record<string, string> = {
  mysql: 'mysql',
  pg: 'pg',
  postgres: 'pg',
  postgresql: 'pg',
  oracle: 'oracle',
  sqlserver: 'sqlserver',
  sqlServer: 'sqlserver',
  ck: 'ck',
  clickhouse: 'ck',
  dm: 'dm',
  doris: 'doris',
  redshift: 'redshift',
  es: 'es',
  elasticsearch: 'es',
  kingbase: 'kingbase',
  starrocks: 'starrocks',
}

function getDatasourceIcon(type?: string) {
  const normalizedType = `${type || 'mysql'}`.toLowerCase()
  const iconName = datasourceIconNameMap[normalizedType] || 'mysql'
  return datasourceIconModules[`/src/assets/datasource/icon_${iconName}.png`]
    || datasourceIconModules[`/src/assets/datasource/icon_${iconName}.svg`]
    || datasourceIconModules['/src/assets/datasource/icon_mysql.png']
    || datasourceIconModules['/src/assets/datasource/icon_mysql.svg']
}

function handleCtrlEnter(event: KeyboardEvent) {
  emit('ctrl-enter', event)
}

function focus() {
  refInputTextString.value?.focus()
}

function select() {
  refInputTextString.value?.select()
}

function handleSubmit() {
  emit('submit')
}

defineExpose({
  focus,
  select,
})
</script>

<template>
  <div class="bottom-input-container">
    <div
      class="input-card sqlbot-input-wrapper"
      @click="focus"
    >
      <div
        v-if="selectedDatasource"
        class="selected-datasource"
        role="button"
        tabindex="0"
        @click.stop="emit('select-datasource')"
        @keydown.enter.prevent="emit('select-datasource')"
      >
        已选择数据源:
        <img
          v-if="getDatasourceIcon(selectedDatasource.type)"
          :src="getDatasourceIcon(selectedDatasource.type)"
          width="16"
          height="16"
          alt=""
          class="datasource-icon"
        />
        <span class="name">{{ selectedDatasource.name }}</span>
      </div>
      <button
        v-else
        type="button"
        class="selected-datasource empty"
        @click.stop="emit('select-datasource')"
      >
        请选择数据源
      </button>

      <n-input
        ref="refInputTextString"
        :value="inputText"
        type="textarea"
        :placeholder="placeholder"
        :autosize="{ minRows: 1, maxRows: 6 }"
        class="custom-chat-input"
        @update:value="(val) => emit('update:inputText', val)"
        @keydown.enter.exact.prevent="(event) => { if (!event.isComposing) handleSubmit() }"
        @keydown.shift.enter.exact.prevent="handleCtrlEnter"
        @keydown.ctrl.enter.exact.prevent="handleCtrlEnter"
      />

      <div class="input-action-row">
        <n-popover
          trigger="manual"
          placement="top-start"
          :show-arrow="false"
          :show="showQuickQuestionPopover"
          @update:show="(val) => emit('update:showQuickQuestionPopover', val)"
        >
          <template #trigger>
            <div class="quick-question">
              <button
                type="button"
                class="quick-question-btn"
                :class="{ disabled: stylizingLoading }"
                @click.stop="emit('quick-question-trigger')"
              >
                <div class="i-hugeicons:sparkles text-16"></div>
                快捷提问
              </button>
            </div>
          </template>

          <div class="quick-question-popover">
            <div class="quick-question-title">快捷提问</div>
            <n-spin :show="quickQuestionLoading">
              <div
                v-if="quickQuestions.length"
                class="quick-question-list"
              >
                <button
                  v-for="question in quickQuestions"
                  :key="question"
                  type="button"
                  class="quick-question-item"
                  @click="emit('quick-question-ask', question)"
                >
                  {{ question }}
                </button>
              </div>
              <div
                v-else
                class="quick-question-empty"
              >
                暂无最近问题，先问一个问题试试
              </div>
            </n-spin>
          </div>
        </n-popover>

        <button
          type="button"
          class="input-icon"
          :class="{ disabled: !canSubmit }"
          @click.stop="handleSubmit"
        >
          <div
            v-if="stylizingLoading"
            class="i-svg-spinners:pulse-2 text-white text-18"
          ></div>
          <div
            v-else
            class="i-hugeicons:sent text-white text-16"
          ></div>
        </button>
      </div>
    </div>
    <div class="footer-note">内容由AI生成，仅供参考</div>
  </div>
</template>

<style scoped>
.bottom-input-container {
  min-height: calc(120px + 16px);
  max-height: calc(300px + 16px);
  height: fit-content;
  padding: 0 0 16px 0;
  background-color: transparent;
  display: flex;
  flex-direction: column;
  align-items: center;
  width: 100%;
}

.input-card {
  width: 100%;
  max-width: 800px;
  min-height: 118px;
  background-color: #f8f9fa;
  border: 1px solid #d9dcdf;
  border-radius: 16px;
  box-shadow: none;
  box-sizing: border-box;
  padding: 12px;
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.sqlbot-input-wrapper {
  cursor: text;
}

.selected-datasource {
  position: static;
  z-index: 10;
  display: inline-flex;
  align-items: center;
  width: 100%;
  margin-left: 0;
  margin-top: 0;
  min-height: 22px;
  padding: 0;
  border: 0;
  background: transparent;
  color: #646a73;
  font-size: 14px;
  line-height: 22px;
  cursor: pointer;
  text-align: left;
}

.selected-datasource .datasource-icon {
  flex: 0 0 auto;
  margin-left: 4px;
  margin-right: 4px;
}

.selected-datasource .name {
  color: #1f2329;
  font-weight: 500;
}

.selected-datasource.empty {
  color: #8f959e;
}

.quick-question {
  min-width: 100px;
  pointer-events: auto;
}

.quick-question-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 28px;
  padding: 0 10px;
  border: 1px solid #dee0e3;
  border-radius: 8px;
  background: #fff;
  color: #1f2329;
  font-size: 13px;
  line-height: 28px;
  cursor: pointer;
}

.quick-question-btn:hover:not(.disabled) {
  border-color: #818cf8;
  color: #6366f1;
}

.quick-question-btn.disabled {
  color: #8f959e;
  cursor: not-allowed;
}

.quick-question-popover {
  width: 280px;
  padding: 12px;
}

.quick-question-title {
  margin-bottom: 8px;
  color: #1f2329;
  font-size: 14px;
  font-weight: 600;
}

.quick-question-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-height: 260px;
  overflow-y: auto;
}

.quick-question-item {
  width: 100%;
  padding: 8px 10px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: #1f2329;
  font-size: 13px;
  line-height: 1.5;
  text-align: left;
  cursor: pointer;
}

.quick-question-item:hover {
  background: #f5f3ff;
  color: #6366f1;
}

.quick-question-empty {
  padding: 18px 8px;
  color: #8f959e;
  font-size: 13px;
  text-align: center;
}

.custom-chat-input {
  --n-border: none !important;
  --n-border-hover: none !important;
  --n-border-focus: none !important;
  --n-box-shadow: none !important;
  --n-box-shadow-focus: none !important;
  background-color: transparent !important;
  font-size: 15px;
  font-weight: 400;
  line-height: 24px;
  padding: 0;
  margin: 0;
  flex: 1;
  min-height: 28px;
  max-height: 144px;
}

.custom-chat-input :deep(.n-input-wrapper) {
  padding-left: 0;
  padding-right: 0;
}

.custom-chat-input :deep(.n-input__textarea-el) {
  background: transparent;
  border-radius: 16px;
  font-size: 15px;
  font-weight: 400;
  line-height: 24px;
  padding: 0;
  color: #1e293b;
  min-height: 28px !important;
  max-height: 144px !important;
  overflow-y: auto;
  resize: none;
}

.custom-chat-input :deep(.n-input__textarea-el:placeholder-shown) {
  padding-top: 2px;
  padding-bottom: 2px;
}

.custom-chat-input :deep(.n-input__placeholder) {
  color: #94a3b8;
  line-height: 24px;
  padding: 2px 0;
}

.input-action-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 36px;
}

.input-icon {
  z-index: 10;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  flex: 0 0 36px;
  border: 0;
  border-radius: 50%;
  background: linear-gradient(135deg, #6366f1 0%, #4f46e5 100%);
  box-shadow: 0 4px 12px rgba(99, 102, 241, 0.35);
  color: #fff;
  cursor: pointer;
  transition: all 0.2s ease;
}

.input-icon:hover:not(.disabled) {
  transform: translateY(-1px);
  box-shadow: 0 6px 16px rgba(99, 102, 241, 0.45);
}

.input-icon.disabled {
  background: #c9cdd4;
  box-shadow: none;
  cursor: not-allowed;
}

.footer-note {
  font-size: 12px;
  color: #94a3b8;
  margin-top: 5px;
  text-align: center;
}
</style>
