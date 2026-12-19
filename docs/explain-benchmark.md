# EXPLAIN QUERY PLAN & Latency Benchmark

- **Total Records:** `105,000` articles (`94,651` published)
- **Database Size:** `235.59 MB` (SQLite WAL + FTS5 + composite B-tree indexes)
- **Target SLA:** `< 100 ms` (p95 over 15 runs after 1 warmup)

| Query Scenario | Avg (ms) | p95 (ms) | Max (ms) | SLA |
| :--- | ---: | ---: | ---: | :--- |
| Latest published feed (page 1, 20 rows) | 0.099 | 0.112 | 0.121 | PASS |
| Category + district filter (business + surat) | 0.136 | 0.232 | 0.262 | PASS |
| Cursor page 2 (business + surat keyset seek) | 0.214 | 0.237 | 0.243 | PASS |
| Most-viewed articles (views_count DESC) | 0.215 | 0.255 | 0.484 | PASS |
| Breaking news feed | 0.136 | 0.171 | 0.303 | PASS |
| FTS5 Gujarati full-text search ('અમદાવાદ ક્રિકેટ') | 14.018 | 17.827 | 19.073 | PASS |
| FTS5 Gujarati + relevance BM25 ('સુરત હીરા') | 19.133 | 21.456 | 25.566 | PASS |
| Tag filter ('monsoon') | 10.136 | 13.673 | 14.101 | PASS |

## Raw `EXPLAIN QUERY PLAN` Output

### Latest published feed (page 1, 20 rows)
```text
SEARCH a USING INDEX idx_articles_status_pub_id (status=? AND published_at>?)
```

### Category + district filter (business + surat)
```text
SEARCH a USING INDEX idx_articles_cat_dist_status_pub_id (category=? AND district=? AND status=? AND published_at>?)
```

### Cursor page 2 (business + surat keyset seek)
```text
SEARCH a USING INDEX idx_articles_cat_dist_status_pub_id (category=? AND district=? AND status=? AND published_at>? AND published_at<?)
```

### Most-viewed articles (views_count DESC)
```text
SEARCH a USING INDEX idx_articles_status_views_id (status=?)
```

### Breaking news feed
```text
SEARCH a USING INDEX idx_articles_breaking_status_pub_id (is_breaking=? AND status=? AND published_at>?)
```

### FTS5 Gujarati full-text search ('અમદાવાદ ક્રિકેટ')
```text
SCAN articles_fts VIRTUAL TABLE INDEX 0:M4
SEARCH a USING INTEGER PRIMARY KEY (rowid=?)
USE TEMP B-TREE FOR ORDER BY
```

### FTS5 Gujarati + relevance BM25 ('સુરત હીરા')
```text
SCAN articles_fts VIRTUAL TABLE INDEX 0:M4
SEARCH a USING INTEGER PRIMARY KEY (rowid=?)
USE TEMP B-TREE FOR ORDER BY
```

### Tag filter ('monsoon')
```text
SEARCH t_filter USING COVERING INDEX sqlite_autoindex_tags_1 (slug=?)
SEARCH at_filter USING COVERING INDEX idx_article_tags_tag_article (tag_id=?)
SEARCH a USING INTEGER PRIMARY KEY (rowid=?)
USE TEMP B-TREE FOR ORDER BY
```
