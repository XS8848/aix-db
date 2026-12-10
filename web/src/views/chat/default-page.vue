<script lang="ts" setup>
import type { UploadFileInfo } from 'naive-ui'
import { computed, onMounted, ref } from 'vue'
import { fetch_model_list, set_default_model } from '@/api/aimodel'
import { fetch_skill_list } from '@/api/skill'
const props = defineProps<{
  collapsed?: boolean
}>()

const emit = defineEmits(['submit', 'start'])

const inputValue = ref('')
const selectedMode = ref<{ label: string, value: string, icon: string, color: string } | null>(null)
const datasourceList = ref<any[]>([])
const selectedDatasource = ref<any>(null)
const showDatasourcePopover = ref(false)
const showReportQaDatasourcePopover = ref(false)
const showSkillModal = ref(false)
const skillList = ref<Array<{ name: string; description: string }>>([])
const loadingSkills = ref(false)

// LLM 模型列表（下拉选择）
const llmModels = ref<any[]>([])
const selectedLLMModelId = ref<number | null>(null)

const llmModelOptions = computed(() =>
  llmModels.value.map((m) => ({
    label: m.name,
    value: m.id,
  })),
)

// Dropdown 组件需要的选项格式
const llmModelDropdownOptions = computed(() =>
  llmModels.value.map((m) => ({
    label: () => m.name,
    key: m.id,
  })),
)

// 当前选中模型的名称
const selectedLLMModelName = computed(() => {
  if (!selectedLLMModelId.value) return ''
  const model = llmModels.value.find((m) => m.id === selectedLLMModelId.value)
  return model?.name || ''
})

const loadLLMModels = async () => {
  try {
    const res = await fetch_model_list(undefined, 1)
    const list = Array.isArray(res?.data) ? res.data : Array.isArray(res) ? res : []
    llmModels.value = list
    if (list.length > 0) {
      const defaultItem = list.find((m: any) => m.default_model)
      const model = defaultItem || list[0]
      if (model) {
        selectedLLMModelId.value = model.id
      }
    }
  } catch (e) {
    console.error('加载大语言模型列表失败:', e)
  }
}

// 修改默认大模型（适配 Dropdown 的 select 事件，参数是 key）
const handleLLMModelChange = async (key: number | string) => {
  const modelId = typeof key === 'string' ? parseInt(key) : key
  selectedLLMModelId.value = modelId
  try {
    await set_default_model(modelId)
    window.$ModalMessage?.success?.('默认模型已更新')
  } catch (e) {
    console.error('更新默认模型失败:', e)
    window.$ModalMessage?.error?.('更新默认模型失败，请重试')
  }
}

onMounted(async () => {
  // 加载大语言模型列表（用于顶部下拉选择）
  await loadLLMModels()
})

const handleDatasourceSelect = (ds: any) => {
  selectedDatasource.value = ds
  // 根据哪个弹窗是打开的来判断应该设置哪个模式
  if (showReportQaDatasourcePopover.value) {
    // 从深度问数弹窗中选择，设置为深度问数模式
    selectedMode.value = chips.find((c) => c.value === 'REPORT_QA')!
    showReportQaDatasourcePopover.value = false
  } else if (showDatasourcePopover.value) {
    // 从数据问答弹窗中选择，设置为数据问答模式
    selectedMode.value = chips.find((c) => c.value === 'DATABASE_QA')!
    showDatasourcePopover.value = false
  } else {
    // 如果都没有打开，根据当前模式判断
    if (selectedMode.value?.value === 'REPORT_QA') {
      selectedMode.value = chips.find((c) => c.value === 'REPORT_QA')!
    } else {
      selectedMode.value = chips.find((c) => c.value === 'DATABASE_QA')!
    }
  }
}


const canSubmit = computed(() => {
  if (selectedMode.value?.value === 'DATABASE_QA' && !selectedDatasource.value?.id) {
    return false
  }
  return !!inputValue.value.trim()
})

const handleEnter = (e?: KeyboardEvent) => {
  if (e && e.shiftKey) {
    return
  }

  if (!canSubmit.value) {
    if (selectedMode.value?.value === 'DATABASE_QA') {
      window.$ModalMessage.warning('数据问答需要先选择数据源才能发送')
      showDatasourcePopover.value = true
    }
    return
  }

  emit('submit', {
    text: inputValue.value,
    mode: selectedMode.value?.value || 'DATABASE_QA',
    datasource_id: selectedDatasource.value?.id,
  })
  inputValue.value = ''
}

const chips = [
  { icon: 'i-hugeicons:database-01', label: '数据问答', value: 'DATABASE_QA', color: '#10b981', placeholder: '连接数据源，查询统计指标与业务数据' },
]

const placeholderText = computed(() => {
  return '连接数据源，查询统计指标与业务数据'
})

const handleChipClick = (chip: typeof chips[0]) => {
  selectedMode.value = chip
  if (chip.value === 'DATABASE_QA' && !selectedDatasource.value) {
    showDatasourcePopover.value = true
  }
}

const clearMode = () => {
  selectedMode.value = null
  selectedDatasource.value = null
  // 关闭所有数据源弹窗
  showDatasourcePopover.value = false
  showReportQaDatasourcePopover.value = false
}

const loadSkills = async () => {
  if (loadingSkills.value) return
  loadingSkills.value = true
  try {
    const res = await fetch_skill_list()
    const data = await res.json()

    if (res.ok && data.code === 200) {
      // 装饰器已经包装了响应，data.data 就是技能数组
      if (Array.isArray(data.data)) {
        skillList.value = data.data
      } else {
        skillList.value = []
      }
    } else {
      window.$ModalMessage?.error?.(data.msg || '加载技能列表失败')
      skillList.value = []
    }
  } catch (e) {
    window.$ModalMessage?.error?.('加载技能列表失败')
    skillList.value = []
  } finally {
    loadingSkills.value = false
  }
}

const handleSkillDotClick = () => {
  if (!showSkillModal.value) {
    // 打开弹框时加载数据
    if (skillList.value.length === 0) {
      loadSkills()
    }
    showSkillModal.value = true
  } else {
    showSkillModal.value = false
  }
}

const bottomIcons = [
  // Define if needed, or remove if not used in new design
]
</script>

<template>
  <div class="default-page-container">
    <!-- 模型选择：固定在页面左上角，与对话页位置保持一致 -->
    <!-- 当侧边栏折叠时，隐藏此处的模型选择器，因为 top-header 已经显示了 -->
    <div
      v-if="llmModelDropdownOptions.length && !props.collapsed"
      class="model-select-top-left"
    >
      <n-dropdown
        :options="llmModelDropdownOptions"
        placement="bottom-start"
        @select="handleLLMModelChange"
      >
        <div class="model-dropdown-trigger">
          <span class="model-dropdown-label">
            {{ selectedLLMModelName || '选择大语言模型' }}
          </span>
          <div class="model-dropdown-icon i-hugeicons:arrow-down-01"></div>
        </div>
      </n-dropdown>
    </div>

    <div class="welcome-content-block">
      <div class="welcome-content">
        <div class="welcome-icon i-hugeicons:ai-chat-02"></div>
        <div class="greeting">
          你好，我是 AixDB
        </div>
        <div class="sub">
          我可以查询数据、生成图表、分析指标变化，赶快开启智能问数吧。
        </div>
        <button class="greeting-btn" @click="emit('start')">
          <span class="inner-icon i-hugeicons:comment-add-01"></span>
          开启问数
        </button>
      </div>
    </div>

  </div>
</template>

<style scoped lang="scss">
@use "sass:color";
// ============================================
// 设计系统变量
// ============================================
$font-family-base: "Inter", "SF Pro Display", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
$font-family-display: "Inter", "SF Pro Display", -apple-system, BlinkMacSystemFont, sans-serif;

// 主题色系
$primary-color: #6366f1;  // Indigo 500 - 主色调
$primary-light: #818cf8;  // Indigo 400
$primary-dark: #4f46e5;   // Indigo 600
$primary-bg: rgba(99, 102, 241, 0.08);
$primary-border: rgba(99, 102, 241, 0.2);

// 功能色
$success-color: #10b981;
$warning-color: #f59e0b;
$info-color: #8b5cf6;

// 中性色
$text-primary: #1e293b;
$text-secondary: #64748b;
$text-muted: #94a3b8;
$border-color: #e2e8f0;
$bg-subtle: #f8fafc;

// 圆角
$radius-sm: 8px;
$radius-md: 12px;
$radius-lg: 16px;
$radius-xl: 24px;
$radius-full: 9999px;

// 阴影
$shadow-sm: 0 1px 2px 0 rgb(0 0 0 / 0.05);
$shadow-md: 0 4px 6px -1px rgb(0 0 0 / 0.1), 0 2px 4px -2px rgb(0 0 0 / 0.1);
$shadow-lg: 0 10px 15px -3px rgb(0 0 0 / 0.1), 0 4px 6px -4px rgb(0 0 0 / 0.1);
$shadow-xl: 0 20px 25px -5px rgb(0 0 0 / 0.1), 0 8px 10px -6px rgb(0 0 0 / 0.1);

// ============================================
// 基础布局
// ============================================
.default-page-container {
  display: flex;
  justify-content: center;
  align-items: center;
  height: 100%;
  width: 100%;
  background: linear-gradient(180deg, #ffffff 0%, #fafbfc 100%);
  position: relative;
}

.welcome-content-block {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  min-height: 100%;
  padding: 40px 24px;
}

.welcome-content {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  max-width: 620px;
}

.welcome-icon {
  width: 56px;
  height: 56px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 34px;
  color: $primary-color;
  margin-bottom: 24px;
}

.greeting {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  font-size: 32px;
  font-weight: 700;
  color: $text-primary;
  letter-spacing: -0.02em;
  line-height: 1.25;
  font-family: $font-family-display;
}

.sub {
  margin-top: 14px;
  font-size: 15px;
  line-height: 1.8;
  color: $text-secondary;
}

.greeting-btn {
  margin-top: 30px;
  height: 44px;
  min-width: 138px;
  border: 0;
  border-radius: 8px;
  background: $primary-color;
  color: #fff;
  font-size: 15px;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  cursor: pointer;
  transition: background-color 0.2s ease, transform 0.2s ease, box-shadow 0.2s ease;
  box-shadow: 0 8px 18px rgba(99, 102, 241, 0.22);

  &:hover {
    background: $primary-dark;
    transform: translateY(-1px);
    box-shadow: 0 10px 22px rgba(99, 102, 241, 0.28);
  }
}

.inner-icon {
  font-size: 18px;
}

.content-wrapper {
  display: flex;
  flex-direction: column;
  align-items: center;
  width: 100%;
  max-width: 900px;
  padding: 0 24px;
  position: relative;
  top: -40px;
}

// ============================================
// 模型选择器
// ============================================
.model-select-top-left {
  position: absolute;
  top: 16px;
  left: 16px;
  z-index: 10;
}

.model-dropdown-trigger {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 8px 14px;
  cursor: pointer;
  transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
  border-radius: $radius-sm;
  border: 1px solid transparent;

  &:hover {
    background-color: $bg-subtle;
    border-color: $border-color;

    .model-dropdown-icon {
      color: $text-secondary;
      transform: translateY(1px);
    }
  }
}

.model-dropdown-label {
  font-size: 14px;
  font-weight: 500;
  color: $text-primary;
  line-height: 1.4;
  letter-spacing: -0.01em;
  font-family: $font-family-base;
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
}

.model-dropdown-icon {
  font-size: 16px;
  color: $text-muted;
  transition: all 0.2s ease;
  display: flex;
  align-items: center;
  justify-content: center;
}

// ============================================
// 标题区域
// ============================================
.header-section {
  display: flex;
  justify-content: center;
  align-items: center;
  margin-bottom: 32px;
  width: 100%;
}

.page-title {
  position: relative;
  display: inline-flex;
  align-items: center;
  font-size: 64px;
  font-weight: 700;
  line-height: 1;
  height: auto;
  margin: 0;
  letter-spacing: -0.03em;
  font-family: $font-family-display;
  -webkit-font-smoothing: antialiased;
  text-rendering: optimizeLegibility;
}

.gradient-text {
  background: linear-gradient(135deg, $primary-color 0%, $primary-light 50%, #06b6d4 100%);
  -webkit-background-clip: text;
  background-clip: text;
  color: transparent;
  position: relative;
  z-index: 1;
}

.i-container {
  position: relative;
  display: inline-flex;
  flex-direction: column;
  align-items: center;
  margin: 0 4px;
}

.star-icon {
  position: absolute;
  top: -10px;
  right: -6px;
  left: auto;
  transform: rotate(12deg);
  filter: drop-shadow(0 0 10px rgba(99, 102, 241, 0.5));
  animation: float 3s ease-in-out infinite;
}

@keyframes float {
  0%, 100% { transform: rotate(12deg) translateY(0); }
  50% { transform: rotate(12deg) translateY(-4px); }
}

// ============================================
// 输入卡片
// ============================================
.input-card {
  width: 100%;
  max-width: 880px;
  background-color: #fff;
  border-radius: $radius-xl;
  box-shadow: $shadow-lg;
  border: 1px solid $border-color;
  padding: 24px;
  position: relative;
  display: flex;
  flex-direction: column;
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);

  &:hover {
    box-shadow: $shadow-xl;
    border-color: color.adjust($border-color, $lightness: -5%);
    transform: translateY(-2px);
  }

  &:focus-within {
    border-color: $primary-light;
    box-shadow: $shadow-xl, 0 0 0 3px $primary-bg;
  }
}

.input-wrapper {
  width: 100%;
  margin: 8px 0;
}

.custom-input {
  --n-border: none !important;
  --n-border-hover: none !important;
  --n-border-focus: none !important;
  --n-box-shadow: none !important;
  --n-box-shadow-focus: none !important;

  background-color: transparent !important;
  font-family: $font-family-base;
  font-size: 15px;
  font-weight: 400;
  line-height: 1.7;
  letter-spacing: -0.01em;
  padding: 0;
  flex: 1;
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;

  :deep(.n-input__textarea-el) {
    padding: 0;
    min-height: 80px;
    line-height: 1.7;
    color: $text-primary;
    font-family: $font-family-base;
    font-size: 15px;
    font-weight: 400;
    letter-spacing: -0.01em;
  }

  :deep(.n-input__placeholder) {
    color: $text-muted;
  }
}

// ============================================
// 底部操作区
// ============================================
.input-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid rgba($border-color, 0.5);
}

.mode-pill {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 8px 14px;
  border-radius: $radius-full;
  font-family: $font-family-base;
  font-size: 13px;
  font-weight: 500;
  line-height: 1.5;
  letter-spacing: 0;
  border: 1px solid transparent;
  transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
  cursor: default;
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;

  .text-16 {
    font-size: 16px;
  }
}

.inner-chip {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 8px 14px;
  border-radius: $radius-full;
  font-family: $font-family-base;
  font-size: 13px;
  font-weight: 500;
  line-height: 1.5;
  letter-spacing: 0;
  color: $text-secondary;
  cursor: pointer;
  transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
  background-color: $bg-subtle;
  border: 1px solid transparent;
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;

  .text-14 {
    font-size: 16px;
    transition: transform 0.2s ease;
  }

  &:hover {
    background-color: color.adjust($bg-subtle, $lightness: -3%);
    color: $text-primary;
    border-color: $border-color;
    transform: translateY(-1px);

    .text-14 {
      transform: scale(1.1);
    }
  }

  &.active-chip {
    background-color: $primary-bg;
    color: $primary-color;
    border-color: $primary-border;
  }
}

// ============================================
// 操作图标
// ============================================
.action-icon {
  font-size: 22px;
  color: $text-secondary;
  cursor: pointer;
  transition: all 0.2s ease;
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
  padding: 6px;
  border-radius: $radius-sm;

  &:hover {
    color: $text-primary;
    background-color: $bg-subtle;
  }
}

.send-btn-circle {
  width: 36px;
  height: 36px;
  border-radius: 50%;
  background: linear-gradient(135deg, $primary-color 0%, $primary-dark 100%);
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
  box-shadow: 0 4px 12px rgba($primary-color, 0.35);

  .text-20 {
    font-size: 18px;
  }

  &:hover:not(.disabled) {
    transform: scale(1.08) translateY(-1px);
    box-shadow: 0 6px 16px rgba($primary-color, 0.45);
  }

  &:active:not(.disabled) {
    transform: scale(0.95);
  }

  &.disabled {
    background: $border-color;
    cursor: not-allowed;
    box-shadow: none;
    opacity: 0.6;

    .i-hugeicons\\:arrow-up-01 {
      color: $text-muted;
    }
  }
}

// ============================================
// 表格问答提示
// ============================================
.table-qa-hint {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 16px;
  margin-top: 12px;
  background-color: #fffbeb;
  border: 1px solid #fde68a;
  border-radius: $radius-md;
  font-family: $font-family-base;
  font-size: 13px;
  color: #92400e;
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;

  .hint-icon {
    font-size: 18px;
    color: $warning-color;
    flex-shrink: 0;
  }

  .hint-text {
    line-height: 1.5;
    flex: 1;
    font-weight: 450;
  }
}

// ============================================
// 滚动条
// ============================================
.custom-scrollbar {
  &::-webkit-scrollbar {
    width: 6px;
  }
  &::-webkit-scrollbar-track {
    background: transparent;
  }
  &::-webkit-scrollbar-thumb {
    background: $border-color;
    border-radius: 3px;

    &:hover {
      background: color.adjust($border-color, $lightness: -10%);
    }
  }
}

// ============================================
// 技能相关样式
// ============================================
.skill-dot-wrapper {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  cursor: pointer;
  transition: all 0.2s ease;
  border-radius: 50%;
  background-color: transparent;

  &:hover {
    background-color: rgba(139, 92, 246, 0.1);
    transform: scale(1.1);
  }
}

.skill-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background-color: currentColor;
  display: block;
  transition: all 0.2s ease;
  box-shadow: 0 0 4px currentColor;
}

.skill-popover-content {
  background: white;
  border-radius: $radius-lg;
  overflow: hidden;
  box-shadow: $shadow-xl;
  width: 100%;
  max-width: 320px;
}

.skill-popover-header {
  padding: 12px 16px;
  border-bottom: 1px solid $border-color;
  background: linear-gradient(135deg, rgba(139, 92, 246, 0.05) 0%, rgba(139, 92, 246, 0.02) 100%);
  flex-shrink: 0;
}

.skill-popover-title {
  display: flex;
  align-items: center;
  font-size: 14px;
  color: $text-primary;
  font-family: $font-family-base;
}

.skill-list-container {
  max-height: 360px;
  overflow-y: auto;
  overflow-x: hidden;
  padding: 10px 12px;
  background: white;
  -webkit-overflow-scrolling: touch;

  &::-webkit-scrollbar {
    width: 6px;
  }

  &::-webkit-scrollbar-track {
    background: transparent;
  }

  &::-webkit-scrollbar-thumb {
    background: $border-color;
    border-radius: 3px;

    &:hover {
      background: color.adjust($border-color, $lightness: -10%);
    }
  }
}

.skill-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.skill-item {
  padding: 12px 14px;
  border-radius: $radius-md;
  border: 1px solid $border-color;
  background-color: $bg-subtle;
  transition: all 0.2s ease;
  cursor: default;
  flex-shrink: 0;

  &:hover {
    border-color: rgba(139, 92, 246, 0.3);
    background-color: rgba(139, 92, 246, 0.05);
    transform: translateY(-1px);
    box-shadow: $shadow-sm;
  }
}

.skill-item-header {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
}

.skill-icon {
  color: $info-color;
  flex-shrink: 0;
  font-size: 14px;
}

.skill-name {
  font-size: 13px;
  font-weight: 600;
  color: $text-primary;
  font-family: $font-family-base;
  text-transform: capitalize;
  word-break: break-word;
}

.skill-description {
  font-size: 12px;
  color: $text-secondary;
  line-height: 1.5;
  margin-left: 22px;
  font-family: $font-family-base;
  word-break: break-word;
}
</style>
