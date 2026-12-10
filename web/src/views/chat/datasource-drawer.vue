<script lang="ts" setup>
const props = withDefaults(defineProps<{
  show: boolean
  datasources: any[]
  selectedId?: number | string | null
  loading?: boolean
}>(), {
  show: false,
  datasources: () => [],
  selectedId: null,
  loading: false,
})

const emit = defineEmits<{
  'update:show': [value: boolean]
  confirm: [datasource: any]
  cancel: []
}>()

const keyword = ref('')
const pendingDatasourceId = ref<number | string | null>(props.selectedId)

const visible = computed({
  get: () => props.show,
  set: (value: boolean) => {
    emit('update:show', value)
    if (!value) {
      emit('cancel')
    }
  },
})

watch(
  () => props.show,
  (show) => {
    if (show) {
      pendingDatasourceId.value = props.selectedId ?? null
      keyword.value = ''
    }
  },
)

watch(
  () => props.selectedId,
  (selectedId) => {
    if (!props.show) {
      pendingDatasourceId.value = selectedId ?? null
    }
  },
)

const filteredDatasources = computed(() => {
  const query = keyword.value.trim().toLowerCase()
  if (!query) {
    return props.datasources
  }

  return props.datasources.filter((item: any) => {
    const name = `${item?.name || ''}`.toLowerCase()
    const type = `${item?.type || item?.type_name || ''}`.toLowerCase()
    const description = `${item?.description || ''}`.toLowerCase()
    return name.includes(query) || type.includes(query) || description.includes(query)
  })
})

const selectedDatasource = computed(() =>
  props.datasources.find((item: any) => item.id === pendingDatasourceId.value),
)

const selectDatasource = (datasource: any) => {
  pendingDatasourceId.value = datasource.id
}

const confirmSelection = () => {
  if (!selectedDatasource.value) {
    return
  }

  emit('confirm', selectedDatasource.value)
  emit('update:show', false)
}

const cancelSelection = () => {
  emit('cancel')
  emit('update:show', false)
}

const datasourceType = (datasource: any) => {
  return datasource?.type_name || datasource?.type || 'Datasource'
}

const datasourceMeta = (datasource: any) => {
  const tableCount = datasource?.num ?? datasource?.table_count ?? datasource?.tables_count
  if (tableCount !== undefined && tableCount !== null && tableCount !== '') {
    return `${tableCount} 张表`
  }
  return datasourceType(datasource)
}
</script>

<template>
  <n-drawer
    v-model:show="visible"
    placement="bottom"
    :height="'calc(100vh - 96px)'"
    :trap-focus="false"
    :block-scroll="false"
    class="datasource-drawer"
  >
    <n-drawer-content
      closable
      body-content-class="datasource-drawer-body"
      footer-class="datasource-drawer-footer"
      @close="cancelSelection"
    >
      <template #header>
        <div class="datasource-drawer-header">
          <div class="drawer-title">
            选择数据源
          </div>
          <n-input
            v-model:value="keyword"
            clearable
            placeholder="搜索数据源"
            class="drawer-search"
          >
            <template #prefix>
              <div class="i-hugeicons:search-01 text-16 text-gray-400"></div>
            </template>
          </n-input>
        </div>
      </template>

      <n-spin :show="loading">
        <div
          v-if="filteredDatasources.length"
          class="datasource-card-grid"
        >
          <button
            v-for="datasource in filteredDatasources"
            :key="datasource.id"
            type="button"
            class="datasource-card"
            :class="{ selected: datasource.id === pendingDatasourceId }"
            @click="selectDatasource(datasource)"
            @dblclick="() => { selectDatasource(datasource); confirmSelection() }"
          >
            <div class="card-main">
              <div class="card-icon">
                <div class="i-hugeicons:database-01 text-22"></div>
              </div>
              <div class="card-title-block">
                <div
                  class="card-title"
                  :title="datasource.name"
                >
                  {{ datasource.name || '未命名数据源' }}
                </div>
                <div class="card-type">
                  {{ datasourceType(datasource) }}
                </div>
              </div>
            </div>
            <div
              class="card-description"
              :title="datasource.description || datasourceMeta(datasource)"
            >
              {{ datasource.description || datasourceMeta(datasource) }}
            </div>
            <div class="card-footer">
              <span>{{ datasourceMeta(datasource) }}</span>
              <div
                v-if="datasource.id === pendingDatasourceId"
                class="i-hugeicons:tick-02 text-18 text-[#3B5CFF]"
              ></div>
            </div>
          </button>
        </div>

        <div
          v-else
          class="datasource-empty"
        >
          <div class="i-hugeicons:database-01 text-34 opacity-30"></div>
          <div class="empty-title">
            {{ keyword ? '未找到相关数据源' : '暂无可用数据源' }}
          </div>
          <div class="empty-subtitle">
            {{ keyword ? '换个关键词试试' : '请先在数据源管理中创建并授权数据源' }}
          </div>
        </div>
      </n-spin>

      <template #footer>
        <div class="drawer-actions">
          <n-button
            :disabled="loading"
            @click="cancelSelection"
          >
            取消
          </n-button>
          <n-button
            type="primary"
            :disabled="loading || !selectedDatasource"
            @click="confirmSelection"
          >
            确认
          </n-button>
        </div>
      </template>
    </n-drawer-content>
  </n-drawer>
</template>

<style lang="scss" scoped>
.datasource-drawer-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 24px;
  width: 100%;
}

.drawer-title {
  font-size: 18px;
  font-weight: 700;
  color: #1f2329;
  white-space: nowrap;
}

.drawer-search {
  width: min(360px, 48vw);
}

.datasource-card-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: 16px;
  padding: 2px 8px 8px;
}

.datasource-card {
  width: 100%;
  border: 1px solid #dee0e3;
  border-radius: 12px;
  background: #fff;
  padding: 16px;
  text-align: left;
  cursor: pointer;
  transition: border-color 0.18s ease, box-shadow 0.18s ease, background 0.18s ease;
}

.datasource-card:hover {
  border-color: rgba(59, 92, 255, 0.35);
  box-shadow: 0 6px 24px rgba(31, 35, 41, 0.08);
}

.datasource-card.selected {
  border-color: #3b5cff;
  background: rgba(59, 92, 255, 0.06);
}

.card-main {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.card-icon {
  width: 38px;
  height: 38px;
  border-radius: 10px;
  background: #f4f6fb;
  color: #3b5cff;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.card-title-block {
  min-width: 0;
}

.card-title {
  font-size: 16px;
  line-height: 24px;
  font-weight: 600;
  color: #1f2329;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.card-type {
  font-size: 12px;
  line-height: 20px;
  color: #646a73;
}

.card-description {
  margin-top: 12px;
  min-height: 44px;
  color: #646a73;
  font-size: 14px;
  line-height: 22px;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  word-break: break-word;
}

.card-footer {
  margin-top: 16px;
  height: 24px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  color: #646a73;
  font-size: 13px;
}

.datasource-empty {
  min-height: 360px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-direction: column;
  gap: 8px;
  color: #8f959e;
}

.empty-title {
  font-size: 15px;
  font-weight: 600;
  color: #646a73;
}

.empty-subtitle {
  font-size: 13px;
}

.drawer-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  width: 100%;
}

@media (max-width: 640px) {
  .datasource-drawer-header {
    align-items: stretch;
    flex-direction: column;
    gap: 12px;
  }

  .drawer-search {
    width: 100%;
  }

  .datasource-card-grid {
    grid-template-columns: 1fr;
  }
}
</style>

<style lang="scss">
.datasource-drawer {
  .n-drawer-content {
    border-radius: 18px 18px 0 0;
  }

  .datasource-drawer-body {
    padding: 16px 24px 20px;
    overflow-y: auto;
  }

  .datasource-drawer-footer {
    padding: 14px 24px 18px;
    border-top: 1px solid #eff1f5;
  }
}
</style>
