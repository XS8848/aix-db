import { defineStore } from 'pinia'
import * as GlobalAPI from '@/api'
import * as TransformUtils from '@/components/MarkdownPreview/transform'

export interface BusinessState {
  writerList: any
  task_id: any
  record_id: number | null // 记录ID，用于查询SQL语句
  suggestedDisabled: boolean
}

export const useBusinessStore = defineStore('business-store', {
  state: (): BusinessState => {
    return {
      writerList: {},
      // 全局保存dify 任务id
      task_id: '',
      // 全局保存记录ID，用于查询SQL语句
      record_id: null,
      // 全局推荐问题禁用状态
      suggestedDisabled: false,
    }
  },
  actions: {
    clear_record_id() {
      this.record_id = null
    },
    update_writerList(writerList: any) {
      this.writerList = writerList
    },
    clearWriterList() {
      this.writerList = {}
    },
    update_task_id(task_id: string) {
      this.task_id = task_id
    },
    clear_task_id() {
      this.task_id = ''
    },
    // 设置推荐问题禁用状态
    set_suggested_disabled(disabled: boolean) {
      this.suggestedDisabled = disabled
    },
    /**
     * Event Stream 调用大模型python服务接口
     */
    async createAssistantWriterStylized(
      uuid: string,
      chat_id: string,
      writerOid: string,
      data: any,
    ): Promise<{
      error: number
      reader: ReadableStreamDefaultReader<string> | null
      needLogin: boolean
      permissionDenied?: boolean
      errorMessage?: string
    }> {
      return new Promise((resolve) => {
        const query_str = data.text
        const file_list = data.file_list
        const datasource_id = data.datasource_id
        const action = data.action || ''
        const processResponse = async (res: Response) => {
          if (res.status === 401) {
            // 登录失效
            return {
              error: 1,
              reader: null,
              needLogin: true,
              permissionDenied: false,
            }
          } else if (res.status === 403) {
            // 权限被拒绝
            try {
              const errorData = await res.json()
              return {
                error: 1,
                reader: null,
                needLogin: false,
                permissionDenied: true,
                errorMessage: errorData.msg || '您没有访问该数据源的权限，请联系管理员授权。',
              }
            } catch (e) {
              return {
                error: 1,
                reader: null,
                needLogin: false,
                permissionDenied: true,
                errorMessage: '您没有访问该数据源的权限，请联系管理员授权。',
              }
            }
          } else if (res.status === 200) {
            const reader = res.body!
              .pipeThrough(new TextDecoderStream())
              .pipeThrough(TransformUtils.splitStream('\n'))
              .pipeThrough(
                new TransformStream({
                  transform: (chunk, controller) => {
                    try {
                      // 只移除 SSE 的 data: 前缀，不用 split 避免内容中包含 data: 导致误切割
                      const trimmed = chunk.trim()
                      if (!trimmed.startsWith('data:')) return
                      const chunkData = trimmed.slice(5).trim()
                      if (!chunkData) return
                      const jsonChunk = JSON.parse(chunkData)
                      switch (jsonChunk.dataType) {
                        case 't11':
                          // t11 = 任务 ID（stop_chat 使用）；task_id 在 data 内。
                          // 只更新任务 ID，绝不进入回答内容流（否则会显示"问题: xxx"）
                          if (jsonChunk.data && jsonChunk.data.task_id) {
                            this.update_task_id(
                              jsonChunk.data.task_id,
                            )
                          }
                          break
                        case 't02':
                          if (
                            jsonChunk.data
                            && jsonChunk.data.content
                          ) {
                            controller.enqueue(
                              JSON.stringify(
                                jsonChunk.data,
                              ),
                            )
                          }
                          break
                        case 't04':
                          // t04 业务数据（SQL结果、图表数据），同时更新 writerList 和透传给渲染层
                          this.writerList = {
                            ...jsonChunk,
                            requestUuid: uuid,
                            chatId: chat_id,
                          }
                          // 传递完整结构，让 transform 能识别 dataType
                          if (jsonChunk.data) {
                            controller.enqueue(
                              JSON.stringify(jsonChunk),
                            )
                          }
                          break
                        case 't12':
                          // 处理record_id，存储到store中以便后续使用
                          if (jsonChunk.data && jsonChunk.data.record_id) {
                            this.record_id = jsonChunk.data.record_id
                          }
                          break
                        case 't14':
                          // 处理步骤进度信息，直接传递给前端组件显示
                          console.log('[DEBUG t14] jsonChunk:', JSON.stringify(jsonChunk))
                          if (jsonChunk.data && jsonChunk.data.type === 'step_progress') {
                            console.log('[DEBUG t14] enqueuing step_progress:', JSON.stringify(jsonChunk.data))
                            controller.enqueue(
                              JSON.stringify({
                                type: 'step_progress',
                                step: jsonChunk.data.step,
                                stepName: jsonChunk.data.stepName,
                                status: jsonChunk.data.status,
                                progressId: jsonChunk.data.progressId,
                              }),
                            )
                          }
                          break
                        case 't16':
                          // LLM 思考过程 → 前端思考框
                          if (jsonChunk.data && jsonChunk.data.type === 'llm_thinking') {
                            controller.enqueue(
                              JSON.stringify({
                                type: 'llm_thinking',
                                agent: jsonChunk.data.agent || '',
                                message: jsonChunk.data.message || '',
                              }),
                            )
                          }
                          break
                        case 't99':
                          // 流结束标记，通知下游关闭
                          controller.enqueue(
                            JSON.stringify({
                              done: true,
                            }),
                          )
                          break
                        default:
                                                // 可以在这里处理其他类型的 dataType
                      }
                    } catch (e) {
                      console.error(
                        'Error processing chunk:',
                        e,
                      )
                    }
                  },
                  flush: (controller) => {
                    controller.terminate()
                  },
                }),
              )
              .getReader()

            return {
              error: 0,
              reader,
              needLogin: false,
              permissionDenied: false,
            }
          } else {
            return {
              error: 1,
              reader: null,
              needLogin: false,
              permissionDenied: false,
            }
          }
        }

        // 调用后端接口拿大模型结果
        GlobalAPI.createOllama3Stylized(query_str, uuid, chat_id, file_list, datasource_id, action)
          .then(async (res) => resolve(await processResponse(res)))
          .catch((err) => {
            console.error('Request failed:', err)
            resolve({
              error: 1,
              reader: null,
              needLogin: false,
              permissionDenied: false,
            })
          })
      })
    },
  },
})
