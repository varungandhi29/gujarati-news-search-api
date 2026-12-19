-- Migration 001: Core tables for Samachar Gujarat news portal

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('reader', 'editor', 'admin')),
    password_hash TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS articles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    headline_gu TEXT NOT NULL,
    headline_en TEXT NOT NULL,
    summary_gu TEXT NOT NULL,
    body_gu TEXT NOT NULL,
    category TEXT NOT NULL CHECK (
        category IN (
            'politics', 'business', 'sports', 'culture',
            'technology', 'education', 'health', 'weather'
        )
    ),
    district TEXT NOT NULL CHECK (
        district IN (
            'ahmedabad', 'surat', 'vadodara', 'rajkot', 'gandhinagar',
            'bhavnagar', 'jamnagar', 'junagadh', 'kutch', 'anand'
        )
    ),
    author TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'published', 'archived')),
    views_count INTEGER NOT NULL DEFAULT 0 CHECK (views_count >= 0),
    is_breaking INTEGER NOT NULL DEFAULT 0 CHECK (is_breaking IN (0, 1)),
    published_at TEXT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 0 CHECK (version >= 0)
);

CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    label_gu TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS article_tags (
    article_id INTEGER NOT NULL,
    tag_id INTEGER NOT NULL,
    PRIMARY KEY (article_id, tag_id),
    FOREIGN KEY (article_id) REFERENCES articles (id) ON DELETE CASCADE,
    FOREIGN KEY (tag_id) REFERENCES tags (id) ON DELETE CASCADE
);
