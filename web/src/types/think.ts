/** t16 思考过程单项 */
export interface ThinkItem {
  agent: string
  message: string
}

/** 图表配置（t04 数据格式） */
export interface ChartConfig {
  template_code: string
  columns: string[]
  data: any[]
  row_count?: number
  axis?: {
    x?: { name: string }
    y?: { name: string }
    series?: { name: string }
  }
  title?: string
  sql_statement?: string
  recommended_questions?: string[]
}
