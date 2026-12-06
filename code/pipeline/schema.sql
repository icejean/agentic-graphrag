-- 税收法规库爬取 schema
-- DB: tax_regulation（独立库）
-- 原则：P1 只存 raw，粒度/层级列留空，P2 回填

-- 文件主表
CREATE TABLE IF NOT EXISTS documents (
  id            BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  article_id    VARCHAR(64)  NOT NULL UNIQUE,   -- 官方 articleId（如 5235333）
  title         TEXT,
  sub_title     TEXT,
  channel_code  VARCHAR(32),                    -- c100012 等
  channel_name  VARCHAR(64),                    -- 税务规范性文件 等
  effect_level  VARCHAR(32),                    -- 全文有效 / 部分有效 / ...
  issue_date    VARCHAR(32),                    -- 成文日期
  publish_date  VARCHAR(32),                    -- 发布日期
  url           VARCHAR(512),
  content_html  MEDIUMTEXT,                     -- arc_cont 原始 HTML（含内联 <a> 引用、附件链接）
  raw_meta      JSON,                           -- domainMetaList 全量元数据
  created_at    DATETIME DEFAULT CURRENT_TIMESTAMP,
  updated_at    DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 关联表（关联文件/解读/问答/指引/未知 —— relation_type 灵活，不硬编码）
CREATE TABLE IF NOT EXISTS associations (
  id            BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  document_id   BIGINT UNSIGNED NOT NULL,       -- 源文件 documents.id
  relation_type VARCHAR(64) NOT NULL,           -- policyDocument/policyInterpretation/policyQA/policyGuidance/...
  title         TEXT,
  url           VARCHAR(512),
  article_id    VARCHAR(64),                    -- 关联目标 articleId（能解析出则填）
  raw           JSON,                           -- 原始 item 整包
  UNIQUE KEY uq_assoc (document_id, relation_type, article_id),
  KEY idx_assoc_doc (document_id),
  KEY idx_assoc_target (article_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 内联引用表（正文里的 <a> 交叉引用，条款级）
CREATE TABLE IF NOT EXISTS inline_refs (
  id                  BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  document_id         BIGINT UNSIGNED NOT NULL, -- 源文件
  ref_text            TEXT,                     -- 锚文本（《...公告》）
  ref_context         TEXT,                     -- 所在完整句（含「第六条第一项第3点」原文）
  target_url          VARCHAR(512),
  target_article_id   VARCHAR(64),              -- 从 URL 提取
  position            INT UNSIGNED,             -- 正文 HTML 内偏移，P2 靠它重新定位源层级
  source_granularity  VARCHAR(64) NULL,         -- 留空，P2 回填（引用落在源文件哪条/款）
  target_granularity  VARCHAR(64) NULL,         -- 留空，P2 回填（引用指向目标的粒度）
  KEY idx_ref_doc (document_id),
  KEY idx_ref_target (target_article_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 条文层级表（已废弃，被 clauses_llm 取代；2026-11-22 删表）
-- CREATE TABLE IF NOT EXISTS clauses (...) -- 旧规则版解析器产物，不再使用

-- 附件表
CREATE TABLE IF NOT EXISTS attachments (
  id               BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  document_id      BIGINT UNSIGNED NOT NULL,
  filename         VARCHAR(512),
  url              VARCHAR(512),
  file_type        VARCHAR(32),                 -- .doc/.docx/.pdf/...
  downloaded_path  VARCHAR(512) NULL,           -- 本地路径（P2 需要时再下）
  KEY idx_att_doc (document_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
