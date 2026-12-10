/**
 * 数据源相关 API 封装
 */
import { useUserStore } from '@/store/business/userStore'

type AuthMethod = 'get' | 'post'
type AuthBody = any

function authFetch(path: string, method: AuthMethod = 'get', body?: AuthBody) {
  const userStore = useUserStore()
  const token = userStore.getUserToken()
  const url = new URL(`${location.origin}/sanic${path}`)
  const headers: Record<string, string> = {
    Authorization: `Bearer ${token}`,
  }
  const init: RequestInit = { mode: 'cors', method, headers }
  if (body !== undefined && method === 'post') {
    headers['Content-Type'] = 'application/json'
    init.body = JSON.stringify(body)
  }
  return fetch(new Request(url, init))
}

function authFetchWithTimeout(path: string, body: any, timeoutMs: number) {
  const userStore = useUserStore()
  const token = userStore.getUserToken()
  const url = new URL(`${location.origin}/sanic${path}`)
  const controller = new AbortController()
  const timeoutId = setTimeout(() => controller.abort(), timeoutMs)
  return fetch(new Request(url, {
    mode: 'cors',
    method: 'post',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify(body),
    signal: controller.signal,
  })).finally(() => clearTimeout(timeoutId))
}

export async function fetch_datasource_list() {
  return authFetch('/datasource/list')
}

export async function fetch_datasource_table_list(dsId: number | string) {
  return authFetch(`/datasource/tableList/${dsId}`, 'post')
}

export async function fetch_datasource_field_list(tableId: number | string) {
  return authFetch(`/datasource/fieldList/${tableId}`, 'post')
}

export async function fetch_datasource_preview_data(dsId: number | string, buildData: any) {
  return authFetch('/datasource/previewData', 'post', { ...buildData, ds_id: dsId })
}

export async function save_datasource_table(tableData: any) {
  return authFetch('/datasource/saveTable', 'post', tableData)
}

export async function save_datasource_field(fieldData: any) {
  return authFetch('/datasource/saveField', 'post', fieldData)
}

export async function fetch_datasource_detail(id: number | string) {
  return authFetch(`/datasource/get/${id}`, 'post')
}

export async function delete_datasource(id: number | string) {
  return authFetch(`/datasource/delete/${id}`, 'post')
}

export async function fetch_neo4j_relation(dsId: number | string) {
  return authFetch(`/datasource/getNeo4jRelation/${dsId}`, 'post')
}

export async function check_datasource_connection(data: any) {
  return authFetch('/datasource/check', 'post', data)
}

export async function fetch_tables_by_conf(data: any) {
  return authFetch('/datasource/getTablesByConf', 'post', data)
}

export async function add_datasource(data: any) {
  return authFetch('/datasource/add', 'post', data)
}

export async function update_datasource(data: any) {
  return authFetch('/datasource/update', 'post', data)
}

export async function sync_datasource_tables(dsId: number | string, tables: any[], isSelectAll: boolean = false) {
  const tableCount = tables.length
  const timeoutMinutes = Math.min(Math.max(5, Math.ceil(tableCount / 100)), 30)
  return authFetchWithTimeout(
    `/datasource/syncTables/${dsId}`,
    { tables, is_select_all: isSelectAll },
    timeoutMinutes * 60 * 1000,
  )
}

export async function get_authorized_users(datasourceId: number) {
  return authFetch(`/datasource/getAuthorizedUsers/${datasourceId}`, 'post')
}

export async function authorize_datasource(datasourceId: number, userIds: number[]) {
  return authFetch('/datasource/authorize', 'post', {
    datasource_id: datasourceId,
    user_ids: userIds,
  })
}
