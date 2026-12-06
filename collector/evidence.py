"""Write EVIDENCE.md: the plain-language log of every change found in NCSI files, with its proof.

Live cases come from data/events.json and data/diffs/*.json (written by the collector).
Explanations of live cases and the cases found before live monitoring come from config/evidence_history.json.
Run on every collection; safe to run by hand: python collector/evidence.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DATA, ROOT  # noqa: E402

KIND = {"number": "أرقام", "period": "تسمية فترة", "text": "نص", "graphic": "رسم أو صورة"}
SLOT = {"pdf_en": "PDF إنجليزي", "pdf_ar": "PDF عربي", "xls_en": "Excel إنجليزي", "xls_ar": "Excel عربي"}
REV = {"revision", "revision_same_url", "new_upload_unverified"}


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _short(s: str | None, n: int = 140) -> str:
    s = (s or "—").replace("|", "/").replace("\n", " ")
    return s if len(s) <= n else s[: n - 1] + "…"


def build() -> str:
    events = _load(DATA / "events.json", {"events": []})["events"]
    cfg = _load(ROOT / "config" / "evidence_history.json", {"notes": {}, "history": []})
    notes = cfg.get("notes", {})
    live = [e for e in events if e.get("type") in REV]
    live.sort(key=lambda e: e.get("at", ""), reverse=True)

    out = ["# سجل الأدلة: ماذا غيّر المركز في ملفاته المنشورة", "",
           "كل تعديل يرصده المستودع على ملف منشور يُسجَّل هنا: متى، وفي أي إصدار، وماذا تغيّر بالضبط، والدليل.",
           "الدليل دائماً شيئان يمكن لأي شخص فتحهما: النسخة السابقة كما أرشفناها، والنسخة الجديدة من موقع المركز.", "",
           "**كيف تقرأ الصور:** الأحمر = قبل، الأخضر = بعد.", "",
           f"- تعديلات رُصدت مباشرة منذ 12 نوفمبر 2026: **{len(live)}**",
           f"- حالات موثّقة قبل بدء الرصد المباشر: **{len(cfg.get('history', []))}**",
           "- يُحدَّث هذا الملف تلقائياً مع كل فحص.", "",
           "## أولاً: تعديلات رُصدت مباشرة", ""]
    if not live:
        out.append("لا يوجد بعد.")
    for n, e in enumerate(live, start=1):
        dfile = (e.get("diff") or {}).get("file")
        d = _load(DATA / dfile, {}) if dfile else {}
        key = f"{e['id']}|{e.get('slot')}|v{(e.get('previous') or {}).get('v')}-v{e.get('version')}"
        note = notes.get(key, {})
        title = e.get("title_ar") or e.get("title_en")
        verdict = f" · **{note['verdict']}**" if note.get("verdict") else ""
        out += [f"### {n}. {title} ({SLOT.get(e.get('slot'), e.get('slot'))}){verdict}", "",
                f"- **النسخة السابقة:** v{(e.get('previous') or {}).get('v')} رُفعت {(e.get('previous') or {}).get('uploaded', '')[:16].replace('T', ' ')} (UTC)",
                f"- **النسخة الجديدة:** v{e.get('version')} رُفعت {(e.get('uploaded') or e.get('at', ''))[:16].replace('T', ' ')}، ورُصدت {e.get('at', '')[:16].replace('T', ' ')}"]
        if note.get("explain"):
            out.append(f"- **ماذا يعني:** {note['explain']}")
        v = d.get("visual") or {}
        if v.get("pages"):
            out += ["", "| الصفحة | النوع | قبل | بعد |", "|---|---|---|---|"]
            for p in v["pages"]:
                for c in p["changes"]:
                    if c["kind"] == "graphic":
                        out.append(f"| {p['page']} | {KIND['graphic']} | انظر الصورة | انظر الصورة |")
                    else:
                        out.append(f"| {p['page']} | {KIND.get(c['kind'], c['kind'])} | {_short(c.get('before'))} | {_short(c.get('after'))} |")
        elif d.get("tables"):
            out += ["", "| الموضع | البند | قبل | بعد |", "|---|---|---|---|"]
            for t in d["tables"]:
                for c in t["changes"][:30]:
                    out.append(f"| {t.get('table') or ''} {c.get('cell') or ''} | {_short(c.get('row'), 60)} | {_short(c.get('old'))} | {_short(c.get('new'))} |")
        else:
            out.append(f"- **ماذا تغيّر:** {(e.get('diff') or {}).get('summary_ar') or 'لم تتوفر مقارنة المحتوى.'}")
        prev = e.get("previous") or {}
        links = []
        if prev.get("archive_url") or prev.get("url"):
            links.append(f"[النسخة السابقة]({prev.get('archive_url') or prev.get('url')})")
        if e.get("url"):
            links.append(f"[النسخة الجديدة]({e['url']})")
        rep = (e.get("diff") or {}).get("report")
        if rep:
            links.append(f"[التقرير الكامل بالصور](data/{rep})")
        out += ["", "**الدليل:** " + " · ".join(links)]
        first = next((f for p in v.get("pages", []) for f in p.get("images", [])), None)
        if first:
            out += ["", f"<img src=\"data/diffs/img/{first}\" width=\"420\" alt=\"قبل وبعد\">"]
        out.append("")

    out += ["## ثانياً: حالات موثّقة قبل بدء الرصد المباشر", "",
            "قبل 12 نوفمبر 2026 لم نكن نحتفظ بالنسخ، فالدليل هو وقت الرفع المكتوب في اسم الملف (رقم في آخر الاسم) ومقارنة لقطتين للقائمة (20 سبتمبر و5 ديسمبر). نعرف أن الملف تغيّر ومتى، ولا نعرف ماذا تغيّر فيه.", ""]
    for n, h in enumerate(cfg.get("history", []), start=1):
        out += [f"### {n}. {h['title']} · **{h['verdict']}**", "", f"- **ماذا حدث:** {h['what']}", f"- **الدليل:** {h['evidence']}", ""]
    out += ["---", "", "المنهجية الكاملة في [README](README.md). التنبيهات تصل عبر Issues في هذا المستودع."]
    return "\n".join(out) + "\n"


def write() -> None:
    (ROOT / "EVIDENCE.md").write_text(build(), encoding="utf-8")


if __name__ == "__main__":
    write()
