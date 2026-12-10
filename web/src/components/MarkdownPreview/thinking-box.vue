<script lang="ts" setup>
import { computed, ref, watch } from 'vue'

interface ThinkingItem {
  agent: string
  message: string
}

const props = defineProps<{
  items: ThinkingItem[]
  isComplete: boolean
}>()

const isExpanded = ref(true)

// 思考完成时自动折叠
watch(
  () => props.isComplete,
  (complete) => {
    if (complete) {
      isExpanded.value = false
    }
  },
)

const headerText = computed(() => {
  if (!props.isComplete) return '🤔 思考中...'
  return `✓ 思考过程（${props.items.length} 步）`
})

const toggleExpand = () => {
  isExpanded.value = !isExpanded.value
}
</script>

<template>
  <div v-if="items.length > 0" class="thinking-box">
    <div class="thinking-header" @click="toggleExpand">
      <span class="thinking-header-text">{{ headerText }}</span>
      <span class="thinking-header-icon">{{ isExpanded ? '▾' : '▸' }}</span>
    </div>
    <div v-show="isExpanded" class="thinking-body">
      <div
        v-for="(item, index) in items"
        :key="index"
        class="thinking-item"
        :class="{ 'thinking-item-last': index === items.length - 1 && !props.isComplete }"
      >
        <span class="thinking-dot" />
        <span class="thinking-text">{{ item.message }}</span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.thinking-box {
  margin: 12px 0;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  overflow: hidden;
  background: #f9fafb;
}

.thinking-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 10px 14px;
  cursor: pointer;
  user-select: none;
  transition: background 0.15s;
}
.thinking-header:hover {
  background: #f3f4f6;
}

.thinking-header-text {
  font-size: 13px;
  font-weight: 500;
  color: #374151;
}

.thinking-header-icon {
  font-size: 12px;
  color: #9ca3af;
}

.thinking-body {
  border-top: 1px solid #e5e7eb;
  padding: 8px 0;
}

.thinking-item {
  display: flex;
  align-items: flex-start;
  padding: 6px 14px;
  gap: 10px;
}

.thinking-dot {
  flex-shrink: 0;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #d1d5db;
  margin-top: 6px;
}

.thinking-item-last .thinking-dot {
  background: #667eea;
  animation: pulse-dot 1s ease-in-out infinite;
}

@keyframes pulse-dot {
  0%, 100% { opacity: 0.4; }
  50% { opacity: 1; }
}

.thinking-text {
  font-size: 13px;
  color: #6b7280;
  line-height: 1.5;
}
</style>
