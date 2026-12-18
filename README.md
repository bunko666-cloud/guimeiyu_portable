# guimeiyu_portable (櫻花鉤吻鮭可攜版)

[![PostgreSQL 14-19 tests](https://github.com/bunko666-cloud/guimeiyu_portable/actions/workflows/test.yml/badge.svg)](https://github.com/bunko666-cloud/guimeiyu_portable/actions/workflows/test.yml)

Pure SQL + PL/pgSQL portable edition of [guimeiyu (櫻花鉤吻鮭)](https://github.com/bunko666-cloud/guimeiyu) v0.1.0 — Unicode/CJK fuzzy string matching (Levenshtein, unrestricted Damerau-Levenshtein, Jaro, Jaro-Winkler, character n-gram Jaccard & Dice), Taiwan company & address normalization, Taiwan Unified Business Number (統一編號) & National/Resident ID (身分證／新式統一證號) validation, and batch best-match / union-find deduplication clustering for PostgreSQL 14–19.

Designed for managed PostgreSQL services (**Amazon RDS**, **Aurora**, **Google Cloud SQL**, **Azure Database for PostgreSQL**, **Supabase**, **Neon**) where native C/Rust `.so` extensions cannot be uploaded. Zero external dependencies: only stock PostgreSQL `LANGUAGE sql` and `LANGUAGE plpgsql`.

![guimeiyu hero](assets/guimeiyu-hero.png)

## What Is Included (100% Public API Parity with guimeiyu 0.1.0)

All **16 public functions** match Rust `guimeiyu` 0.1.0 (`237787d`) in name, parameter names/types, defaults, return type, `IMMUTABLE`, `PARALLEL SAFE`, and `STRICT` (note: `guimeiyu_levenshtein` is non-`STRICT` to support `max_dist DEFAULT NULL` and raises `XX000` if `a` or `b` is `NULL`, matching Rust `guimeiyu` 0.1.0):

| Group | Function | Signature | Description |
|---|---|---|---|
| **Distances & Similarity** | `guimeiyu_levenshtein` | `(a text, b text, max_dist integer DEFAULT NULL) -> integer` | Unicode character-level Levenshtein distance with optional `max_dist` early pruning (`-1` if exceeded) |
| | `guimeiyu_damerau_levenshtein` | `(a text, b text) -> integer` | True unrestricted Damerau-Levenshtein distance (Lowrance-Wagner algorithm) |
| | `guimeiyu_levenshtein_sim` | `(a text, b text) -> double precision` | Normalized Levenshtein similarity in `[0.0, 1.0]` |
| | `guimeiyu_jaro` | `(a text, b text) -> double precision` | Unicode character-level Jaro similarity |
| | `guimeiyu_jaro_winkler` | `(a text, b text, prefix_scale double precision DEFAULT 0.1) -> double precision` | Jaro-Winkler similarity (`prefix_scale` clamped to `[0.0, 0.25]`, max 4-char prefix) |
| | `guimeiyu_ngram_jaccard` | `(a text, b text, n integer DEFAULT 2) -> double precision` | Distinct character n-gram Jaccard similarity (`n` clamped to `>= 1`) |
| | `guimeiyu_ngram_dice` | `(a text, b text, n integer DEFAULT 2) -> double precision` | Distinct character n-gram Sørensen-Dice similarity (`n` clamped to `>= 1`) |
| **CJK & Taiwan Normalization** | `guimeiyu_normalize_cjk` | `(s text) -> text` | Fullwidth ASCII → halfwidth, 13 common TW CJK variants (`臺→台`, `峯→峰`, etc.), lowercase, drop punctuation noise, collapse Unicode whitespace |
| | `guimeiyu_normalize_tw_company` | `(name text) -> text` | Strip parenthetical notes (`()`, `（）`, `[]`, `【】`), normalize CJK, strip legal suffixes (`股份有限公司`, `有限公司`, `企業社`, `coltd`, `inc`, etc.) |
| | `guimeiyu_normalize_tw_address` | `(addr text) -> text` | Normalize CJK, convert Chinese numerals before `段/巷/弄/號/樓/室/鄰/之` to Arabic, `F` after digits → `樓`, `之` between numbers → `-` |
| **Taiwan ID Validation** | `guimeiyu_tw_tax_id_valid` | `(tax_id text) -> boolean` | Official Taiwan 8-digit Unified Business Number (統一編號) validator including 2023 MoF rule (mod 5 & 7th-digit-7 fallback) |
| | `guimeiyu_tw_national_id_valid` | `(id text) -> boolean` | Official Taiwan 10-char National ID (身分證字號) & new-format Resident Certificate (新式統一證號 `8/9`) validator |
| **Batch Match & Dedup** | `guimeiyu_best_match` | `(query text, candidates text[], min_sim double precision DEFAULT 0.0) -> text` | Return best CJK-normalized candidate above `min_sim` using combined Jaro-Winkler + bigram Dice similarity |
| | `guimeiyu_best_match_score` | `(query text, candidates text[]) -> double precision` | Return highest combined similarity score across candidates (`0.0` if empty) |
| | `guimeiyu_fuzzy_match_company` | `(a text, b text) -> double precision` | Combined similarity on `guimeiyu_normalize_tw_company(a)` and `guimeiyu_normalize_tw_company(b)` |
| | `guimeiyu_dedup_clusters` | `(items text[], threshold double precision DEFAULT 0.85) -> integer[]` | Transitive union-find clustering returning 1-based cluster IDs in order of first appearance |

## Installation (3 Ways)

### 1. Plain SQL (any managed PostgreSQL, no superuser needed)

```bash
psql -X -d your_db -f install_plain.sql
```

Installs into schema `guimeiyu_portable`. To remove: `psql -X -d your_db -f uninstall_plain.sql`.

### 2. Filesystem `CREATE EXTENSION` (self-hosted PostgreSQL 14–19)

```bash
EXTDIR=$(pg_config --sharedir)/extension
sudo cp guimeiyu_portable.control guimeiyu_portable--0.1.0.sql "$EXTDIR/"
psql -X -d your_db -c "CREATE SCHEMA guimeiyu_portable; CREATE EXTENSION guimeiyu_portable SCHEMA guimeiyu_portable;"
```

### 3. Trusted Language Extension (`pg_tle`, e.g. Amazon RDS / Aurora)

```bash
psql -X -d your_db -c "CREATE EXTENSION IF NOT EXISTS pg_tle;"
psql -X -d your_db -f pgtle_install_guimeiyu_portable.sql
psql -X -d your_db -c "CREATE SCHEMA guimeiyu_portable; CREATE EXTENSION guimeiyu_portable SCHEMA guimeiyu_portable;"
```

## Quick Example

```sql
SET search_path = guimeiyu_portable, public;

SELECT guimeiyu_normalize_tw_company('臺灣積體電路製造（股）股份有限公司'),
       guimeiyu_fuzzy_match_company('台灣積體電路製造股份有限公司', '臺灣積體電路製造(股)公司');

SELECT guimeiyu_normalize_tw_address('臺北市信義區松仁路二段三十五巷十二弄八號之三 10F');

SELECT guimeiyu_tw_tax_id_valid('22099131') AS tsmc_ok,
       guimeiyu_tw_national_id_valid('A123456789') AS id_ok;

SELECT guimeiyu_dedup_clusters(
    ARRAY['臺北市信義區', '台北市信義區', '高雄市前鎮區', '高雄前鎮區'],
    0.85
);
```

## Verification

- **Catalog parity (PG 19)**: 16/16 public functions match Rust `guimeiyu` 0.1.0 in arguments, return type, volatility (`IMMUTABLE`), `PARALLEL SAFE`, and `STRICT` (see `tests/07_compare_catalog.sql`).
- **3-way differential oracle (PG 19)**: Independent Python reference vs Rust `guimeiyu` 0.1.0 vs `guimeiyu_portable` 0.1.0 — **150/150 PASS**, 0 mismatches, 0 Rust bugs (`results/oracle_pg19_3way_summary.tsv`).
- **PG 14–19 × 3 install modes (18 combinations)**: `plain`, `fs`, and `pg_tle 1.5.3` + clean uninstall verified across PostgreSQL 14, 15, 16, 17, 18, and 19 (`results/local_matrix_pg14_19.tsv` and GitHub Actions CI).

## License & Contributors

Released under the **PostgreSQL License** (see [LICENSE](LICENSE)). See [CONTRIBUTORS.md](CONTRIBUTORS.md) for author credits.
