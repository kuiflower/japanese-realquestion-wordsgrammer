#!/usr/bin/env python3
"""Import N2真题单词 / N2真题语法 from Google Sheet CSV into data/sets."""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import unicodedata
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHEETS_DIR = ROOT / "data" / "raw" / "sheets"
SETS_DIR = ROOT / "data" / "sets"

SHEET_ID = "19caNBUOWrRwjFaWqPOrfXEPkk2BnqR-t_VRznNRpjLE"
TABS = {
    "words": {"gid": "1186636389", "file": "N2真题单词.csv", "category": "单词"},
    "grammar": {"gid": "1624563383", "file": "N2真题语法.csv", "category": "语法"},
}

DATE_RE = re.compile(r"^(\d{4})[.\-/年](\d{1,2})\s*月?$")
OTHER_HEADERS = {"其他", "其它", "other"}
# special non-date columns → (exam_key used in set_id, display title stem, sort key)
SPECIAL_COLUMNS = {
    "其他": ("other", "其他", "0000-00"),
    "其它": ("other", "其他", "0000-00"),
    "other": ("other", "其他", "0000-00"),
}
TABLE_ORIG = re.compile(r"表格原文写作「([^」]+)」")
# 表格里常见「用心(ようじん)」「たたない(経つ)」
WORD_KANA = re.compile(
    r"^(?P<word>.+?)[（(](?P<kana>[\u3040-\u309F\u30A0-\u30FFー・〜～…]+)[）)]\s*$"
)


def nf(s: str) -> str:
    return unicodedata.normalize("NFKC", (s or "").strip())


def nkey(s: str) -> str:
    return nf(s).casefold()


def split_word_kana(cell: str) -> tuple[str, str]:
    """Return (word, kana_hint). kana_hint may be empty."""
    w = nf(cell)
    if not w:
        return "", ""
    m = WORD_KANA.match(w)
    if m:
        return nf(m.group("word")), nf(m.group("kana"))
    return w, ""


def clean_meaning(s: str) -> str:
    s = nf(s)
    s = s.replace("**", "")
    s = s.replace("。。", "……").replace("......", "……").replace("...", "…")
    return s


def parse_column_key(header: str) -> tuple[str, str, str] | None:
    """Return (set_key, title_label, exam_date_sort) or None."""
    h = nf(header)
    if not h:
        return None
    if h.casefold() in {k.casefold() for k in SPECIAL_COLUMNS}:
        # normalize via exact / casefold match
        for k, v in SPECIAL_COLUMNS.items():
            if h.casefold() == k.casefold():
                return v
    m = DATE_RE.match(h)
    if not m:
        return None
    exam = f"{m.group(1)}-{int(m.group(2)):02d}"
    return exam, exam, exam


def parse_exam(header: str) -> str | None:
    """Backward-compatible: dated columns only (legacy helpers)."""
    info = parse_column_key(header)
    if not info:
        return None
    set_key, _title, exam_date = info
    if set_key == "other":
        return "other"
    return exam_date


def read_csv(path: Path) -> list[list[str]]:
    raw = path.read_bytes()
    text = None
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise SystemExit(f"cannot decode {path}")
    return list(csv.reader(text.splitlines()))


def download_tab(gid: str, dest: Path) -> None:
    url = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=csv&gid={gid}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        dest.write_bytes(resp.read())


def blank_entry(
    set_id: str,
    idx: int,
    word: str,
    entry_type: str,
    meaning: str = "",
    kana: str = "",
) -> dict:
    return {
        "id": f"{set_id}-{idx:03d}",
        "word": word,
        "kana": kana,
        "meaning": meaning,
        "type": entry_type,
        "mondai": "",
        "ban": "",
        "jumpId": "",
        "sourceJa": "",
        "sourceZh": "",
        "explain": "",
    }


def build_alias_map(existing: list[dict]) -> dict[str, dict]:
    """Map sheet-original spellings mentioned in explain back to corrected entries."""
    aliases: dict[str, dict] = {}
    for item in existing:
        w = nf(str(item.get("word") or ""))
        if w:
            aliases.setdefault(nkey(w), item)
        explain = str(item.get("explain") or "")
        for m in TABLE_ORIG.finditer(explain):
            aliases.setdefault(nkey(m.group(1)), item)
        # also: 表格写作「X」 / 表格写作「X(Y)」
        for m in re.finditer(r"表格写作「([^」]+)」", explain):
            raw = m.group(1)
            aliases.setdefault(nkey(raw), item)
            base = raw.split("(", 1)[0]
            if base != raw:
                aliases.setdefault(nkey(base), item)
    return aliases


def merge_entries(
    set_id: str,
    entry_type: str,
    sheet_items: list[tuple[str, str, str]],
    existing: list[dict],
) -> tuple[list[dict], dict[str, int]]:
    """sheet_items: (word, meaning, kana_hint)"""
    aliases = build_alias_map(existing)
    merged: list[dict] = []
    stats = {"new": 0, "kept": 0}
    used_ids: set[str] = set()

    for i, (word, meaning, kana_hint) in enumerate(sheet_items, start=1):
        old = aliases.get(nkey(word))
        if old and id(old) not in used_ids:
            used_ids.add(id(old))
            row = dict(old)
            # keep corrected headword if we matched via alias
            if nkey(str(old.get("word") or "")) != nkey(word) and TABLE_ORIG.search(
                str(old.get("explain") or "")
            ):
                pass  # keep corrected word
            else:
                row["word"] = word
            if meaning and not str(row.get("meaning") or "").strip():
                row["meaning"] = meaning
            if kana_hint and not str(row.get("kana") or "").strip():
                row["kana"] = kana_hint
            stats["kept"] += 1
        else:
            row = blank_entry(
                set_id, i, word, entry_type, meaning=meaning, kana=kana_hint
            )
            stats["new"] += 1
        row["id"] = f"{set_id}-{i:03d}"
        row["type"] = entry_type
        merged.append(row)

    stats["removed"] = max(0, len(existing) - stats["kept"])
    stats["total"] = len(merged)
    stats["needs_enrich"] = sum(
        1
        for r in merged
        if not str(r.get("kana") or "").strip()
        or not str(r.get("meaning") or "").strip()
        or not str(r.get("sourceJa") or "").strip()
    )
    return merged, stats


def extract_words_columns(
    rows: list[list[str]],
) -> dict[str, tuple[str, str, list[tuple[str, str, str]]]]:
    """Return set_key → (title_label, exam_date_sort, items)."""
    if not rows:
        return {}
    headers = rows[0]
    out: dict[str, tuple[str, str, list[tuple[str, str, str]]]] = {}
    for col, h in enumerate(headers):
        info = parse_column_key(h)
        if not info:
            continue
        set_key, title_label, exam_date = info
        items: list[tuple[str, str, str]] = []
        seen: set[str] = set()
        for row in rows[1:]:
            if col >= len(row):
                continue
            raw = nf(row[col])
            if not raw or raw in {"-", "—", "－", "/"}:
                continue
            w, kana = split_word_kana(raw)
            if not w:
                continue
            k = nkey(w)
            if k in seen:
                continue
            seen.add(k)
            items.append((w, "", kana))
        out[set_key] = (title_label, exam_date, items)
    return out


def extract_grammar_columns(
    rows: list[list[str]],
) -> dict[str, tuple[str, str, list[tuple[str, str, str]]]]:
    """Date header on word col; adjacent empty-header col holds Chinese gloss."""
    if not rows:
        return {}
    headers = rows[0]
    out: dict[str, tuple[str, str, list[tuple[str, str, str]]]] = {}
    for col, h in enumerate(headers):
        info = parse_column_key(h)
        if not info:
            continue
        set_key, title_label, exam_date = info
        items: list[tuple[str, str, str]] = []
        seen: set[str] = set()
        for row in rows[1:]:
            raw = nf(row[col]) if col < len(row) else ""
            m = clean_meaning(row[col + 1]) if col + 1 < len(row) else ""
            if not raw or raw in {"-", "—", "－", "/"}:
                continue
            w, kana = split_word_kana(raw)
            # normalize leading ~ / 〜 used in grammar patterns
            if w.startswith("~"):
                w = "〜" + w[1:]
            k = nkey(w)
            if k in seen:
                continue
            seen.add(k)
            items.append((w, m, kana))
        out[set_key] = (title_label, exam_date, items)
    return out


def ensure_meta(
    set_id: str,
    exam_date: str,
    category: str,
    title_label: str,
) -> Path:
    folder = SETS_DIR / set_id
    folder.mkdir(parents=True, exist_ok=True)
    meta_p = folder / "meta.json"
    sheet_name = "N2真题单词" if category == "单词" else "N2真题语法"
    if title_label == "其他" or set_id.startswith("other-"):
        title = f"其他{category}"
        criteria = ["按表格「其他」列原样导入"]
    elif "-" in exam_date and exam_date[:4].isdigit():
        y, m = exam_date.split("-", 1)
        title = f"{y}年{int(m)}月真题{category}"
        criteria = ["按表格中该年该月一列原样导入"]
    else:
        title = f"{title_label}{category}"
        criteria = [f"按表格「{title_label}」列原样导入"]
    meta = {
        "id": set_id,
        "title": title,
        "level": "N2",
        "category": category,
        "examDate": exam_date,
        "source": [f"表格分页「{sheet_name}」"],
        "selectionCriteria": criteria,
        "entryCountNote": "表格当前已填写的条目；表格更新后可再导入",
    }
    if meta_p.exists():
        old = json.loads(meta_p.read_text(encoding="utf-8"))
        # keep title/custom fields if already set, but refresh id/examDate/category
        old.update(
            {
                "id": set_id,
                "level": "N2",
                "category": category,
                "examDate": exam_date,
            }
        )
        if not old.get("title"):
            old["title"] = title
        # always refresh title for 其他 so rename sticks
        if set_id.startswith("other-"):
            old["title"] = title
            old["selectionCriteria"] = criteria
        meta = old
    meta_p.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    words_p = folder / "words.json"
    if not words_p.exists():
        words_p.write_text("[]\n", encoding="utf-8")
    return folder


def import_category(kind: str, dry_run: bool) -> list[str]:
    conf = TABS[kind]
    path = SHEETS_DIR / conf["file"]
    if not path.exists():
        return [f"MISSING {path}"]
    rows = read_csv(path)
    category = conf["category"]
    suffix = "words" if category == "单词" else "grammar"
    columns = extract_words_columns(rows) if kind == "words" else extract_grammar_columns(rows)
    logs: list[str] = []
    for set_key in sorted(columns.keys(), reverse=True):
        title_label, exam_date, items = columns[set_key]
        set_id = f"{set_key}-n2-{suffix}"
        if not dry_run:
            folder = ensure_meta(set_id, exam_date, category, title_label)
        else:
            folder = SETS_DIR / set_id
        words_p = folder / "words.json"
        existing = json.loads(words_p.read_text(encoding="utf-8")) if words_p.exists() else []
        merged, stats = merge_entries(set_id, category, items, existing)
        logs.append(
            f"{set_id}: {stats['total']} "
            f"(+{stats['new']} new, kept {stats['kept']}, −{stats['removed']} off-sheet, "
            f"{stats['needs_enrich']} need enrich)"
        )
        if not dry_run:
            words_p.write_text(json.dumps(merged, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return logs


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--download", action="store_true", help="Re-download CSV from Google Sheets")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--words-only", action="store_true")
    ap.add_argument("--grammar-only", action="store_true")
    args = ap.parse_args()

    SHEETS_DIR.mkdir(parents=True, exist_ok=True)
    if args.download:
        for conf in TABS.values():
            dest = SHEETS_DIR / conf["file"]
            print(f"download gid={conf['gid']} -> {dest.name}")
            download_tab(conf["gid"], dest)

    kinds = ["words", "grammar"]
    if args.words_only:
        kinds = ["words"]
    if args.grammar_only:
        kinds = ["grammar"]

    any_ok = False
    for kind in kinds:
        path = SHEETS_DIR / TABS[kind]["file"]
        if not path.exists():
            print(f"MISSING {path} (pass --download)")
            continue
        any_ok = True
        print(f"=== {path.name} ===")
        for line in import_category(kind, args.dry_run):
            print(line)

    if not any_ok:
        sys.exit(1)
    if args.dry_run:
        print("\n(dry-run: no files written)")


if __name__ == "__main__":
    main()
