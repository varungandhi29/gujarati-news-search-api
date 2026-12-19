-- Migration 002: FTS5 full-text search index, sync triggers, and composite B-tree indexes

CREATE VIRTUAL TABLE IF NOT EXISTS articles_fts USING fts5(
    headline_gu,
    headline_en,
    summary_gu,
    body_gu,
    content='articles',
    content_rowid='id',
    tokenize='unicode61 remove_diacritics 0'
);

CREATE TRIGGER IF NOT EXISTS trg_articles_ai AFTER INSERT ON articles BEGIN
    INSERT INTO articles_fts (rowid, headline_gu, headline_en, summary_gu, body_gu)
    VALUES (new.id, new.headline_gu, new.headline_en, new.summary_gu, new.body_gu);
END;

CREATE TRIGGER IF NOT EXISTS trg_articles_ad AFTER DELETE ON articles BEGIN
    INSERT INTO articles_fts (articles_fts, rowid, headline_gu, headline_en, summary_gu, body_gu)
    VALUES ('delete', old.id, old.headline_gu, old.headline_en, old.summary_gu, old.body_gu);
END;

CREATE TRIGGER IF NOT EXISTS trg_articles_au AFTER UPDATE OF headline_gu, headline_en, summary_gu, body_gu ON articles BEGIN
    INSERT INTO articles_fts (articles_fts, rowid, headline_gu, headline_en, summary_gu, body_gu)
    VALUES ('delete', old.id, old.headline_gu, old.headline_en, old.summary_gu, old.body_gu);
    INSERT INTO articles_fts (rowid, headline_gu, headline_en, summary_gu, body_gu)
    VALUES (new.id, new.headline_gu, new.headline_en, new.summary_gu, new.body_gu);
END;

-- Primary covering & composite indexes supporting sub-100ms filtered sorts and cursor pagination
CREATE INDEX IF NOT EXISTS idx_articles_status_pub_id
    ON articles (status, published_at DESC, id DESC);

CREATE INDEX IF NOT EXISTS idx_articles_category_status_pub_id
    ON articles (category, status, published_at DESC, id DESC);

CREATE INDEX IF NOT EXISTS idx_articles_district_status_pub_id
    ON articles (district, status, published_at DESC, id DESC);

CREATE INDEX IF NOT EXISTS idx_articles_cat_dist_status_pub_id
    ON articles (category, district, status, published_at DESC, id DESC);

CREATE INDEX IF NOT EXISTS idx_articles_status_views_id
    ON articles (status, views_count DESC, id DESC);

CREATE INDEX IF NOT EXISTS idx_articles_breaking_status_pub_id
    ON articles (is_breaking, status, published_at DESC, id DESC);

CREATE INDEX IF NOT EXISTS idx_articles_author_pub_id
    ON articles (author, published_at DESC, id DESC);

CREATE INDEX IF NOT EXISTS idx_article_tags_tag_article
    ON article_tags (tag_id, article_id);
