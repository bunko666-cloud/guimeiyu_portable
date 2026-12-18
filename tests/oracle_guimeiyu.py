#!/usr/bin/env python3
"""
3-way differential oracle for guimeiyu 0.1.0 vs guimeiyu_portable 0.1.0.
Compares:
  1) Independent Python reference implementation
  2) Rust guimeiyu 0.1.0 (when --rust-schema != none)
  3) Pure SQL/PL/pgSQL guimeiyu_portable 0.1.0

Covers all 16 public functions across normal cases, CJK/Taiwan master-data,
Unicode/supplementary planes, NULLs, boundary thresholds, and error handling.
"""
import argparse
import math
import os
import subprocess
import sys
from collections import defaultdict


# =========================================================================
# Independent Python reference implementation of guimeiyu 0.1.0
# =========================================================================

TW_VARIANTS = {
    "臺": "台", "啓": "啟", "峯": "峰", "滙": "匯", "舘": "館",
    "羣": "群", "裏": "裡", "衞": "衛", "衆": "眾", "牀": "床",
    "敎": "教", "綫": "線", "麪": "麵", "麵": "麵",
}

UNICODE_WHITESPACE = set(
    "\u0009\u000A\u000B\u000C\u000D\u0020\u0085\u00A0\u1680"
    "\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200A"
    "\u2028\u2029\u202F\u205F\u3000"
)

COMPANY_SUFFIXES = [
    "股份有限公司",
    "無限公司",
    "兩合公司",
    "有限公司",
    "企業有限公司",
    "科技有限公司",
    "實業有限公司",
    "企業社",
    "工作室",
    "商行",
    "公司",
    "co.,ltd.",
    "coltd",
    "inc",
    "corp",
    "ltd",
]

ZH_DIGITS = {
    "〇": 0, "零": 0,
    "一": 1, "壹": 1,
    "二": 2, "貳": 2, "兩": 2,
    "三": 3, "參": 3,
    "四": 4, "肆": 4,
    "五": 5, "伍": 5,
    "六": 6, "陸": 6,
    "七": 7, "柒": 7,
    "八": 8, "捌": 8,
    "九": 9, "玖": 9,
}

ZH_UNITS = {"十": 10, "拾": 10, "百": 100, "佰": 100, "千": 1000, "仟": 1000}
ZH_NUM_CHARS = set(ZH_DIGITS.keys()) | set(ZH_UNITS.keys())
ADDR_UNIT_CHARS = set("段巷弄號樓室鄰之")

AREA_CODES = {
    "A": 10, "B": 11, "C": 12, "D": 13, "E": 14, "F": 15,
    "G": 16, "H": 17, "I": 34, "J": 18, "K": 19, "L": 20,
    "M": 21, "N": 22, "O": 35, "P": 23, "Q": 24, "R": 25,
    "S": 26, "T": 27, "U": 28, "V": 29, "W": 32, "X": 30,
    "Y": 31, "Z": 33,
}


def py_levenshtein(a, b, max_dist=None):
    if len(a) <= len(b):
        s, t = a, b
    else:
        s, t = b, a
    m, n = len(s), len(t)
    if max_dist is not None:
        if max_dist < 0 or (n - m) > max_dist:
            return -1
    if m == 0:
        return n
    prev = list(range(m + 1))
    curr = [0] * (m + 1)
    for j in range(1, n + 1):
        curr[0] = j
        row_min = j
        tj = t[j - 1]
        for i in range(1, m + 1):
            cost = 0 if s[i - 1] == tj else 1
            v = min(prev[i] + 1, curr[i - 1] + 1, prev[i - 1] + cost)
            curr[i] = v
            if v < row_min:
                row_min = v
        if max_dist is not None and row_min > max_dist:
            return -1
        prev, curr = curr, prev
    ans = prev[m]
    if max_dist is not None and ans > max_dist:
        return -1
    return ans


def py_damerau_levenshtein(a, b):
    m, n = len(a), len(b)
    if m == 0:
        return n
    if n == 0:
        return m
    max_d = m + n
    width = n + 2
    d = [0] * ((m + 2) * width)
    d[0] = max_d
    for i in range(m + 1):
        d[(i + 1) * width] = max_d
        d[(i + 1) * width + 1] = i
    for j in range(n + 1):
        d[j + 1] = max_d
        d[width + j + 1] = j
    da = {}
    for i in range(1, m + 1):
        db = 0
        for j in range(1, n + 1):
            i1 = da.get(b[j - 1], 0)
            j1 = db
            if a[i - 1] == b[j - 1]:
                db = j
                cost = 0
            else:
                cost = 1
            sub = d[i * width + j] + cost
            ins = d[(i + 1) * width + j] + 1
            dele = d[i * width + j + 1] + 1
            trn = d[i1 * width + j1] + (i - i1 - 1) + 1 + (j - j1 - 1)
            d[(i + 1) * width + j + 1] = min(sub, ins, dele, trn)
        da[a[i - 1]] = i
    return d[(m + 1) * width + n + 1]


def py_levenshtein_sim(a, b):
    max_len = max(len(a), len(b))
    if max_len == 0:
        return 1.0
    dist = py_levenshtein(a, b, None)
    return max(0.0, min(1.0, 1.0 - dist / max_len))


def py_jaro(a, b):
    m, n = len(a), len(b)
    if m == 0 and n == 0:
        return 1.0
    if m == 0 or n == 0:
        return 0.0
    match_dist = max(0, (max(m, n) // 2) - 1)
    s_m = [False] * m
    t_m = [False] * n
    matches = 0
    for i in range(m):
        start = max(0, i - match_dist)
        end = min(n, i + match_dist + 1)
        for j in range(start, end):
            if not t_m[j] and a[i] == b[j]:
                s_m[i] = True
                t_m[j] = True
                matches += 1
                break
    if matches == 0:
        return 0.0
    trans = 0
    k = 0
    for i in range(m):
        if not s_m[i]:
            continue
        while not t_m[k]:
            k += 1
        if a[i] != b[k]:
            trans += 1
        k += 1
    mf = float(matches)
    return ((mf / m) + (mf / n) + ((mf - trans / 2.0) / mf)) / 3.0


def py_jaro_winkler(a, b, prefix_scale=0.1):
    if math.isnan(prefix_scale):
        return float("nan")
    j = py_jaro(a, b)
    p = max(0.0, min(0.25, prefix_scale))
    plen = 0
    for ca, cb in zip(a[:4], b[:4]):
        if ca == cb:
            plen += 1
        else:
            break
    return max(0.0, min(1.0, j + plen * p * (1.0 - j)))


def _char_ngrams(s, n):
    if not s or n == 0:
        return set()
    if len(s) < n:
        return {s}
    return {s[i : i + n] for i in range(len(s) - n + 1)}


def py_ngram_jaccard(a, b, n=2):
    k = max(1, n)
    sa = _char_ngrams(a, k)
    sb = _char_ngrams(b, k)
    if not sa and not sb:
        return 1.0
    u = len(sa | sb)
    return 0.0 if u == 0 else len(sa & sb) / u


def py_ngram_dice(a, b, n=2):
    k = max(1, n)
    sa = _char_ngrams(a, k)
    sb = _char_ngrams(b, k)
    if not sa and not sb:
        return 1.0
    denom = len(sa) + len(sb)
    return 0.0 if denom == 0 else (2.0 * len(sa & sb)) / denom


def py_combined_similarity(a, b):
    if a == b:
        return 1.0
    if not a or not b:
        return 0.0
    return 0.5 * py_jaro_winkler(a, b, 0.1) + 0.5 * py_ngram_dice(a, b, 2)


def py_normalize_cjk(s):
    out = []
    prev_space = True
    for ch in s:
        cp = ord(ch)
        if ch == "\u3000":
            c = " "
        elif 0xFF01 <= cp <= 0xFF5E:
            c = chr(cp - 0xFEE0)
        else:
            c = TW_VARIANTS.get(ch, ch)
        if c in UNICODE_WHITESPACE:
            if not prev_space:
                out.append(" ")
                prev_space = True
            continue
        if c.isalnum() or c == "-":
            out.append(c.lower())
            prev_space = False
    if out and out[-1] == " ":
        out.pop()
    return "".join(out)


def py_normalize_tw_company(name):
    stripped = []
    depth = 0
    for ch in name:
        if ch in ("(", "（", "[", "【"):
            depth += 1
        elif ch in (")", "）", "]", "】"):
            depth = max(0, depth - 1)
        elif depth == 0:
            stripped.append(ch)
    s = py_normalize_cjk("".join(stripped)).replace(" ", "")
    changed = True
    while changed:
        changed = False
        for suf in COMPANY_SUFFIXES:
            if s.endswith(suf) and len(s) > len(suf):
                s = s[: -len(suf)]
                changed = True
                break
    return s


def _zh_num_to_int(s):
    if not s:
        return None
    total = 0
    cur = 0
    saw_unit = False
    for ch in s:
        if ch in ZH_DIGITS:
            cur = ZH_DIGITS[ch]
        elif ch in ZH_UNITS:
            saw_unit = True
            if cur == 0:
                cur = 1
            total += cur * ZH_UNITS[ch]
            cur = 0
        else:
            return None
    if saw_unit:
        return total + cur
    val = 0
    for ch in s:
        val = val * 10 + ZH_DIGITS[ch]
    return val


def py_normalize_tw_address(addr):
    base = py_normalize_cjk(addr).replace(" ", "")
    out = []
    i = 0
    n = len(base)
    while i < n:
        if base[i] in ZH_NUM_CHARS:
            start = i
            while i < n and base[i] in ZH_NUM_CHARS:
                i += 1
            unit_follows = i < n and base[i] in ADDR_UNIT_CHARS
            seg = base[start:i]
            if unit_follows or (out and out[-1].endswith("-")):
                num = _zh_num_to_int(seg)
                if num is not None:
                    out.append(str(num))
                    continue
            out.append(seg)
            continue
        last_ch = out[-1][-1] if out and out[-1] else ""
        if (
            base[i] == "之"
            and (last_ch.isascii() and last_ch.isdigit() or last_ch == "樓")
            and i + 1 < n
            and ((base[i + 1].isascii() and base[i + 1].isdigit()) or base[i + 1] in ZH_NUM_CHARS)
        ):
            out.append("-")
            i += 1
            continue
        if base[i] == "f" and last_ch.isascii() and last_ch.isdigit():
            out.append("樓")
            i += 1
            continue
        out.append(base[i])
        i += 1
    return "".join(out)


def py_tw_tax_id_valid(tax_id):
    s = tax_id.strip("".join(UNICODE_WHITESPACE))
    if len(s) != 8 or not (s.isascii() and s.isdigit()):
        return False
    weights = [1, 2, 1, 2, 1, 2, 4, 1]
    digits = [ord(c) - 48 for c in s]
    total = sum((d * w) // 10 + (d * w) % 10 for d, w in zip(digits, weights))
    if total % 5 == 0:
        return True
    return digits[6] == 7 and (total + 1) % 5 == 0


def py_tw_national_id_valid(nid):
    s = nid.strip("".join(UNICODE_WHITESPACE)).upper()
    if len(s) != 10 or s[0] not in AREA_CODES or s[1] not in ("1", "2", "8", "9"):
        return False
    if not (s[2:].isascii() and s[2:].isdigit()):
        return False
    area = AREA_CODES[s[0]]
    total = (area // 10) + (area % 10) * 9
    weights = [8, 7, 6, 5, 4, 3, 2, 1, 1]
    for i, w in enumerate(weights):
        total += (ord(s[i + 1]) - 48) * w
    return total % 10 == 0


def py_best_match(query, candidates, min_sim=0.0):
    q = py_normalize_cjk(query)
    best_score = min_sim
    best_cand = None
    for cand in candidates:
        if cand is None:
            continue
        sc = py_combined_similarity(q, py_normalize_cjk(cand))
        if sc >= best_score:
            best_score = sc
            best_cand = cand
    return best_cand


def py_best_match_score(query, candidates):
    q = py_normalize_cjk(query)
    best_score = 0.0
    for cand in candidates:
        if cand is None:
            continue
        sc = py_combined_similarity(q, py_normalize_cjk(cand))
        if sc > best_score:
            best_score = sc
    return best_score


def py_fuzzy_match_company(a, b):
    return py_combined_similarity(py_normalize_tw_company(a), py_normalize_tw_company(b))


def py_dedup_clusters(items, threshold=0.85):
    n = len(items)
    if n == 0:
        return []
    norm = [py_normalize_cjk(x) if x is not None else "" for x in items]
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i in range(n):
        for j in range(i + 1, n):
            if py_combined_similarity(norm[i], norm[j]) >= threshold:
                ri, rj = find(i), find(j)
                if ri != rj:
                    if ri < rj:
                        parent[rj] = ri
                    else:
                        parent[ri] = rj

    root_to_id = {}
    next_id = 1
    out = []
    for i in range(n):
        r = find(i)
        if r not in root_to_id:
            root_to_id[r] = next_id
            next_id += 1
        out.append(root_to_id[r])
    return out


# =========================================================================
# SQL helpers & PG runner
# =========================================================================

def sql_lit_text(s):
    if s is None:
        return "NULL::text"
    # Use U&'...' for safe Unicode representation
    parts = []
    for ch in s:
        cp = ord(ch)
        if ch == "'":
            parts.append("''")
        elif ch == "\\":
            parts.append("\\\\")
        elif 0x20 <= cp <= 0x7E:
            parts.append(ch)
        elif cp <= 0xFFFF:
            parts.append(f"\\{cp:04X}")
        else:
            parts.append(f"\\+{cp:06X}")
    return "U&'" + "".join(parts) + "'::text"


def sql_lit_text_arr(items):
    if items is None:
        return "NULL::text[]"
    if len(items) == 0:
        return "'{}'::text[]"
    return "ARRAY[" + ",".join(sql_lit_text(x) for x in items) + "]::text[]"


def run_pg_query(psql_bin, host, port, db, expr_sql, kind):
    # Encode NULL vs non-NULL cleanly using JSONB wrapper
    sql = (
        "SET statement_timeout = '60s';\n"
        "SET temp_file_limit = '512MB';\n"
        f"SELECT to_jsonb( ({expr_sql}) )::text;\n"
    )
    proc = subprocess.run(
        [psql_bin, "-X", "-h", host, "-p", str(port), "-d", db, "-v", "ON_ERROR_STOP=1", "-At", "-F", "\t"],
        input=sql,
        text=True,
        capture_output=True,
    )
    if proc.returncode != 0:
        err = proc.stderr.strip().splitlines()
        msg = " | ".join(err[:2]) if err else "unknown error"
        return ("ERROR", msg)
    lines = proc.stdout.splitlines()
    raw = lines[-1] if lines else ""
    if raw == "":
        return None
    if kind == "float":
        if raw == '"NaN"':
            return float("nan")
        if raw == '"Infinity"':
            return float("inf")
        if raw == '"-Infinity"':
            return float("-inf")
        import json
        return float(json.loads(raw))
    import json
    return json.loads(raw)


def compare_result(kind, expected, got):
    if isinstance(expected, tuple) and expected[0] == "ERROR":
        return isinstance(got, tuple) and got[0] == "ERROR" and expected[1] in got[1]
    if isinstance(got, tuple) and got[0] == "ERROR":
        return False
    if expected is None or got is None:
        return expected is None and got is None
    if kind == "float":
        if math.isnan(expected):
            return isinstance(got, float) and math.isnan(got)
        return abs(float(expected) - float(got)) <= 1e-12
    return expected == got


def build_cases():
    cases = []

    def add(fn, name, sql_tpl, kind, expected):
        cases.append((fn, name, sql_tpl, kind, expected))

    # 1. guimeiyu_levenshtein (12 cases)
    for cname, a, b, md in [
        ("identical", "台北車站", "台北車站", None),
        ("both_empty", "", "", None),
        ("empty_left", "", "台灣", None),
        ("empty_right", "台灣", "", None),
        ("cjk_sub", "台北車站", "臺北車站", None),
        ("classic", "kitten", "sitting", None),
        ("supp_unicode", "𠀀😀A", "𠀀😎A", None),
        ("max_exact", "kitten", "sitting", 3),
        ("max_exceeded", "kitten", "sitting", 2),
        ("max_zero_eq", "abc", "abc", 0),
        ("max_zero_neq", "abc", "abd", 0),
        ("max_negative", "abc", "abc", -1),
        ("max_len_diff", "a", "abcd", 2),
    ]:
        if md is None:
            sql = f"{{S}}.guimeiyu_levenshtein({sql_lit_text(a)}, {sql_lit_text(b)})"
        else:
            sql = f"{{S}}.guimeiyu_levenshtein({sql_lit_text(a)}, {sql_lit_text(b)}, {md})"
        add("guimeiyu_levenshtein", cname, sql, "int", py_levenshtein(a, b, md))
    add("guimeiyu_levenshtein", "null_a_err", "{S}.guimeiyu_levenshtein(NULL, 'abc')", "int", ("ERROR", "argument 0 must not be null"))
    add("guimeiyu_levenshtein", "null_b_err", "{S}.guimeiyu_levenshtein('abc', NULL)", "int", ("ERROR", "argument 1 must not be null"))

    # 2. guimeiyu_damerau_levenshtein (10 cases)
    for cname, a, b in [
        ("identical", "台灣黑熊", "台灣黑熊"),
        ("both_empty", "", ""),
        ("empty_left", "", "abc"),
        ("empty_right", "abc", ""),
        ("adj_transpose_ascii", "ab", "ba"),
        ("adj_transpose_cjk", "台北", "北台"),
        ("unrestricted_ca_abc", "ca", "abc"),
        ("json_special_chars", 'a"b\\c.d', 'a\\b"c.d'),
        ("supp_unicode", "𠀀𠀁", "𠀁𠀀"),
    ]:
        add("guimeiyu_damerau_levenshtein", cname, f"{{S}}.guimeiyu_damerau_levenshtein({sql_lit_text(a)}, {sql_lit_text(b)})", "int", py_damerau_levenshtein(a, b))
    add("guimeiyu_damerau_levenshtein", "null_arg", "{S}.guimeiyu_damerau_levenshtein(NULL, 'a')", "int", None)

    # 3. guimeiyu_levenshtein_sim (7 cases)
    for cname, a, b in [
        ("identical", "櫻花鉤吻鮭", "櫻花鉤吻鮭"),
        ("both_empty", "", ""),
        ("one_empty", "台北", ""),
        ("cjk_1diff", "台積電", "臺積電"),
        ("disjoint", "abc", "xyz"),
        ("mixed_len", "台灣", "台灣積體電路"),
    ]:
        add("guimeiyu_levenshtein_sim", cname, f"{{S}}.guimeiyu_levenshtein_sim({sql_lit_text(a)}, {sql_lit_text(b)})", "float", py_levenshtein_sim(a, b))
    add("guimeiyu_levenshtein_sim", "null_arg", "{S}.guimeiyu_levenshtein_sim('a', NULL)", "float", None)

    # 4. guimeiyu_jaro (9 cases)
    for cname, a, b in [
        ("identical", "台北101", "台北101"),
        ("both_empty", "", ""),
        ("one_empty", "", "abc"),
        ("martha", "MARTHA", "MARHTA"),
        ("dixon", "DIXON", "DICKSONX"),
        ("single_eq", "台", "台"),
        ("single_neq", "台", "高"),
        ("no_match", "abc", "xyz"),
    ]:
        add("guimeiyu_jaro", cname, f"{{S}}.guimeiyu_jaro({sql_lit_text(a)}, {sql_lit_text(b)})", "float", py_jaro(a, b))
    add("guimeiyu_jaro", "null_arg", "{S}.guimeiyu_jaro(NULL, 'a')", "float", None)

    # 5. guimeiyu_jaro_winkler (10 cases)
    for cname, a, b, ps in [
        ("default_cjk", "台灣積體電路", "台灣積體電力", None),
        ("martha_default", "MARTHA", "MARHTA", None),
        ("scale_zero", "MARTHA", "MARHTA", 0.0),
        ("scale_max", "MARTHA", "MARHTA", 0.25),
        ("scale_clamp_neg", "abc", "abd", -0.5),
        ("scale_clamp_hi", "abc", "abd", 0.8),
        ("prefix_cap_4", "abcdefgh", "abcdefxy", 0.1),
        ("both_empty", "", "", 0.1),
    ]:
        if ps is None:
            sql = f"{{S}}.guimeiyu_jaro_winkler({sql_lit_text(a)}, {sql_lit_text(b)})"
            exp = py_jaro_winkler(a, b, 0.1)
        else:
            sql = f"{{S}}.guimeiyu_jaro_winkler({sql_lit_text(a)}, {sql_lit_text(b)}, {ps})"
            exp = py_jaro_winkler(a, b, ps)
        add("guimeiyu_jaro_winkler", cname, sql, "float", exp)
    add("guimeiyu_jaro_winkler", "scale_nan", "{S}.guimeiyu_jaro_winkler('abc', 'abd', 'NaN'::float8)", "float", float("nan"))
    add("guimeiyu_jaro_winkler", "null_arg", "{S}.guimeiyu_jaro_winkler('a', NULL)", "float", None)

    # 6. guimeiyu_ngram_jaccard (9 cases)
    for cname, a, b, nv in [
        ("default_cjk", "櫻花鉤吻鮭", "櫻花鈎吻鮭", None),
        ("n1", "台北", "北台", 1),
        ("n3", "台灣積體電路", "台灣積體電力", 3),
        ("n_zero_clamp", "ab", "ba", 0),
        ("n_neg_clamp", "ab", "ba", -3),
        ("shorter_than_n", "台", "台", 3),
        ("both_empty", "", "", 2),
        ("one_empty", "台北", "", 2),
    ]:
        if nv is None:
            sql = f"{{S}}.guimeiyu_ngram_jaccard({sql_lit_text(a)}, {sql_lit_text(b)})"
            exp = py_ngram_jaccard(a, b, 2)
        else:
            sql = f"{{S}}.guimeiyu_ngram_jaccard({sql_lit_text(a)}, {sql_lit_text(b)}, {nv})"
            exp = py_ngram_jaccard(a, b, nv)
        add("guimeiyu_ngram_jaccard", cname, sql, "float", exp)
    add("guimeiyu_ngram_jaccard", "null_arg", "{S}.guimeiyu_ngram_jaccard(NULL, 'a')", "float", None)

    # 7. guimeiyu_ngram_dice (9 cases)
    for cname, a, b, nv in [
        ("default_cjk", "櫻花鉤吻鮭", "櫻花鈎吻鮭", None),
        ("n1", "台北", "北台", 1),
        ("n3", "台灣積體電路", "台灣積體電力", 3),
        ("n_zero_clamp", "ab", "ba", 0),
        ("shorter_than_n", "台", "高", 3),
        ("repeated_ngrams", "aaaa", "aa", 2),
        ("both_empty", "", "", 2),
        ("one_empty", "", "台北", 2),
    ]:
        if nv is None:
            sql = f"{{S}}.guimeiyu_ngram_dice({sql_lit_text(a)}, {sql_lit_text(b)})"
            exp = py_ngram_dice(a, b, 2)
        else:
            sql = f"{{S}}.guimeiyu_ngram_dice({sql_lit_text(a)}, {sql_lit_text(b)}, {nv})"
            exp = py_ngram_dice(a, b, nv)
        add("guimeiyu_ngram_dice", cname, sql, "float", exp)
    add("guimeiyu_ngram_dice", "null_arg", "{S}.guimeiyu_ngram_dice('a', NULL)", "float", None)

    # 8. guimeiyu_normalize_cjk (10 cases)
    for cname, s in [
        ("variants_all", "臺啓峯滙舘羣裏衞衆牀敎綫麪麵"),
        ("fullwidth_ascii", "ＡＢＣ１２３！＠＃　ＸＹＺ"),
        ("nbsp_and_tabs", "臺北\u00A0\t\n  車站\u3000"),
        ("punct_underscore_hyphen", "abc_def-ghi, jkl!@#※—・"),
        ("punct_only", "  , . ! @ #  "),
        ("punct_between_spaces", "foo , bar"),
        ("unicode_supp_emoji", "Éß𠀀😀台灣"),
        ("empty", ""),
        ("hyphen_keep", "101-A-2"),
    ]:
        add("guimeiyu_normalize_cjk", cname, f"{{S}}.guimeiyu_normalize_cjk({sql_lit_text(s)})", "text", py_normalize_cjk(s))
    add("guimeiyu_normalize_cjk", "null_arg", "{S}.guimeiyu_normalize_cjk(NULL)", "text", None)

    # 9. guimeiyu_normalize_tw_company (11 cases)
    for cname, s in [
        ("tsmc_full", "臺灣積體電路製造股份有限公司"),
        ("tsmc_paren", "台灣積體電路製造（股）公司"),
        ("nested_parens", "鴻海精密工業(台灣【總部】)股份有限公司"),
        ("unmatched_close", "台達電子)股份有限公司"),
        ("tech_ltd", "聯發科技有限公司"),
        ("studio", "大安設計工作室"),
        ("enterprise_shop", "阿明小吃企業社"),
        ("english_coltd", "ACME Co., Ltd."),
        ("english_inc", "Taiwan Cloud Inc."),
        ("suffix_only_keep", "有限公司"),
    ]:
        add("guimeiyu_normalize_tw_company", cname, f"{{S}}.guimeiyu_normalize_tw_company({sql_lit_text(s)})", "text", py_normalize_tw_company(s))
    add("guimeiyu_normalize_tw_company", "null_arg", "{S}.guimeiyu_normalize_tw_company(NULL)", "text", None)

    # 10. guimeiyu_normalize_tw_address (11 cases)
    for cname, s in [
        ("full_taipei", "臺北市信義區松仁路二段三十五巷十二弄八號之三 10F"),
        ("zhi_between_digits", "台北市大安區忠孝東路四段100之3號5樓之二"),
        ("positional_digits", "台中市西屯區台灣大道二五號"),
        ("hundreds_thousands", "高雄市前鎮區中華五路一千二百三十四號一百零二室"),
        ("formal_numerals", "新北市板橋區文化路貳段拾貳巷捌號參樓"),
        ("non_unit_road", "高雄市三民區十全一路"),
        ("floor_lower_f", "桃園市中壢區中大路300號b1f"),
        ("f_not_after_digit", "台北市信義區cafe路5號"),
        ("fullwidth_addr", "臺北縣板橋市文化路１段１００號２Ｆ"),
        ("empty", ""),
    ]:
        add("guimeiyu_normalize_tw_address", cname, f"{{S}}.guimeiyu_normalize_tw_address({sql_lit_text(s)})", "text", py_normalize_tw_address(s))
    add("guimeiyu_normalize_tw_address", "null_arg", "{S}.guimeiyu_normalize_tw_address(NULL)", "text", None)

    # 11. guimeiyu_tw_tax_id_valid (10 cases)
    for cname, s in [
        ("tsmc_valid", "22099131"),
        ("standard_valid", "04595257"),
        ("mof_2023_7th7", "10458575"),
        ("trimmed_valid", " \t22099131\u3000"),
        ("invalid_checksum", "22099132"),
        ("too_short", "2209913"),
        ("too_long", "220991310"),
        ("non_digit", "2209913A"),
        ("empty", ""),
    ]:
        add("guimeiyu_tw_tax_id_valid", cname, f"{{S}}.guimeiyu_tw_tax_id_valid({sql_lit_text(s)})", "bool", py_tw_tax_id_valid(s))
    add("guimeiyu_tw_tax_id_valid", "null_arg", "{S}.guimeiyu_tw_tax_id_valid(NULL)", "bool", None)

    # 12. guimeiyu_tw_national_id_valid (11 cases)
    for cname, s in [
        ("citizen_male", "A123456789"),
        ("citizen_female", "F234567898"),
        ("resident_8", "A800000014"),
        ("resident_9", "A900000016"),
        ("lowercase_trimmed", " a123456789 "),
        ("bad_checksum", "A123456780"),
        ("bad_second_digit", "A323456789"),
        ("bad_area", "1123456789"),
        ("too_short", "A12345678"),
        ("empty", ""),
    ]:
        add("guimeiyu_tw_national_id_valid", cname, f"{{S}}.guimeiyu_tw_national_id_valid({sql_lit_text(s)})", "bool", py_tw_national_id_valid(s))
    add("guimeiyu_tw_national_id_valid", "null_arg", "{S}.guimeiyu_tw_national_id_valid(NULL)", "bool", None)

    # 13. guimeiyu_best_match (8 cases)
    for cname, q, cands, ms in [
        ("exact_after_norm", "臺北101", ["台北一零一", "台北101", "高雄85"], None),
        ("fuzzy_hit", "台灣積體電路", ["台積電", "台灣積體電力", "聯發科"], 0.7),
        ("below_min_sim", "台灣積體電路", ["高雄85", "日月潭"], 0.9),
        ("tie_later_wins", "ab", ["ac", "ad"], 0.0),
        ("with_nulls", "臺北", [None, "高雄", "台北", None], 0.5),
        ("empty_cands", "臺北", [], 0.0),
        ("all_null_cands", "臺北", [None, None], 0.0),
    ]:
        if ms is None:
            sql = f"{{S}}.guimeiyu_best_match({sql_lit_text(q)}, {sql_lit_text_arr(cands)})"
            exp = py_best_match(q, cands, 0.0)
        else:
            sql = f"{{S}}.guimeiyu_best_match({sql_lit_text(q)}, {sql_lit_text_arr(cands)}, {ms})"
            exp = py_best_match(q, cands, ms)
        add("guimeiyu_best_match", cname, sql, "text", exp)
    add("guimeiyu_best_match", "null_arg", "{S}.guimeiyu_best_match(NULL, ARRAY['a'])", "text", None)

    # 14. guimeiyu_best_match_score (6 cases)
    for cname, q, cands in [
        ("exact_norm", "臺北101", ["台北101", "高雄85"]),
        ("fuzzy", "台灣積體電路", ["台灣積體電力", "日月潭"]),
        ("with_nulls", "臺北", [None, "台北"]),
        ("empty_cands", "臺北", []),
        ("all_null_cands", "臺北", [None, None]),
    ]:
        add("guimeiyu_best_match_score", cname, f"{{S}}.guimeiyu_best_match_score({sql_lit_text(q)}, {sql_lit_text_arr(cands)})", "float", py_best_match_score(q, cands))
    add("guimeiyu_best_match_score", "null_arg", "{S}.guimeiyu_best_match_score('a', NULL)", "float", None)

    # 15. guimeiyu_fuzzy_match_company (6 cases)
    for cname, a, b in [
        ("same_after_norm", "台灣積體電路製造股份有限公司", "臺灣積體電路製造(股)公司"),
        ("minor_diff", "鴻海精密工業股份有限公司", "鴻海精密股份有限公司"),
        ("disjoint", "台積電股份有限公司", "統一超商股份有限公司"),
        ("both_empty", "", ""),
        ("one_empty", "台積電", ""),
    ]:
        add("guimeiyu_fuzzy_match_company", cname, f"{{S}}.guimeiyu_fuzzy_match_company({sql_lit_text(a)}, {sql_lit_text(b)})", "float", py_fuzzy_match_company(a, b))
    add("guimeiyu_fuzzy_match_company", "null_arg", "{S}.guimeiyu_fuzzy_match_company(NULL, 'a')", "float", None)

    # 16. guimeiyu_dedup_clusters (8 cases)
    for cname, items, thr in [
        ("tw_variants_default", ["臺北市信義區", "台北市信義區", "高雄市前鎮區", "高雄前鎮區"], None),
        ("transitive_closure", ["abcdef", "abcdeg", "abcdfg", "zzzzzz"], 0.75),
        ("high_threshold", ["臺北市信義區", "台北市信義區", "台北市信義"], 0.99),
        ("with_nulls_and_empty", ["台北", None, "臺北", None, ""], 0.85),
        ("single_item", ["櫻花鉤吻鮭"], 0.85),
        ("empty_array", [], 0.85),
        ("low_threshold_all_one", ["台灣", "台彎", "台北"], 0.3),
    ]:
        if thr is None:
            sql = f"{{S}}.guimeiyu_dedup_clusters({sql_lit_text_arr(items)})"
            exp = py_dedup_clusters(items, 0.85)
        else:
            sql = f"{{S}}.guimeiyu_dedup_clusters({sql_lit_text_arr(items)}, {thr})"
            exp = py_dedup_clusters(items, thr)
        add("guimeiyu_dedup_clusters", cname, sql, "int_arr", exp)
    add("guimeiyu_dedup_clusters", "null_arg", "{S}.guimeiyu_dedup_clusters(NULL)", "int_arr", None)

    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--psql", required=True)
    ap.add_argument("--host", required=True)
    ap.add_argument("--port", required=True, type=int)
    ap.add_argument("--db", required=True)
    ap.add_argument("--rust-schema", default="public")
    ap.add_argument("--port-schema", default="guimeiyu_portable")
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--tag", default="guimeiyu")
    args = ap.parse_args()

    os.makedirs(args.outdir, exist_ok=True)
    cases = build_cases()
    has_rust = args.rust_schema.lower() != "none"

    stats = defaultdict(lambda: [0, 0, 0, 0])  # [total, py_rust_ok, py_port_ok, rust_port_ok]
    failures = []

    for fn, name, sql_tpl, kind, expected in cases:
        port_res = run_pg_query(args.psql, args.host, args.port, args.db, sql_tpl.replace("{S}", args.port_schema), kind)
        py_port_ok = compare_result(kind, expected, port_res)

        if has_rust:
            rust_res = run_pg_query(args.psql, args.host, args.port, args.db, sql_tpl.replace("{S}", args.rust_schema), kind)
            py_rust_ok = compare_result(kind, expected, rust_res)
            if isinstance(expected, tuple) and expected[0] == "ERROR":
                rust_port_ok = isinstance(rust_res, tuple) and rust_res[0] == "ERROR" and isinstance(port_res, tuple) and port_res[0] == "ERROR"
            else:
                rust_port_ok = compare_result(kind, rust_res, port_res)
            if not py_rust_ok:
                failures.append(("py_vs_rust", fn, name, repr(expected), repr(rust_res)))
            if not rust_port_ok:
                failures.append(("rust_vs_portable", fn, name, repr(rust_res), repr(port_res)))
        else:
            py_rust_ok = True
            rust_port_ok = True

        if not py_port_ok:
            failures.append(("py_vs_portable", fn, name, repr(expected), repr(port_res)))

        st = stats[fn]
        st[0] += 1
        if py_rust_ok:
            st[1] += 1
        if py_port_ok:
            st[2] += 1
        if rust_port_ok:
            st[3] += 1

    sum_path = os.path.join(args.outdir, f"oracle_{args.tag}_summary.tsv")
    fail_path = os.path.join(args.outdir, f"oracle_{args.tag}_failures.tsv")

    tot = [0, 0, 0, 0]
    with open(sum_path, "w", encoding="utf-8") as f:
        f.write("function\tcases\tpy_vs_rust_pass\tpy_vs_portable_pass\trust_vs_portable_pass\n")
        for fn in sorted(stats.keys()):
            st = stats[fn]
            for i in range(4):
                tot[i] += st[i]
            f.write(f"{fn}\t{st[0]}\t{st[1]}\t{st[2]}\t{st[3]}\n")
        f.write(f"TOTAL\t{tot[0]}\t{tot[1]}\t{tot[2]}\t{tot[3]}\n")

    with open(fail_path, "w", encoding="utf-8") as f:
        f.write("kind\tfunction\tcase\texpected\tgot\n")
        for row in failures:
            f.write("\t".join(row) + "\n")

    print(f"ORACLE {args.tag}: cases={tot[0]} py_vs_rust={tot[1]}/{tot[0]} py_vs_portable={tot[2]}/{tot[0]} rust_vs_portable={tot[3]}/{tot[0]} failures={len(failures)}")
    if failures:
        for row in failures[:20]:
            print("  FAIL:", row)
        sys.exit(1)


if __name__ == "__main__":
    main()
