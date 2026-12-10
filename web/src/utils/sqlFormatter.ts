function _formatSingleSQL(sql: string): string {
  let formatted = sql.trim()
  if (!formatted) return ''

  // Standardize spaces
  formatted = formatted.replace(/\s+/g, ' ')

  // Keywords to uppercase (basic set)
  const keywords = [
    'SELECT', 'FROM', 'WHERE', 'AND', 'OR', 'GROUP BY', 'ORDER BY',
    'LIMIT', 'OFFSET', 'HAVING', 'JOIN', 'LEFT JOIN', 'RIGHT JOIN',
    'INNER JOIN', 'OUTER JOIN', 'UNION', 'VALUES', 'INSERT INTO',
    'UPDATE', 'DELETE', 'CREATE TABLE', 'DROP TABLE', 'ALTER TABLE',
  ]

  keywords.forEach((kw) => {
    const regex = new RegExp(`\\b${kw}\\b`, 'gi')
    formatted = formatted.replace(regex, kw)
  })

  // Add newlines
  const newlines = [
    'SELECT', 'FROM', 'WHERE', 'GROUP BY', 'ORDER BY', 'LIMIT',
    'HAVING', 'JOIN', 'LEFT JOIN', 'RIGHT JOIN', 'INNER JOIN',
    'OUTER JOIN', 'UNION', 'VALUES', 'INSERT INTO', 'UPDATE', 'DELETE',
  ]

  newlines.forEach((kw) => {
    const regex = new RegExp(`\\b${kw}\\b`, 'g')
    formatted = formatted.replace(regex, `\n${kw}`)
  })

  // Fix comma spacing
  formatted = formatted.replace(/\s*,\s*/g, ',\n  ')

  const lines = formatted.split('\n')
  const indentedLines = lines.map((line) => {
    const trimmed = line.trim()
    if (!trimmed) return ''

    const startsWithKeyword = newlines.some((kw) => trimmed.startsWith(kw))
    if (startsWithKeyword) {
      return trimmed
    } else {
      return '  ' + trimmed
    }
  })

  return indentedLines.join('\n').trim()
}

export const formatSQL = (sql: string): string => {
  if (!sql) return ''
  // 按双换行拆分为多个条目（如 -- 1. ...\nSQL），分别格式化后拼回
  const entries = sql.split(/\n{2,}/)
  return entries.map((entry) => _formatSingleSQL(entry)).join('\n\n')
}
