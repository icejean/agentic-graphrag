-- 税收法规库 MySQL schema（tax_regulation 库）
-- 由 SHOW CREATE TABLE 从实际库导出，共 14 张表（含 P2/增量迁移后的最终结构）
-- 说明：documents/interpretations/guidance 已加 source/region/level/in_graph；
--       associations 已拆成 related_files/related_guidance/related_interpretations/related_qa；
--       clauses_llm 为 LLM 拆分条文层级；qa_gold 为 gold 题库。

-- ============ attachments ============
CREATE TABLE `attachments` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `document_id` bigint unsigned NOT NULL,
  `filename` varchar(512) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `url` varchar(512) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `file_type` varchar(32) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `downloaded_path` varchar(512) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `idx_att_doc` (`document_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ============ clauses_llm ============
CREATE TABLE `clauses_llm` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `document_id` bigint unsigned NOT NULL,
  `depth` int DEFAULT NULL,
  `seq` varchar(64) DEFAULT NULL,
  `content` text,
  `parent_id` bigint unsigned DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `idx_llm_doc` (`document_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- ============ documents ============
CREATE TABLE `documents` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `article_id` varchar(64) COLLATE utf8mb4_unicode_ci NOT NULL,
  `source` varchar(32) COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT 'fgk',
  `title` text COLLATE utf8mb4_unicode_ci,
  `sub_title` text COLLATE utf8mb4_unicode_ci,
  `channel_code` varchar(32) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `channel_name` varchar(64) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `region` varchar(64) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `level` varchar(16) COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT '全国',
  `effect_level` varchar(32) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `issue_date` varchar(32) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `publish_date` varchar(32) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `url` varchar(512) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `content_html` mediumtext COLLATE utf8mb4_unicode_ci,
  `raw_meta` json DEFAULT NULL,
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP,
  `updated_at` datetime DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  `structure_type` varchar(16) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `in_graph` tinyint(1) NOT NULL DEFAULT '0',
  `toc` text COLLATE utf8mb4_unicode_ci,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_doc_src_aid` (`source`,`article_id`),
  KEY `idx_doc_structure` (`structure_type`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ============ documents_gd_html_backup ============
CREATE TABLE `documents_gd_html_backup` (
  `id` bigint unsigned NOT NULL DEFAULT '0',
  `article_id` varchar(64) COLLATE utf8mb4_unicode_ci NOT NULL,
  `title` text COLLATE utf8mb4_unicode_ci,
  `content_html` mediumtext COLLATE utf8mb4_unicode_ci,
  `raw_meta` json DEFAULT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ============ guidance ============
CREATE TABLE `guidance` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `article_id` varchar(64) COLLATE utf8mb4_unicode_ci NOT NULL,
  `title` text COLLATE utf8mb4_unicode_ci,
  `channel_code` varchar(32) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `url` varchar(512) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `content_html` mediumtext COLLATE utf8mb4_unicode_ci,
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP,
  `in_graph` tinyint NOT NULL DEFAULT '0',
  PRIMARY KEY (`id`),
  UNIQUE KEY `article_id` (`article_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ============ inline_refs ============
CREATE TABLE `inline_refs` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `document_id` bigint unsigned NOT NULL,
  `ref_text` text COLLATE utf8mb4_unicode_ci,
  `ref_context` text COLLATE utf8mb4_unicode_ci,
  `target_url` varchar(512) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `target_article_id` varchar(64) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `position` int unsigned DEFAULT NULL,
  `source_granularity` varchar(64) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `target_granularity` varchar(64) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `source_clause_id` bigint unsigned DEFAULT NULL,
  `target_clause_id` bigint unsigned DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `idx_ref_doc` (`document_id`),
  KEY `idx_ref_target` (`target_article_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ============ interpretations ============
CREATE TABLE `interpretations` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `article_id` varchar(64) COLLATE utf8mb4_unicode_ci NOT NULL,
  `source` varchar(32) COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT 'fgk',
  `title` text COLLATE utf8mb4_unicode_ci,
  `channel_code` varchar(32) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `region` varchar(64) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `level` varchar(16) COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT '全国',
  `url` varchar(512) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `content_html` mediumtext COLLATE utf8mb4_unicode_ci,
  `in_graph` tinyint(1) NOT NULL DEFAULT '0',
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_interp_src_aid` (`source`,`article_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ============ llm_check_status ============
CREATE TABLE `llm_check_status` (
  `document_id` bigint unsigned NOT NULL,
  `status` varchar(16) DEFAULT NULL,
  `problems` json DEFAULT NULL,
  `updated_at` datetime DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`document_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- ============ llm_split_status ============
CREATE TABLE `llm_split_status` (
  `document_id` bigint unsigned NOT NULL,
  `status` varchar(16) DEFAULT NULL,
  `node_count` int DEFAULT NULL,
  `updated_at` datetime DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`document_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- ============ qa_gold ============
CREATE TABLE `qa_gold` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `assoc_id` bigint unsigned DEFAULT NULL COMMENT 'fgk associations.id(guangdong 为 NULL)',
  `source_document_id` bigint unsigned DEFAULT NULL,
  `question` text COLLATE utf8mb4_unicode_ci,
  `answer` text COLLATE utf8mb4_unicode_ci,
  `source_regulation` text COLLATE utf8mb4_unicode_ci,
  `answer_url` varchar(512) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `aging` varchar(32) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `effect_level` varchar(32) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `raw` json DEFAULT NULL,
  `created_at` datetime DEFAULT CURRENT_TIMESTAMP,
  `answer_type` varchar(32) COLLATE utf8mb4_unicode_ci DEFAULT NULL COMMENT '题型分类(LLM标注)',
  `source` varchar(32) COLLATE utf8mb4_unicode_ci NOT NULL DEFAULT 'fgk' COMMENT '来源渠道: fgk=全国政策问答 / guangdong=广东热点问答',
  `region` varchar(64) COLLATE utf8mb4_unicode_ci DEFAULT NULL COMMENT '地方口径: NULL=全国 / 广东省 / 深圳市 等',
  `source_item_id` varchar(128) COLLATE utf8mb4_unicode_ci DEFAULT NULL COMMENT '来源站内条目唯一ID(guangdong=content hash)',
  `gold_qualified` tinyint(1) DEFAULT NULL,
  `gold_reason` varchar(64) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `gold_core_regs` json DEFAULT NULL,
  `gold_outdated` tinyint(1) DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `assoc_id` (`assoc_id`),
  UNIQUE KEY `uq_source_item_id` (`source_item_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ============ related_files ============
CREATE TABLE `related_files` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `document_id` bigint unsigned NOT NULL,
  `related_document_id` bigint unsigned DEFAULT NULL,
  `title` text COLLATE utf8mb4_unicode_ci,
  `url` varchar(512) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `article_id` varchar(64) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `aging` varchar(32) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `effectlevel` varchar(32) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `writtentext` text COLLATE utf8mb4_unicode_ci,
  `raw` json DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_relfile` (`document_id`,`article_id`),
  KEY `idx_relfile_doc` (`document_id`),
  KEY `idx_relfile_target` (`related_document_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ============ related_guidance ============
CREATE TABLE `related_guidance` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `document_id` bigint unsigned NOT NULL,
  `title` text COLLATE utf8mb4_unicode_ci,
  `url` varchar(512) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `article_id` varchar(64) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `aging` varchar(32) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `effectlevel` varchar(32) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `writtentext` text COLLATE utf8mb4_unicode_ci,
  `raw` json DEFAULT NULL,
  `guidance_id` bigint unsigned DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_relguid` (`document_id`,`article_id`),
  KEY `idx_relguid_doc` (`document_id`),
  KEY `idx_relguid_target` (`guidance_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ============ related_interpretations ============
CREATE TABLE `related_interpretations` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `document_id` bigint unsigned NOT NULL,
  `title` text COLLATE utf8mb4_unicode_ci,
  `url` varchar(512) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `article_id` varchar(64) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `raw` json DEFAULT NULL,
  `interpretation_id` bigint unsigned DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_relinterp` (`document_id`,`article_id`),
  KEY `idx_relinterp_doc` (`document_id`),
  KEY `idx_relinterp_target` (`interpretation_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ============ related_qa ============
CREATE TABLE `related_qa` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `document_id` bigint unsigned NOT NULL,
  `qa_id` bigint unsigned DEFAULT NULL,
  `question` text COLLATE utf8mb4_unicode_ci,
  `url` varchar(512) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `article_id` varchar(64) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `aging` varchar(32) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `effectlevel` varchar(32) COLLATE utf8mb4_unicode_ci DEFAULT NULL,
  `writtentext` text COLLATE utf8mb4_unicode_ci,
  `raw` json DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_relqa` (`document_id`,`article_id`),
  KEY `idx_relqa_doc` (`document_id`),
  KEY `idx_relqa_qa` (`qa_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
