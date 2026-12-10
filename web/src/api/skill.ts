/**
 * 技能相关 API 封装（对接 t_skill 表的 SkillRegistry CRUD）
 */
import { useUserStore } from '@/store/business/userStore'

export interface SkillStep {
  name:
    | 'sql_fetcher'
    | 'analyst'
    | 'chart_tool'
    | 'reporter'
    | 'sql_execute'
    | 'sql_generate'
    | 'terminology_search'
    | 'qa_example_search'
  task: string
  parallel_group: number
}

export interface SkillPayload {
  name: string
  display_name: string
  description?: string
  steps: SkillStep[]
}

interface ApiError extends Error {
  code?: number
  msg?: string
}

const BASE_URL = `${location.origin}/sanic/system/skill`

const getHeaders = () => {
  const userStore = useUserStore()
  return {
    Authorization: `Bearer ${userStore.getUserToken()}`,
    'Content-Type': 'application/json',
  }
}

async function parseRes(res: Response, fallbackMsg: string) {
  const data = await res.json().catch(() => ({}))
  if (data.code !== 200) {
    const error: ApiError = new Error(data.msg || fallbackMsg)
    error.code = data.code
    error.msg = data.msg
    throw error
  }
  return data
}

/**
 * 获取技能列表（系统内置 + 用户自己的）
 */
export async function fetch_skill_list() {
  const url = new URL(`${BASE_URL}`)
  const req = new Request(url, {
    mode: 'cors',
    method: 'get',
    headers: getHeaders(),
  })
  const res = await fetch(req)
  const data = await parseRes(res, '获取技能列表失败')
  return data.data || []
}

/**
 * 获取技能详情（含 steps）
 * @param id 技能 ID
 */
export async function fetch_skill_detail(id: number) {
  const url = new URL(`${BASE_URL}/${id}`)
  const req = new Request(url, {
    mode: 'cors',
    method: 'get',
    headers: getHeaders(),
  })
  const res = await fetch(req)
  const data = await parseRes(res, '获取技能详情失败')
  return data.data
}

/**
 * 创建技能
 * @param data { name, display_name, description, steps: [{name, task, parallel_group}] }
 */
export async function create_skill(data: SkillPayload) {
  const url = new URL(`${BASE_URL}`)
  const req = new Request(url, {
    mode: 'cors',
    method: 'post',
    headers: getHeaders(),
    body: JSON.stringify(data),
  })
  const res = await fetch(req)
  return parseRes(res, '创建技能失败')
}

/**
 * 更新技能
 * @param id 技能 ID
 * @param data 可更新字段（name/display_name/description/steps/enabled）
 */
export async function update_skill(
  id: number,
  data: Partial<SkillPayload> & { enabled?: boolean },
) {
  const url = new URL(`${BASE_URL}/${id}`)
  const req = new Request(url, {
    mode: 'cors',
    method: 'put',
    headers: getHeaders(),
    body: JSON.stringify(data),
  })
  const res = await fetch(req)
  return parseRes(res, '更新技能失败')
}

/**
 * 删除技能（仅创建者或 admin；内置技能不可删）
 * @param id 技能 ID
 */
export async function delete_skill(id: number) {
  const url = new URL(`${BASE_URL}/${id}`)
  const req = new Request(url, {
    mode: 'cors',
    method: 'delete',
    headers: getHeaders(),
  })
  const res = await fetch(req)
  return parseRes(res, '删除技能失败')
}
