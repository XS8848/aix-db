// import { mockEventStreamText } from '@/data'
// import { currentHost } from '@/utils/location'
// import request from '@/utils/request'

/**
 * Event Stream 调用大模型接口 Ollama3 (Fetch 调用)
 */
export async function createOllama3Stylized(text: string, uuid: string, chat_id: string, file_list: any[], datasource_id: string, action = '') {
  const userStore = useUserStore()
  const token = userStore.getUserToken()
  const url = new URL(`${location.origin}/sanic/chat/get_answer`)

  const controller = new AbortController()
  const timeoutId = setTimeout(() => {
    controller.abort()
  }, 18 * 60 * 1000) // 18分钟超时

  const req = new Request(url, {
    mode: 'cors',
    method: 'post',
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${token}`,
    },
    body: JSON.stringify({
      query: text,
      uuid,
      chat_id,
      file_list,
      datasource_id,
      ...(action ? { action } : {}),
    }),
    signal: controller.signal, // 添加超时信号
  })

  return fetch(req).finally(() => {
    clearTimeout(timeoutId) // 清除超时定时器
  })
}

/**
 * 用户登录
 * @param username
 * @param password
 * @returns
 */
export async function login(username: string, password: string) {
  const url = new URL(`${location.origin}/sanic/user/login`)
  const req = new Request(url, {
    mode: 'cors',
    method: 'post',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({
      username,
      password,
    }),
  })
  return fetch(req)
}

/**
 * 查询用户对话历史
 * @param page
 * @param limit
 * @returns
 */
export async function query_user_qa_record(page: number, limit: number, search_text: string, chat_id: string) {
  const userStore = useUserStore()
  const token = userStore.getUserToken()
  const url = new URL(`${location.origin}/sanic/user/query_user_record`)
  const req = new Request(url, {
    mode: 'cors',
    method: 'post',
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${token}`, // 添加 token 到头部
    },
    body: JSON.stringify({
      page,
      size: limit, // 后端期望的字段名是 size，不是 limit
      search_text,
      chat_id,
    }),
  })
  return fetch(req)
}

/**
 * 查询用户对话历史列表（优化版，只返回必要字段）
 * @param page
 * @param limit
 * @param search_text
 * @returns
 */
export async function query_user_record_list(page: number, limit: number, search_text: string) {
  const userStore = useUserStore()
  const token = userStore.getUserToken()
  const url = new URL(`${location.origin}/sanic/user/query_user_record_list`)
  const req = new Request(url, {
    mode: 'cors',
    method: 'post',
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${token}`, // 添加 token 到头部
    },
    body: JSON.stringify({
      page,
      size: limit, // 后端期望的字段名是 size，不是 limit
      search_text,
    }),
  })
  return fetch(req)
}

/**
 * 删除对话历史记录
 * @param page
 * @param limit
 * @returns
 */
export async function delete_user_record(ids: string[]) {
  const userStore = useUserStore()
  const token = userStore.getUserToken()
  const url = new URL(`${location.origin}/sanic/user/delete_user_record`)
  const req = new Request(url, {
    mode: 'cors',
    method: 'post',
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${token}`, // 添加 token 到头部
    },
    body: JSON.stringify({
      record_ids: ids,
    }),
  })
  return fetch(req)
}

/**
 * 获取记录SQL语句
 * @param record_id
 * @returns
 */
export async function get_record_sql(record_id: number) {
  const userStore = useUserStore()
  const token = userStore.getUserToken()
  const url = new URL(`${location.origin}/sanic/user/get_record_sql`)
  const req = new Request(url, {
    mode: 'cors',
    method: 'post',
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${token}`,
    },
    body: JSON.stringify({
      record_id,
    }),
  })
  return fetch(req)
}


/**
 * 查询项目列表
 * @param page
 * @param limit
 * @returns
 */
export async function query_demand_records(page: number, limit: number) {
  const userStore = useUserStore()
  const token = userStore.getUserToken()
  const url = new URL(`${location.origin}/sanic/ta/query_demand_records`)
  const req = new Request(url, {
    mode: 'cors',
    method: 'post',
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${token}`, // 添加 token 到头部
    },
    body: JSON.stringify({
      page,
      limit,
    }),
  })
  return fetch(req)
}

/**
 * 保存项目信息
 * @param project_data
 * @returns
 */
export async function insert_demand_manager(project_data: any) {
  const userStore = useUserStore()
  const token = userStore.getUserToken()
  const url = new URL(`${location.origin}/sanic/ta/insert_demand_manager`)
  const req = new Request(url, {
    mode: 'cors',
    method: 'post',
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${token}`, // 添加 token 到头部
    },
    body: JSON.stringify({
      project_data,
    }),
  })
  return fetch(req)
}

/**
 * 删除项目信息
 * @param id
 * @returns
 */
export async function delete_demand_records(id: number) {
  const userStore = useUserStore()
  const token = userStore.getUserToken()
  const url = new URL(`${location.origin}/sanic/ta/delete_demand_records`)
  const req = new Request(url, {
    mode: 'cors',
    method: 'post',
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${token}`, // 添加 token 到头部
    },
    body: JSON.stringify({
      id,
    }),
  })
  return fetch(req)
}

/**
 * 抽取功能点
 * @param doc_id
 * @returns
 */
export async function abstract_doc_func(doc_id: string) {
  const userStore = useUserStore()
  const token = userStore.getUserToken()
  const url = new URL(`${location.origin}/sanic/ta/abstract_doc_func`)
  const req = new Request(url, {
    mode: 'cors',
    method: 'post',
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${token}`, // 添加 token 到头部
    },
    body: JSON.stringify({
      doc_id,
    }),
  })
  return fetch(req)
}

/**
 * 停止对话
 * @param task_id
 * @param rating
 * @returns
 */
export async function stop_chat(task_id: string, qa_type = 'DATABASE_QA') {
  const userStore = useUserStore()
  const token = userStore.getUserToken()
  const url = new URL(`${location.origin}/sanic/chat/stop_chat`)
  const req = new Request(url, {
    mode: 'cors',
    method: 'post',
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${token}`, // 添加 token 到头部
    },
    body: JSON.stringify({
      task_id,
    }),
  })
  return fetch(req)
}

/**
 * 获取当前数据源下的最近问题，用于快捷提问
 * @param datasource_id
 * @returns
 */
export async function getRecentQuestions(datasource_id: string) {
  const userStore = useUserStore()
  const token = userStore.getUserToken()
  const url = new URL(`${location.origin}/sanic/chat/recent_questions/${datasource_id}`)
  const req = new Request(url, {
    mode: 'cors',
    method: 'get',
    headers: {
      'Authorization': `Bearer ${token}`,
    },
  })
  return fetch(req)
}

// 数据源相关 API 请使用 `./datasource` 模块

/**
 * 创建会话(后端生成 chat_id)
 */
export async function createConversation(data: { qa_type?: string; datasource_id?: number | null; title?: string }) {
  const userStore = useUserStore()
  const token = userStore.getUserToken()
  const url = new URL(`${location.origin}/sanic/chat/conversation`)
  const req = new Request(url, {
    mode: 'cors',
    method: 'post',
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${token}`,
    },
    body: JSON.stringify(data),
  })
  return fetch(req)
}

/**
 * 更新会话(重命名/归档/改默认数据源)
 */
export async function updateConversation(chatId: string, data: { title?: string; status?: string; datasource_id?: number | null }) {
  const userStore = useUserStore()
  const token = userStore.getUserToken()
  const url = new URL(`${location.origin}/sanic/chat/conversation/${chatId}`)
  const req = new Request(url, {
    mode: 'cors',
    method: 'put',
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${token}`,
    },
    body: JSON.stringify(data),
  })
  return fetch(req)
}

/**
 * 删除会话(软删)
 */
export async function deleteConversation(chatId: string) {
  const userStore = useUserStore()
  const token = userStore.getUserToken()
  const url = new URL(`${location.origin}/sanic/chat/conversation/${chatId}`)
  const req = new Request(url, {
    mode: 'cors',
    method: 'delete',
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${token}`,
    },
  })
  return fetch(req)
}
