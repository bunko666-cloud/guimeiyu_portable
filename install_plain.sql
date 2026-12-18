-- guimeiyu_portable 0.1.0 plain psql installer (no extension directory access needed; no superuser needed if you may CREATE in the database)
-- Usage: psql -X -d YOURDB -f install_plain.sql
-- Creates schema "guimeiyu_portable" and creates the functions there directly (not registered as an extension).
-- To use another schema name, replace the identifier guimeiyu_portable below (schema name only) before running.
\set ON_ERROR_STOP on
BEGIN;
CREATE SCHEMA IF NOT EXISTS guimeiyu_portable;
SET LOCAL search_path = guimeiyu_portable, pg_catalog;

-- guimeiyu_portable 0.1.0: pure SQL/PL/pgSQL portable edition of guimeiyu 0.1.0
-- Same function names, signatures, defaults, volatility, strictness, and semantics as the Rust/pgrx guimeiyu extension.
-- Runs on stock PostgreSQL 14-19 (LANGUAGE sql / plpgsql only), installable via install_plain.sql, CREATE EXTENSION, or pg_tle.

-- =========================================================================
-- Public distance & similarity functions
-- =========================================================================

-- 1. guimeiyu_levenshtein(a text, b text, max_dist integer DEFAULT NULL)
-- Note: non-STRICT to match Rust/pgrx signature (max_dist is Option<i32> DEFAULT NULL);
-- raises SQLSTATE XX000 if a or b is NULL, matching Rust guimeiyu 0.1.0.
CREATE FUNCTION guimeiyu_portable.guimeiyu_levenshtein(
    a text,
    b text,
    max_dist integer DEFAULT NULL::integer
)
RETURNS integer
LANGUAGE plpgsql
IMMUTABLE PARALLEL SAFE
AS $f$
DECLARE
    la      integer;
    lb      integer;
    s_str   text;
    t_str   text;
    m       integer;
    n       integer;
    s_arr   text[];
    t_arr   text[];
    prev    integer[];
    curr    integer[];
    tmp     integer[];
    i       integer;
    j       integer;
    tj      text;
    cost    integer;
    v       integer;
    row_min integer;
    ans     integer;
BEGIN
    IF a IS NULL THEN
        RAISE EXCEPTION 'argument 0 must not be null' USING ERRCODE = 'XX000';
    END IF;
    IF b IS NULL THEN
        RAISE EXCEPTION 'argument 1 must not be null' USING ERRCODE = 'XX000';
    END IF;

    la := char_length(a);
    lb := char_length(b);
    IF la <= lb THEN
        s_str := a; t_str := b; m := la; n := lb;
    ELSE
        s_str := b; t_str := a; m := lb; n := la;
    END IF;

    IF max_dist IS NOT NULL THEN
        IF max_dist < 0 OR (n - m) > max_dist THEN
            RETURN -1;
        END IF;
    END IF;

    IF m = 0 THEN
        RETURN n;
    END IF;

    s_arr := string_to_array(s_str, NULL);
    t_arr := string_to_array(t_str, NULL);

    prev := array_fill(0, ARRAY[m + 1]);
    curr := array_fill(0, ARRAY[m + 1]);
    FOR i IN 0..m LOOP
        prev[i + 1] := i;
    END LOOP;

    FOR j IN 1..n LOOP
        curr[1] := j;
        row_min := j;
        tj := t_arr[j];
        FOR i IN 1..m LOOP
            IF s_arr[i] = tj THEN
                cost := 0;
            ELSE
                cost := 1;
            END IF;
            v := LEAST(
                prev[i + 1] + 1,
                curr[i] + 1,
                prev[i] + cost
            );
            curr[i + 1] := v;
            IF v < row_min THEN
                row_min := v;
            END IF;
        END LOOP;
        IF max_dist IS NOT NULL AND row_min > max_dist THEN
            RETURN -1;
        END IF;
        tmp := prev;
        prev := curr;
        curr := tmp;
    END LOOP;

    ans := prev[m + 1];
    IF max_dist IS NOT NULL AND ans > max_dist THEN
        RETURN -1;
    END IF;
    RETURN ans;
END;
$f$;

-- 2. guimeiyu_damerau_levenshtein(a text, b text)
-- True unrestricted Damerau-Levenshtein (Lowrance-Wagner algorithm).
CREATE FUNCTION guimeiyu_portable.guimeiyu_damerau_levenshtein(
    a text,
    b text
)
RETURNS integer
LANGUAGE plpgsql
IMMUTABLE STRICT PARALLEL SAFE
AS $f$
DECLARE
    m     integer := char_length(a);
    n     integer := char_length(b);
    s_arr text[];
    t_arr text[];
    max_d integer;
    width integer;
    d     integer[];
    da    jsonb := '{}'::jsonb;
    i     integer;
    j     integer;
    db    integer;
    i1    integer;
    j1    integer;
    cost  integer;
    sub_v integer;
    ins_v integer;
    del_v integer;
    trn_v integer;
BEGIN
    IF m = 0 THEN RETURN n; END IF;
    IF n = 0 THEN RETURN m; END IF;

    s_arr := string_to_array(a, NULL);
    t_arr := string_to_array(b, NULL);
    max_d := m + n;
    width := n + 2;
    d := array_fill(0, ARRAY[(m + 2) * width]);

    -- 0-based (r, c) maps to 1-based r * width + c + 1
    d[1] := max_d;
    FOR i IN 0..m LOOP
        d[(i + 1) * width + 1] := max_d;
        d[(i + 1) * width + 2] := i;
    END LOOP;
    FOR j IN 0..n LOOP
        d[j + 2] := max_d;
        d[width + j + 2] := j;
    END LOOP;

    FOR i IN 1..m LOOP
        db := 0;
        FOR j IN 1..n LOOP
            i1 := COALESCE((da ->> t_arr[j])::integer, 0);
            j1 := db;
            IF s_arr[i] = t_arr[j] THEN
                db := j;
                cost := 0;
            ELSE
                cost := 1;
            END IF;
            sub_v := d[i * width + j + 1] + cost;
            ins_v := d[(i + 1) * width + j + 1] + 1;
            del_v := d[i * width + j + 2] + 1;
            trn_v := d[i1 * width + j1 + 1] + (i - i1 - 1) + 1 + (j - j1 - 1);
            d[(i + 1) * width + j + 2] := LEAST(sub_v, ins_v, del_v, trn_v);
        END LOOP;
        da := da || jsonb_build_object(s_arr[i], i);
    END LOOP;

    RETURN d[(m + 1) * width + n + 2];
END;
$f$;

-- 3. guimeiyu_levenshtein_sim(a text, b text)
CREATE FUNCTION guimeiyu_portable.guimeiyu_levenshtein_sim(
    a text,
    b text
)
RETURNS double precision
LANGUAGE plpgsql
IMMUTABLE STRICT PARALLEL SAFE
AS $f$
DECLARE
    max_len integer := GREATEST(char_length(a), char_length(b));
    dist    integer;
BEGIN
    IF max_len = 0 THEN
        RETURN 1.0::double precision;
    END IF;
    dist := guimeiyu_portable.guimeiyu_levenshtein(a, b, NULL);
    RETURN LEAST(GREATEST(1.0 - (dist::double precision / max_len::double precision), 0.0), 1.0);
END;
$f$;

-- 4. guimeiyu_jaro(a text, b text)
CREATE FUNCTION guimeiyu_portable.guimeiyu_jaro(
    a text,
    b text
)
RETURNS double precision
LANGUAGE plpgsql
IMMUTABLE STRICT PARALLEL SAFE
AS $f$
DECLARE
    m              integer := char_length(a);
    n              integer := char_length(b);
    s_arr          text[];
    t_arr          text[];
    match_dist     integer;
    s_matches      boolean[];
    t_matches      boolean[];
    matches        integer := 0;
    transpositions integer := 0;
    i              integer;
    j              integer;
    k              integer;
    j_start        integer;
    j_end          integer;
    mf             double precision;
BEGIN
    IF m = 0 AND n = 0 THEN RETURN 1.0::double precision; END IF;
    IF m = 0 OR n = 0 THEN RETURN 0.0::double precision; END IF;

    s_arr := string_to_array(a, NULL);
    t_arr := string_to_array(b, NULL);
    match_dist := GREATEST(0, (GREATEST(m, n) / 2) - 1);
    s_matches := array_fill(false, ARRAY[m]);
    t_matches := array_fill(false, ARRAY[n]);

    FOR i IN 1..m LOOP
        j_start := GREATEST(1, i - match_dist);
        j_end   := LEAST(n, i + match_dist);
        FOR j IN j_start..j_end LOOP
            IF NOT t_matches[j] AND s_arr[i] = t_arr[j] THEN
                s_matches[i] := true;
                t_matches[j] := true;
                matches := matches + 1;
                EXIT;
            END IF;
        END LOOP;
    END LOOP;

    IF matches = 0 THEN
        RETURN 0.0::double precision;
    END IF;

    k := 1;
    FOR i IN 1..m LOOP
        IF NOT s_matches[i] THEN
            CONTINUE;
        END IF;
        WHILE NOT t_matches[k] LOOP
            k := k + 1;
        END LOOP;
        IF s_arr[i] <> t_arr[k] THEN
            transpositions := transpositions + 1;
        END IF;
        k := k + 1;
    END LOOP;

    mf := matches::double precision;
    RETURN ((mf / m::double precision) + (mf / n::double precision) + ((mf - transpositions::double precision / 2.0) / mf)) / 3.0;
END;
$f$;

-- 5. guimeiyu_jaro_winkler(a text, b text, prefix_scale double precision DEFAULT 0.1)
CREATE FUNCTION guimeiyu_portable.guimeiyu_jaro_winkler(
    a text,
    b text,
    prefix_scale double precision DEFAULT 0.1
)
RETURNS double precision
LANGUAGE plpgsql
IMMUTABLE STRICT PARALLEL SAFE
AS $f$
DECLARE
    j          double precision;
    p          double precision;
    prefix_len integer := 0;
    lim        integer := LEAST(4, char_length(a), char_length(b));
    i          integer;
BEGIN
    IF prefix_scale = 'NaN'::double precision THEN
        RETURN 'NaN'::double precision;
    END IF;
    j := guimeiyu_portable.guimeiyu_jaro(a, b);
    p := LEAST(GREATEST(prefix_scale, 0.0), 0.25);
    FOR i IN 1..lim LOOP
        IF substr(a, i, 1) = substr(b, i, 1) THEN
            prefix_len := prefix_len + 1;
        ELSE
            EXIT;
        END IF;
    END LOOP;
    RETURN LEAST(GREATEST(j + (prefix_len::double precision) * p * (1.0 - j), 0.0), 1.0);
END;
$f$;

-- 6. guimeiyu_ngram_jaccard(a text, b text, n integer DEFAULT 2)
CREATE FUNCTION guimeiyu_portable.guimeiyu_ngram_jaccard(
    a text,
    b text,
    n integer DEFAULT 2
)
RETURNS double precision
LANGUAGE sql
IMMUTABLE STRICT PARALLEL SAFE
AS $f$
WITH params AS (
    SELECT GREATEST(n, 1) AS k, char_length(a) AS la, char_length(b) AS lb
),
sa AS (
    SELECT DISTINCT CASE WHEN p.la < p.k THEN a ELSE substr(a, gs, p.k) END AS g
    FROM params p,
         generate_series(1, CASE WHEN p.la = 0 THEN 0 WHEN p.la < p.k THEN 1 ELSE p.la - p.k + 1 END) AS gs
),
sb AS (
    SELECT DISTINCT CASE WHEN p.lb < p.k THEN b ELSE substr(b, gs, p.k) END AS g
    FROM params p,
         generate_series(1, CASE WHEN p.lb = 0 THEN 0 WHEN p.lb < p.k THEN 1 ELSE p.lb - p.k + 1 END) AS gs
),
counts AS (
    SELECT
        (SELECT count(*) FROM sa) AS ca,
        (SELECT count(*) FROM sb) AS cb,
        (SELECT count(*) FROM sa INNER JOIN sb ON sa.g = sb.g) AS inter
)
SELECT CASE
    WHEN ca = 0 AND cb = 0 THEN 1.0::double precision
    WHEN (ca + cb - inter) = 0 THEN 0.0::double precision
    ELSE inter::double precision / (ca + cb - inter)::double precision
END
FROM counts;
$f$;

-- 7. guimeiyu_ngram_dice(a text, b text, n integer DEFAULT 2)
CREATE FUNCTION guimeiyu_portable.guimeiyu_ngram_dice(
    a text,
    b text,
    n integer DEFAULT 2
)
RETURNS double precision
LANGUAGE sql
IMMUTABLE STRICT PARALLEL SAFE
AS $f$
WITH params AS (
    SELECT GREATEST(n, 1) AS k, char_length(a) AS la, char_length(b) AS lb
),
sa AS (
    SELECT DISTINCT CASE WHEN p.la < p.k THEN a ELSE substr(a, gs, p.k) END AS g
    FROM params p,
         generate_series(1, CASE WHEN p.la = 0 THEN 0 WHEN p.la < p.k THEN 1 ELSE p.la - p.k + 1 END) AS gs
),
sb AS (
    SELECT DISTINCT CASE WHEN p.lb < p.k THEN b ELSE substr(b, gs, p.k) END AS g
    FROM params p,
         generate_series(1, CASE WHEN p.lb = 0 THEN 0 WHEN p.lb < p.k THEN 1 ELSE p.lb - p.k + 1 END) AS gs
),
counts AS (
    SELECT
        (SELECT count(*) FROM sa) AS ca,
        (SELECT count(*) FROM sb) AS cb,
        (SELECT count(*) FROM sa INNER JOIN sb ON sa.g = sb.g) AS inter
)
SELECT CASE
    WHEN ca = 0 AND cb = 0 THEN 1.0::double precision
    WHEN (ca + cb) = 0 THEN 0.0::double precision
    ELSE (2.0 * inter::double precision) / (ca + cb)::double precision
END
FROM counts;
$f$;

-- =========================================================================
-- Internal helpers (prefix guimeiyu_portable_)
-- =========================================================================

-- Combined similarity helper: 0.5 * jaro_winkler(a, b, 0.1) + 0.5 * ngram_dice(a, b, 2)
CREATE FUNCTION guimeiyu_portable.guimeiyu_portable_combined_similarity(
    a text,
    b text
)
RETURNS double precision
LANGUAGE sql
IMMUTABLE STRICT PARALLEL SAFE
AS $f$
SELECT CASE
    WHEN a = b THEN 1.0::double precision
    WHEN a = '' OR b = '' THEN 0.0::double precision
    ELSE 0.5 * guimeiyu_portable.guimeiyu_jaro_winkler(a, b, 0.1)
       + 0.5 * guimeiyu_portable.guimeiyu_ngram_dice(a, b, 2)
END;
$f$;

-- Chinese numeral segment to integer helper (matching Rust zh_num_to_u32)
CREATE FUNCTION guimeiyu_portable.guimeiyu_portable_zh_num_to_int(
    s text
)
RETURNS bigint
LANGUAGE plpgsql
IMMUTABLE STRICT PARALLEL SAFE
AS $f$
DECLARE
    len      integer := char_length(s);
    chars    text[];
    i        integer;
    ch       text;
    d        integer;
    mult     bigint;
    total    bigint := 0;
    cur      bigint := 0;
    saw_unit boolean := false;
    val      bigint := 0;
BEGIN
    IF len = 0 THEN
        RETURN NULL;
    END IF;
    chars := string_to_array(s, NULL);
    FOR i IN 1..len LOOP
        ch := chars[i];
        d := CASE ch
            WHEN '〇' THEN 0 WHEN '零' THEN 0
            WHEN '一' THEN 1 WHEN '壹' THEN 1
            WHEN '二' THEN 2 WHEN '貳' THEN 2 WHEN '兩' THEN 2
            WHEN '三' THEN 3 WHEN '參' THEN 3
            WHEN '四' THEN 4 WHEN '肆' THEN 4
            WHEN '五' THEN 5 WHEN '伍' THEN 5
            WHEN '六' THEN 6 WHEN '陸' THEN 6
            WHEN '七' THEN 7 WHEN '柒' THEN 7
            WHEN '八' THEN 8 WHEN '捌' THEN 8
            WHEN '九' THEN 9 WHEN '玖' THEN 9
            ELSE NULL
        END;
        IF d IS NOT NULL THEN
            cur := d;
        ELSE
            mult := CASE ch
                WHEN '十' THEN 10 WHEN '拾' THEN 10
                WHEN '百' THEN 100 WHEN '佰' THEN 100
                WHEN '千' THEN 1000 WHEN '仟' THEN 1000
                ELSE NULL
            END;
            IF mult IS NULL THEN
                RETURN NULL;
            END IF;
            saw_unit := true;
            IF cur = 0 THEN
                cur := 1;
            END IF;
            total := total + cur * mult;
            cur := 0;
        END IF;
    END LOOP;

    IF saw_unit THEN
        RETURN total + cur;
    END IF;

    -- Pure positional Chinese digits like 二五 -> 25
    FOR i IN 1..len LOOP
        ch := chars[i];
        d := CASE ch
            WHEN '〇' THEN 0 WHEN '零' THEN 0
            WHEN '一' THEN 1 WHEN '壹' THEN 1
            WHEN '二' THEN 2 WHEN '貳' THEN 2 WHEN '兩' THEN 2
            WHEN '三' THEN 3 WHEN '參' THEN 3
            WHEN '四' THEN 4 WHEN '肆' THEN 4
            WHEN '五' THEN 5 WHEN '伍' THEN 5
            WHEN '六' THEN 6 WHEN '陸' THEN 6
            WHEN '七' THEN 7 WHEN '柒' THEN 7
            WHEN '八' THEN 8 WHEN '捌' THEN 8
            WHEN '九' THEN 9 WHEN '玖' THEN 9
            ELSE NULL
        END;
        IF d IS NULL THEN
            RETURN NULL;
        END IF;
        val := val * 10 + d;
    END LOOP;
    RETURN val;
END;
$f$;

-- =========================================================================
-- Public CJK / Taiwan master-data normalization & validation functions
-- =========================================================================

-- 8. guimeiyu_normalize_cjk(s text)
CREATE FUNCTION guimeiyu_portable.guimeiyu_normalize_cjk(
    s text
)
RETURNS text
LANGUAGE sql
IMMUTABLE STRICT PARALLEL SAFE
AS $f$
SELECT lower(
    btrim(
        regexp_replace(
            regexp_replace(
                translate(
                    translate(s, '　！＂＃＄％＆＇（）＊＋，－．／０１２３４５６７８９：；＜＝＞？＠ＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱＲＳＴＵＶＷＸＹＺ［＼］＾＿｀ａｂｃｄｅｆｇｈｉｊｋｌｍｎｏｐｑｒｓｔｕｖｗｘｙｚ｛｜｝～臺啓峯滙舘羣裏衞衆牀敎綫麪', ' !"#$%&''()*+,-./0123456789:;<=>?@ABCDEFGHIJKLMNOPQRSTUVWXYZ[\]^_`abcdefghijklmnopqrstuvwxyz{|}~台啟峰匯館群裡衛眾床教線麵'),
                    U&'\0009\000A\000B\000C\000D\0085\00A0\1680\2000\2001\2002\2003\2004\2005\2006\2007\2008\2009\200A\2028\2029\202F\205F\3000',
                    '                        '
                ),
                '[^[:alnum:] -]+',
                '',
                'g'
            ),
            ' +',
            ' ',
            'g'
        ),
        ' '
    )
);
$f$;

-- 9. guimeiyu_normalize_tw_company(name text)
CREATE FUNCTION guimeiyu_portable.guimeiyu_normalize_tw_company(
    name text
)
RETURNS text
LANGUAGE plpgsql
IMMUTABLE STRICT PARALLEL SAFE
AS $f$
DECLARE
    len      integer := char_length(name);
    chars    text[];
    stripped text := '';
    depth    integer := 0;
    i        integer;
    ch       text;
    s        text;
    suffixes text[] := ARRAY[
        '股份有限公司',
        '無限公司',
        '兩合公司',
        '有限公司',
        '企業有限公司',
        '科技有限公司',
        '實業有限公司',
        '企業社',
        '工作室',
        '商行',
        '公司',
        'co.,ltd.',
        'coltd',
        'inc',
        'corp',
        'ltd'
    ];
    suf      text;
    suf_len  integer;
    changed  boolean := true;
BEGIN
    IF len > 0 THEN
        chars := string_to_array(name, NULL);
        FOR i IN 1..len LOOP
            ch := chars[i];
            IF ch IN ('(', '（', '[', '【') THEN
                depth := depth + 1;
            ELSIF ch IN (')', '）', ']', '】') THEN
                depth := GREATEST(depth - 1, 0);
            ELSIF depth = 0 THEN
                stripped := stripped || ch;
            END IF;
        END LOOP;
    END IF;

    s := replace(guimeiyu_portable.guimeiyu_normalize_cjk(stripped), ' ', '');

    WHILE changed LOOP
        changed := false;
        FOREACH suf IN ARRAY suffixes LOOP
            suf_len := char_length(suf);
            IF char_length(s) > suf_len AND right(s, suf_len) = suf THEN
                s := left(s, char_length(s) - suf_len);
                changed := true;
                EXIT;
            END IF;
        END LOOP;
    END LOOP;

    RETURN s;
END;
$f$;

-- 10. guimeiyu_normalize_tw_address(addr text)
CREATE FUNCTION guimeiyu_portable.guimeiyu_normalize_tw_address(
    addr text
)
RETURNS text
LANGUAGE plpgsql
IMMUTABLE STRICT PARALLEL SAFE
AS $f$
DECLARE
    base         text := replace(guimeiyu_portable.guimeiyu_normalize_cjk(addr), ' ', '');
    len          integer := char_length(base);
    chars        text[];
    out_str      text := '';
    i            integer := 1;
    seg          text;
    unit_follows boolean;
    num_val      bigint;
    zh_chars     constant text := '〇零一壹二貳兩三參四肆五伍六陸七柒八捌九玖十拾百佰千仟';
    unit_chars   constant text := '段巷弄號樓室鄰之';
    last_ch      text;
BEGIN
    IF len = 0 THEN
        RETURN '';
    END IF;
    chars := string_to_array(base, NULL);

    WHILE i <= len LOOP
        IF position(chars[i] IN zh_chars) > 0 THEN
            seg := '';
            WHILE i <= len AND position(chars[i] IN zh_chars) > 0 LOOP
                seg := seg || chars[i];
                i := i + 1;
            END LOOP;
            unit_follows := (i <= len AND position(chars[i] IN unit_chars) > 0);
            IF unit_follows OR right(out_str, 1) = '-' THEN
                num_val := guimeiyu_portable.guimeiyu_portable_zh_num_to_int(seg);
                IF num_val IS NOT NULL THEN
                    out_str := out_str || num_val::text;
                    CONTINUE;
                END IF;
            END IF;
            out_str := out_str || seg;
            CONTINUE;
        END IF;

        last_ch := right(out_str, 1);

        IF chars[i] = '之'
           AND (last_ch ~ '^[0-9]$' OR last_ch = '樓')
           AND i < len
           AND (chars[i + 1] ~ '^[0-9]$' OR position(chars[i + 1] IN zh_chars) > 0)
        THEN
            out_str := out_str || '-';
            i := i + 1;
            CONTINUE;
        END IF;

        IF chars[i] = 'f' AND last_ch ~ '^[0-9]$' THEN
            out_str := out_str || '樓';
            i := i + 1;
            CONTINUE;
        END IF;

        out_str := out_str || chars[i];
        i := i + 1;
    END LOOP;

    RETURN out_str;
END;
$f$;

-- 11. guimeiyu_tw_tax_id_valid(tax_id text)
-- Official Taiwan 8-digit Unified Business Number (統一編號) validator (including 2023 MoF rule).
CREATE FUNCTION guimeiyu_portable.guimeiyu_tw_tax_id_valid(
    tax_id text
)
RETURNS boolean
LANGUAGE plpgsql
IMMUTABLE STRICT PARALLEL SAFE
AS $f$
DECLARE
    s       text := btrim(tax_id, U&' \0009\000A\000B\000C\000D\0085\00A0\1680\2000\2001\2002\2003\2004\2005\2006\2007\2008\2009\200A\2028\2029\202F\205F\3000');
    weights integer[] := ARRAY[1, 2, 1, 2, 1, 2, 4, 1];
    total   integer := 0;
    d       integer;
    d7      integer := 0;
    prod    integer;
    i       integer;
BEGIN
    IF s !~ '^[0-9]{8}$' THEN
        RETURN false;
    END IF;
    FOR i IN 1..8 LOOP
        d := ascii(substr(s, i, 1)) - 48;
        IF i = 7 THEN
            d7 := d;
        END IF;
        prod := d * weights[i];
        total := total + (prod / 10) + (prod % 10);
    END LOOP;
    IF total % 5 = 0 THEN
        RETURN true;
    END IF;
    RETURN (d7 = 7 AND (total + 1) % 5 = 0);
END;
$f$;

-- 12. guimeiyu_tw_national_id_valid(id text)
-- Official Taiwan 10-char National ID (身分證字號) & new-format Resident Certificate (新式統一證號).
CREATE FUNCTION guimeiyu_portable.guimeiyu_tw_national_id_valid(
    id text
)
RETURNS boolean
LANGUAGE plpgsql
IMMUTABLE STRICT PARALLEL SAFE
AS $f$
DECLARE
    s       text := upper(btrim(id, U&' \0009\000A\000B\000C\000D\0085\00A0\1680\2000\2001\2002\2003\2004\2005\2006\2007\2008\2009\200A\2028\2029\202F\205F\3000'));
    area    integer;
    weights integer[] := ARRAY[8, 7, 6, 5, 4, 3, 2, 1, 1];
    total   integer;
    i       integer;
BEGIN
    IF s !~ '^[A-Z][1289][0-9]{8}$' THEN
        RETURN false;
    END IF;
    area := CASE substr(s, 1, 1)
        WHEN 'A' THEN 10 WHEN 'B' THEN 11 WHEN 'C' THEN 12 WHEN 'D' THEN 13
        WHEN 'E' THEN 14 WHEN 'F' THEN 15 WHEN 'G' THEN 16 WHEN 'H' THEN 17
        WHEN 'I' THEN 34 WHEN 'J' THEN 18 WHEN 'K' THEN 19 WHEN 'L' THEN 20
        WHEN 'M' THEN 21 WHEN 'N' THEN 22 WHEN 'O' THEN 35 WHEN 'P' THEN 23
        WHEN 'Q' THEN 24 WHEN 'R' THEN 25 WHEN 'S' THEN 26 WHEN 'T' THEN 27
        WHEN 'U' THEN 28 WHEN 'V' THEN 29 WHEN 'W' THEN 32 WHEN 'X' THEN 30
        WHEN 'Y' THEN 31 WHEN 'Z' THEN 33
        ELSE NULL
    END;
    IF area IS NULL THEN
        RETURN false;
    END IF;
    total := (area / 10) + (area % 10) * 9;
    FOR i IN 1..9 LOOP
        total := total + (ascii(substr(s, i + 1, 1)) - 48) * weights[i];
    END LOOP;
    RETURN (total % 10 = 0);
END;
$f$;

-- =========================================================================
-- Public batch matching & deduplication functions
-- =========================================================================

-- 13. guimeiyu_best_match(query text, candidates text[], min_sim double precision DEFAULT 0.0)
CREATE FUNCTION guimeiyu_portable.guimeiyu_best_match(
    query text,
    candidates text[],
    min_sim double precision DEFAULT 0.0
)
RETURNS text
LANGUAGE plpgsql
IMMUTABLE STRICT PARALLEL SAFE
AS $f$
DECLARE
    q          text := guimeiyu_portable.guimeiyu_normalize_cjk(query);
    best_score double precision := min_sim;
    best_cand  text := NULL;
    cand       text;
    nc         text;
    sc         double precision;
BEGIN
    IF array_length(candidates, 1) IS NULL THEN
        RETURN NULL;
    END IF;
    FOREACH cand IN ARRAY candidates LOOP
        IF cand IS NULL THEN
            CONTINUE;
        END IF;
        nc := guimeiyu_portable.guimeiyu_normalize_cjk(cand);
        sc := guimeiyu_portable.guimeiyu_portable_combined_similarity(q, nc);
        IF sc >= best_score THEN
            best_score := sc;
            best_cand := cand;
        END IF;
    END LOOP;
    RETURN best_cand;
END;
$f$;

-- 14. guimeiyu_best_match_score(query text, candidates text[])
CREATE FUNCTION guimeiyu_portable.guimeiyu_best_match_score(
    query text,
    candidates text[]
)
RETURNS double precision
LANGUAGE plpgsql
IMMUTABLE STRICT PARALLEL SAFE
AS $f$
DECLARE
    q          text := guimeiyu_portable.guimeiyu_normalize_cjk(query);
    best_score double precision := 0.0;
    cand       text;
    nc         text;
    sc         double precision;
BEGIN
    IF array_length(candidates, 1) IS NULL THEN
        RETURN 0.0::double precision;
    END IF;
    FOREACH cand IN ARRAY candidates LOOP
        IF cand IS NULL THEN
            CONTINUE;
        END IF;
        nc := guimeiyu_portable.guimeiyu_normalize_cjk(cand);
        sc := guimeiyu_portable.guimeiyu_portable_combined_similarity(q, nc);
        IF sc > best_score THEN
            best_score := sc;
        END IF;
    END LOOP;
    RETURN best_score;
END;
$f$;

-- 15. guimeiyu_fuzzy_match_company(a text, b text)
CREATE FUNCTION guimeiyu_portable.guimeiyu_fuzzy_match_company(
    a text,
    b text
)
RETURNS double precision
LANGUAGE sql
IMMUTABLE STRICT PARALLEL SAFE
AS $f$
SELECT guimeiyu_portable.guimeiyu_portable_combined_similarity(
    guimeiyu_portable.guimeiyu_normalize_tw_company(a),
    guimeiyu_portable.guimeiyu_normalize_tw_company(b)
);
$f$;

-- 16. guimeiyu_dedup_clusters(items text[], threshold double precision DEFAULT 0.85)
CREATE FUNCTION guimeiyu_portable.guimeiyu_dedup_clusters(
    items text[],
    threshold double precision DEFAULT 0.85
)
RETURNS integer[]
LANGUAGE plpgsql
IMMUTABLE STRICT PARALLEL SAFE
AS $f$
DECLARE
    n        integer := COALESCE(array_length(items, 1), 0);
    norm     text[];
    parent   integer[];
    root_map integer[];
    out_arr  integer[];
    i        integer;
    j        integer;
    ri       integer;
    rj       integer;
    x        integer;
    next_id  integer := 1;
BEGIN
    IF n = 0 THEN
        RETURN '{}'::integer[];
    END IF;

    SELECT array_agg(
        CASE WHEN e IS NULL THEN '' ELSE guimeiyu_portable.guimeiyu_normalize_cjk(e) END
        ORDER BY ord
    )
    INTO norm
    FROM unnest(items) WITH ORDINALITY AS u(e, ord);

    SELECT array_agg(g ORDER BY g) INTO parent FROM generate_series(1, n) AS g;

    FOR i IN 1..n LOOP
        FOR j IN (i + 1)..n LOOP
            IF guimeiyu_portable.guimeiyu_portable_combined_similarity(norm[i], norm[j]) >= threshold THEN
                -- find(i) with path halving
                x := i;
                WHILE parent[x] <> x LOOP
                    parent[x] := parent[parent[x]];
                    x := parent[x];
                END LOOP;
                ri := x;

                -- find(j) with path halving
                x := j;
                WHILE parent[x] <> x LOOP
                    parent[x] := parent[parent[x]];
                    x := parent[x];
                END LOOP;
                rj := x;

                IF ri <> rj THEN
                    IF ri < rj THEN
                        parent[rj] := ri;
                    ELSE
                        parent[ri] := rj;
                    END IF;
                END IF;
            END IF;
        END LOOP;
    END LOOP;

    root_map := array_fill(0, ARRAY[n]);
    out_arr := array_fill(0, ARRAY[n]);

    FOR i IN 1..n LOOP
        x := i;
        WHILE parent[x] <> x LOOP
            parent[x] := parent[parent[x]];
            x := parent[x];
        END LOOP;
        IF root_map[x] = 0 THEN
            root_map[x] := next_id;
            next_id := next_id + 1;
        END IF;
        out_arr[i] := root_map[x];
    END LOOP;

    RETURN out_arr;
END;
$f$;

COMMIT;
