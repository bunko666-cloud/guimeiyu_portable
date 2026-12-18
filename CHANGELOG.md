# Changelog

## 0.1.0 — 2026-12-18

- 首次發布：`guimeiyu` 0.1.0（commit `237787d`）的純 SQL / PL/pgSQL 可攜版，16 個公開函式同名、同簽章、同預設值、同屬性（`IMMUTABLE PARALLEL SAFE`；除 `guimeiyu_levenshtein` 依 Rust 版採非 `STRICT` 外，其餘 15 個皆為 `STRICT`）。
- 三種安裝方式：`install_plain.sql`、檔案系統 `CREATE EXTENSION`、`pg_tle`。
- 3-way 獨立 Python 參考實作 vs Rust `guimeiyu` 0.1.0 vs `guimeiyu_portable` 0.1.0 對照驗證 150/150 全數通過（0 Rust bugs）。
- PostgreSQL 14–19 × 三種安裝方式（18 組合）本機與 GitHub Actions CI 全數通過。
