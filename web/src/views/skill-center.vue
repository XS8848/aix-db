<script lang="ts" setup>
import { computed, onMounted, ref } from 'vue'
import { useDialog, useMessage } from 'naive-ui'
import { useRouter } from 'vue-router'
import {
  create_skill,
  delete_skill,
  fetch_skill_detail,
  fetch_skill_list,
  update_skill,
  type SkillPayload,
  type SkillStep,
} from '@/api/skill'

defineOptions({ name: 'SkillCenter' })

const router = useRouter()
const dialog = useDialog()
const message = useMessage()

interface SkillItem {
  id: number
  name: string
  display_name: string
  description: string
  created_by: number
  version: number
  updated_at: string
}

const skillList = ref<SkillItem[]>([])
const loadingSkills = ref(false)
const skillSearchKeyword = ref('')

// ── 创建/编辑弹窗 ──
const showForm = ref(false)
const formSaving = ref(false)
const editingId = ref<number | null>(null)
const NODE_OPTIONS: Array<{ label: string; value: SkillStep['name'] }> = [
  { label: '数据工程师（取数）', value: 'sql_fetcher' },
  { label: '数据分析师', value: 'analyst' },
  { label: '图表', value: 'chart_tool' },
  { label: '报告撰写', value: 'reporter' },
  { label: '工具：执行 SQL（task 写 SQL 模板）', value: 'sql_execute' },
  { label: '工具：生成 SQL', value: 'sql_generate' },
  { label: '工具：术语检索', value: 'terminology_search' },
  { label: '工具：SQL 示例检索', value: 'qa_example_search' },
]

const form = ref({
  name: '',
  display_name: '',
  description: '',
  steps: [] as SkillStep[],
})

const filteredSkillList = computed(() => {
  const kw = skillSearchKeyword.value.trim().toLowerCase()
  if (!kw) return skillList.value
  return skillList.value.filter(
    (s) =>
      s.name.toLowerCase().includes(kw)
      || s.display_name.toLowerCase().includes(kw)
      || (s.description && s.description.toLowerCase().includes(kw)),
  )
})

async function loadSkills() {
  if (loadingSkills.value) return
  loadingSkills.value = true
  try {
    skillList.value = await fetch_skill_list()
  } catch (e: unknown) {
    message.error(errMsg(e, '获取技能列表失败'))
  } finally {
    loadingSkills.value = false
  }
}

function handleBack() {
  router.push({ name: 'ChatIndex' })
}

// ── 创建/编辑 ──
function openCreate() {
  editingId.value = null
  form.value = {
    name: '',
    display_name: '',
    description: '',
    steps: [{ name: 'sql_fetcher', task: '{query}', parallel_group: 0 }],
  }
  showForm.value = true
}

async function openEdit(item: SkillItem) {
  editingId.value = item.id
  try {
    const detail = await fetch_skill_detail(item.id)
    form.value = {
      name: detail.name || '',
      display_name: detail.display_name || '',
      description: detail.description || '',
      steps: (detail.steps || []).map((s: SkillStep) => ({
        name: s.name,
        task: s.task,
        parallel_group: s.parallel_group ?? 0,
      })),
    }
    if (form.value.steps.length === 0) {
      form.value.steps = [{ name: 'sql_fetcher', task: '{query}', parallel_group: 0 }]
    }
    showForm.value = true
  } catch (e: unknown) {
    message.error(errMsg(e, '获取技能详情失败'))
  }
}

function addStep() {
  form.value.steps.push({ name: 'sql_fetcher', task: '', parallel_group: 0 })
}

function removeStep(index: number) {
  form.value.steps.splice(index, 1)
}

function validateForm(): string {
  if (!form.value.name.trim()) return '技能名称不能为空'
  if (!form.value.display_name.trim()) return '展示名称不能为空'
  if (form.value.steps.length === 0) return '至少需要一个步骤'
  for (const s of form.value.steps) {
    if (!s.task.trim()) return '步骤任务描述不能为空'
  }
  return ''
}

async function handleSave() {
  const errMsg = validateForm()
  if (errMsg) {
    message.warning(errMsg)
    return
  }
  formSaving.value = true
  const payload: SkillPayload = {
    name: form.value.name.trim(),
    display_name: form.value.display_name.trim(),
    description: form.value.description.trim(),
    steps: form.value.steps.map((s) => ({
      name: s.name,
      task: s.task.trim(),
      parallel_group: Number(s.parallel_group) || 0,
    })),
  }
  try {
    if (editingId.value !== null) {
      await update_skill(editingId.value, payload)
      message.success('技能已更新')
    } else {
      await create_skill(payload)
      message.success('技能已创建')
    }
    showForm.value = false
    await loadSkills()
  } catch (e: unknown) {
    message.error(errMsg(e, '保存失败'))
  } finally {
    formSaving.value = false
  }
}

// ── 删除 ──
function handleDelete(item: SkillItem) {
  dialog.warning({
    title: '确认删除',
    content: `确定要删除技能「${item.display_name || item.name}」吗？`,
    positiveText: '删除',
    negativeText: '取消',
    onPositiveClick: async () => {
      try {
        await delete_skill(item.id)
        message.success('删除成功')
        await loadSkills()
      } catch (e: unknown) {
        message.error(errMsg(e, '删除失败'))
      }
    },
  })
}

const isBuiltin = (item: SkillItem) => item.created_by === 0

function errMsg(e: unknown, fallback: string): string {
  if (e && typeof e === 'object' && 'msg' in e && typeof e.msg === 'string') return e.msg
  if (e instanceof Error) return e.message
  return fallback
}

onMounted(() => {
  loadSkills()
})
</script>

<template>
  <div class="skill-center-page">
    <div class="skill-center-header">
      <div
        class="skill-center-back"
        @click="handleBack"
      >
        <div class="i-hugeicons:arrow-left-01 text-20"></div>
        <span>返回</span>
      </div>
      <h1 class="skill-center-title">
        <div class="skill-center-title-icon i-hugeicons:magic-wand-01 text-22 mr-2"></div>
        技能中心
      </h1>
      <div class="skill-center-header-actions">
        <n-button
          type="primary"
          size="small"
          @click="openCreate"
        >
          <template #icon>
            <div class="i-carbon-add text-16"></div>
          </template>
          新建技能
        </n-button>
      </div>
    </div>
    <div class="skill-center-search-wrap">
      <n-input
        v-model:value="skillSearchKeyword"
        placeholder="搜索技能名称或描述..."
        clearable
        size="large"
        class="skill-center-search"
      >
        <template #prefix>
          <div class="i-hugeicons:search-01 text-18 text-muted"></div>
        </template>
      </n-input>
    </div>
    <div class="skill-center-body">
      <div
        v-if="loadingSkills"
        class="skill-center-loading"
      >
        <n-spin size="medium" />
        <span class="ml-2 text-gray-500">加载中...</span>
      </div>
      <div
        v-else-if="filteredSkillList.length === 0"
        class="skill-center-empty"
      >
        <div class="i-hugeicons:magic-wand-01 text-40 text-gray-300 mb-3"></div>
        <span class="text-gray-400">{{ skillSearchKeyword ? '未找到匹配技能' : '暂无可用技能，点击右上角「新建技能」创建' }}</span>
      </div>
      <div
        v-else
        class="skill-center-cards"
      >
        <div
          v-for="skill in filteredSkillList"
          :key="skill.id"
          class="skill-center-card"
        >
          <div class="skill-center-card-header">
            <div class="skill-center-card-icon">
              <div class="i-hugeicons:magic-wand-01 text-18"></div>
            </div>
            <span class="skill-center-card-name">{{ skill.display_name || skill.name }}</span>
            <n-tag
              v-if="isBuiltin(skill)"
              type="info"
              size="small"
              round
            >
              内置
            </n-tag>
            <span class="skill-center-card-version">v{{ skill.version }}</span>
          </div>
          <div class="skill-center-card-desc">
            {{ skill.description || '暂无描述' }}
          </div>
          <div class="skill-center-card-meta">
            <span class="skill-center-card-key">{{ skill.name }}</span>
          </div>
          <div class="skill-center-card-actions">
            <n-button
              text
              size="small"
              type="primary"
              @click="openEdit(skill)"
            >
              编辑
            </n-button>
            <n-divider vertical />
            <n-button
              v-if="!isBuiltin(skill)"
              text
              size="small"
              type="error"
              @click="handleDelete(skill)"
            >
              删除
            </n-button>
          </div>
        </div>
      </div>
    </div>

    <!-- 创建/编辑弹窗 -->
    <n-modal
      v-model:show="showForm"
      preset="card"
      :title="editingId !== null ? '编辑技能' : '新建技能'"
      class="skill-form-modal"
      :style="{ width: '720px' }"
    >
      <n-form
        label-placement="top"
        :show-feedback="false"
      >
        <n-form-item label="唯一名称（英文标识，如 quick_fetch）">
          <n-input
            v-model:value="form.name"
            placeholder="技能唯一名称"
          />
        </n-form-item>
        <n-form-item label="展示名称">
          <n-input
            v-model:value="form.display_name"
            placeholder="如：快速取数"
          />
        </n-form-item>
        <n-form-item label="描述">
          <n-input
            v-model:value="form.description"
            type="textarea"
            :rows="2"
            placeholder="技能用途说明"
          />
        </n-form-item>

        <n-form-item label="执行步骤（task 支持 {query} 占位符，将替换为用户的提问）">
          <div class="skill-steps-editor">
            <div
              v-for="(step, index) in form.steps"
              :key="index"
              class="skill-step-row"
            >
              <n-select
                v-model:value="step.name"
                :options="NODE_OPTIONS"
                class="skill-step-node"
                size="small"
              />
              <n-input
                v-model:value="step.task"
                placeholder="任务描述，如：{query} 请按趋势分析"
                size="small"
                class="skill-step-task"
              />
              <n-input-number
                v-model:value="step.parallel_group"
                :min="0"
                size="small"
                class="skill-step-group"
              />
              <n-button
                quaternary
                circle
                size="small"
                type="error"
                @click="removeStep(index)"
              >
                <template #icon>
                  <div class="i-carbon-close text-14"></div>
                </template>
              </n-button>
            </div>
            <n-button
              size="small"
              dashed
              block
              @click="addStep"
            >
              <template #icon>
                <div class="i-carbon-add text-14"></div>
              </template>
              添加步骤
            </n-button>
            <div class="skill-step-hint">parallel_group：同组步骤并行执行，不同组按顺序执行（0=第一批）</div>
          </div>
        </n-form-item>
      </n-form>
      <template #footer>
        <div class="skill-form-footer">
          <n-button
            :loading="formSaving"
            type="primary"
            @click="handleSave"
          >
            保存
          </n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>

<style lang="scss" scoped>
$font-family-base: 'Inter', 'SF Pro Display', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto,
  'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif;
$text-primary: #1e293b;
$text-secondary: #64748b;
$text-muted: #94a3b8;
$border-color: #e2e8f0;
$radius-md: 12px;
$radius-lg: 16px;
$primary-color: #7e6bf2;

.skill-center-page {
  height: 100%;
  display: flex;
  flex-direction: column;
  min-height: 0;
  font-family: $font-family-base;

  .skill-center-header {
    flex-shrink: 0;
    padding: 20px 24px 16px;
    display: flex;
    align-items: center;
    gap: 12px;

    .skill-center-back {
      display: flex;
      align-items: center;
      gap: 6px;
      cursor: pointer;
      color: $text-secondary;
      font-size: 14px;
      transition: color 0.2s;

      &:hover {
        color: $primary-color;
      }
    }

    .skill-center-title {
      flex: 1;
      display: flex;
      align-items: center;
      font-size: 20px;
      font-weight: 600;
      color: $text-primary;
      margin: 0;
    }

    .skill-center-title-icon {
      color: $primary-color;
    }

    .skill-center-header-actions {
      flex-shrink: 0;
    }
  }

  .skill-center-search-wrap {
    flex-shrink: 0;
    padding: 0 24px 16px;

    .skill-center-search {
      max-width: 480px;
    }
  }

  .skill-center-body {
    flex: 1;
    overflow-y: auto;
    padding: 0 24px 24px;
    min-height: 0;

    .skill-center-loading,
    .skill-center-empty {
      display: flex;
      align-items: center;
      justify-content: center;
      height: 240px;
      color: $text-muted;
      flex-direction: column;
      gap: 8px;
    }

    .skill-center-cards {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
      gap: 16px;

      .skill-center-card {
        background: #fff;
        border: 1px solid $border-color;
        border-radius: $radius-md;
        padding: 16px;
        transition: box-shadow 0.2s, border-color 0.2s;

        &:hover {
          box-shadow: 0 4px 16px rgba(0, 0, 0, 0.06);
          border-color: rgba($primary-color, 0.4);
        }

        .skill-center-card-header {
          display: flex;
          align-items: center;
          gap: 8px;

          .skill-center-card-icon {
            width: 32px;
            height: 32px;
            border-radius: 8px;
            background: rgba($primary-color, 0.1);
            color: $primary-color;
            display: flex;
            align-items: center;
            justify-content: center;
            flex-shrink: 0;
          }

          .skill-center-card-name {
            font-weight: 600;
            font-size: 15px;
            color: $text-primary;
            overflow: hidden;
            text-overflow: ellipsis;
            white-space: nowrap;
          }

          .skill-center-card-version {
            margin-left: auto;
            font-size: 12px;
            color: $text-muted;
            flex-shrink: 0;
          }
        }

        .skill-center-card-desc {
          margin-top: 10px;
          font-size: 13px;
          color: $text-secondary;
          line-height: 1.5;
          display: -webkit-box;
          -webkit-line-clamp: 2;
          -webkit-box-orient: vertical;
          overflow: hidden;
          min-height: 39px;
        }

        .skill-center-card-meta {
          margin-top: 8px;

          .skill-center-card-key {
            font-size: 12px;
            color: $text-muted;
            background: #f1f5f9;
            padding: 2px 8px;
            border-radius: 6px;
          }
        }

        .skill-center-card-actions {
          margin-top: 12px;
          padding-top: 10px;
          border-top: 1px solid #f1f5f9;
          display: flex;
          align-items: center;
        }
      }
    }
  }
}

.skill-form-modal {
  .skill-steps-editor {
    width: 100%;

    .skill-step-row {
      display: flex;
      align-items: center;
      gap: 8px;
      margin-bottom: 8px;

      .skill-step-node {
        width: 180px;
        flex-shrink: 0;
      }

      .skill-step-task {
        flex: 1;
      }

      .skill-step-group {
        width: 90px;
        flex-shrink: 0;
      }
    }

    .skill-step-hint {
      margin-top: 8px;
      font-size: 12px;
      color: $text-muted;
    }
  }

  .skill-form-footer {
    display: flex;
    justify-content: flex-end;
  }
}
</style>
