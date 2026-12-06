"""Attach a "what changed and where" comparison to revision events (runs inside the collector).

For each revision it now produces:
  data/diffs/<stem>.json   table-by-table numbers (diff.py) + page-by-page exact changes (visual.py)
  data/diffs/<stem>.md     Arabic report: page, before, after, and before/after pictures
  data/diffs/img/*.png     the pictures (red = before, green = after)
The Issue carries the exact changes and the first pictures, with a link to the full report.
"""
from __future__ import annotations

import os
import re

import diff
import visual
from common import DATA, http_get, log, save_json

DIR = DATA / "diffs"
IMG = DIR / "img"
TYPES = {"revision", "revision_same_url", "new_upload_unverified"}
AR = visual.AR_KIND


def _get(url: str | None) -> bytes | None:
    if not url:
        return None
    r = http_get(url, timeout=180)
    return r.content if r is not None and r.status_code == 200 and r.content else None


def _repo() -> str:
    return os.environ.get("GITHUB_REPOSITORY", "ov2040/reports-hub")


def _day(s: str | None) -> str:
    return (s or "")[:10]


def issue_lines(d: dict, stem: str, max_items: int = 10, max_images: int = 3) -> list[str]:
    """Exact before/after per page for the Issue, then pictures and a link to the full report."""
    v = d.get("visual") or {}
    repo = _repo()
    out = [f"**ماذا تغيّر بالضبط:** {v.get('summary_ar') or d.get('summary_ar', '')}"]
    n = 0
    for p in v.get("pages", []):
        out.append(f"- **صفحة {p['page']}**")
        for c in p["changes"]:
            if n >= max_items:
                break
            if c["kind"] == "graphic":
                out.append("  - رسم أو صورة تغيّر (انظر الصورة)")
            else:
                out.append(f"  - {AR[c['kind']]}: `{(c.get('before') or '—')[:160]}` ← `{(c.get('after') or '—')[:160]}`")
            n += 1
    if v.get("page_count_changed"):
        out.append(f"- عدد الصفحات تغيّر: {v['pages_old']} ← {v['pages_new']}")
    shown = 0
    for p in v.get("pages", []):
        for f in p["images"]:
            if shown >= max_images:
                break
            out += ["", f"صفحة {p['page']} (الأحمر قبل، الأخضر بعد):",
                    f"![صفحة {p['page']}](https://raw.githubusercontent.com/{repo}/main/data/diffs/img/{f})"]
            shown += 1
    out += ["", f"التقرير الكامل بالصور: https://github.com/{repo}/blob/main/data/diffs/{stem}.md"]
    if d.get("changed_cells") or not v.get("pages"):
        out += ["", "**قراءة الجداول:**"] + diff.lines_ar(d)[1:]
    return out


def build(old: bytes, new: bytes, kind: str, meta: dict) -> tuple[dict, str]:
    """Compare two versions, save JSON, pictures and the Markdown report. Returns (result, stem)."""
    stem = re.sub(r"[^\w.-]", "_", f"{meta['id']}_{kind}_v{meta['from_v']}-v{meta['to_v']}")
    d = diff.compare(old, new, kind) or {}
    d.update(meta)
    d["slot"] = kind
    if not kind.startswith("xls"):
        try:
            labels = (f"v{meta['from_v']} · {_day(meta.get('from_uploaded'))}", f"v{meta['to_v']} · {_day(meta.get('to_uploaded'))}")
            d["visual"] = visual.compare(old, new, IMG, stem, labels)
            pages = d["visual"]["pages"]
            if pages:
                d["summary_ar"] = "؛ ".join(p["summary_ar"] for p in pages[:8]) + "."
            elif not d.get("tables"):
                d["summary_ar"] = "لا فرق ظاهر في أي صفحة؛ الفرق في بيانات الملف الداخلية فقط."
        except Exception as ex:  # never stop the monitoring run
            d["visual_error"] = f"{type(ex).__name__}: {str(ex)[:200]}"
    save_json(DIR / f"{stem}.json", d)
    (DIR / f"{stem}.md").write_text(visual.report_md(d) if d.get("visual") else _xlsx_md(d), encoding="utf-8")
    return d, stem


def _xlsx_md(d: dict) -> str:
    lines = [f"# ماذا تغيّر: {d.get('title_ar') or d.get('title_en')}", "",
             f"- **النسختان:** v{d.get('from_v')} ← v{d.get('to_v')} (الملف: {d.get('slot')})",
             f"- **الخلاصة:** {d.get('summary_ar', '')}", ""]
    for t in d.get("tables", []):
        lines += [f"## {'ورقة' if d.get('kind') == 'xlsx' else 'جدول'} {t.get('table') or ''} {t.get('title') or ''}", "",
                  "| البند | الخلية | قبل | بعد |", "|---|---|---|---|"]
        for c in t["changes"]:
            lines.append(f"| {c.get('row')} | {c.get('cell') or c.get('col') or ''} | {c.get('old') or '—'} | {c.get('new') or '—'} |")
        lines.append("")
    return "\n".join(lines) + "\n"


def attach(events: list[dict]) -> None:
    for e in events:
        prev = e.get("previous")
        if e.get("type") not in TYPES or not prev:
            continue
        new = _get(e.get("url"))
        old = _get(prev.get("archive_url")) or (_get(prev.get("url")) if prev.get("url") != e.get("url") else None)
        if not new or not old:
            e["diff"] = {"summary_ar": "لم تتوفر النسخة السابقة للمقارنة (لم تُؤرشف قبل استبدالها).", "lines": []}
            continue
        kind = e.get("slot") or "pdf_en"
        meta = {"id": e["id"], "from_v": prev["v"], "to_v": e["version"], "title_ar": e.get("title_ar"),
                "title_en": e.get("title_en"), "old_url": prev.get("archive_url") or prev.get("url"),
                "new_url": e.get("url"), "at": e.get("at"),
                "from_uploaded": prev.get("uploaded"), "to_uploaded": e.get("uploaded") or e.get("at")}
        d, stem = build(old, new, kind, meta)
        e["diff"] = {"summary_ar": d.get("summary_ar"), "file": f"diffs/{stem}.json", "report": f"diffs/{stem}.md",
                     "changed": d.get("changed_cells", 0), "pages": (d.get("visual") or {}).get("changed_pages", []),
                     "lines": issue_lines(d, stem)}
        log(f"diff {e['id']} {kind} v{prev['v']}->v{e['version']}: {d.get('summary_ar')}")
