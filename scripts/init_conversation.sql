-- 会话实体表 t_conversation
-- 2026-08-21：会话管理地基。chat_id 由后端生成/登记,作为会话的唯一权威标识,
-- 替代 t_user_qa_record 中散列的 chat_id 归属判断。
-- 幂等：CREATE TABLE IF NOT EXISTS / CREATE INDEX IF NOT EXISTS,重复执行安全。

CREATE TABLE IF NOT EXISTS t_conversation (
    id              BIGSERIAL PRIMARY KEY,
    chat_id         VARCHAR(100) NOT NULL UNIQUE,          -- 对外会话标识
    user_id         BIGINT NOT NULL,                       -- 归属用户
    title           VARCHAR(200) NOT NULL DEFAULT '',      -- 会话标题(首问截断或 LLM 摘要)
    qa_type         VARCHAR(50)  NOT NULL DEFAULT 'DATABASE_QA',  -- 会话类型
    datasource_id   BIGINT,                                -- 默认数据源
    status          VARCHAR(20)  NOT NULL DEFAULT 'active',-- active / archived / deleted
    last_active_at  TIMESTAMP,                             -- 最后活跃时间
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE  t_conversation IS '会话实体表';
COMMENT ON COLUMN t_conversation.chat_id IS '对外会话标识(唯一)';
COMMENT ON COLUMN t_conversation.user_id IS '归属用户ID';
COMMENT ON COLUMN t_conversation.title IS '会话标题';
COMMENT ON COLUMN t_conversation.qa_type IS '会话类型: DATABASE_QA/COMMON_QA 等';
COMMENT ON COLUMN t_conversation.datasource_id IS '默认数据源ID';
COMMENT ON COLUMN t_conversation.status IS '状态: active/archived/deleted';
COMMENT ON COLUMN t_conversation.last_active_at IS '最后活跃时间';

-- 会话列表查询索引:按用户 + 类型 + 活跃时间排序
CREATE INDEX IF NOT EXISTS idx_conversation_user
    ON t_conversation (user_id, qa_type, last_active_at DESC);

-- 消息回放索引:t_user_qa_record 按 (chat_id, user_id, id) 回放会话消息
-- 覆盖 get_conversation / _load_context_from_db / query_user_record 的查询模式
CREATE INDEX IF NOT EXISTS idx_qa_record_chat_user_id
    ON t_user_qa_record (chat_id, user_id, id);
