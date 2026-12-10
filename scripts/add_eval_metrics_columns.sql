-- 为 t_user_qa_record 增加 Agent 评估效率观测列（2026-08-20）
-- 用途：效率层指标 E-1（端到端耗时）、E-3（工具调用次数）的落库观测
-- 幂等：ADD COLUMN IF NOT EXISTS，重复执行安全；适用于 PostgreSQL

ALTER TABLE t_user_qa_record ADD COLUMN IF NOT EXISTS duration_ms BIGINT;
ALTER TABLE t_user_qa_record ADD COLUMN IF NOT EXISTS tool_call_count INTEGER;

COMMENT ON COLUMN t_user_qa_record.duration_ms IS '端到端耗时(ms)';
COMMENT ON COLUMN t_user_qa_record.tool_call_count IS '工具调用次数';
