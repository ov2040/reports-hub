"""Page-by-page visual comparison of two versions of the same PDF.

What it adds to diff.py (which reads table rows):
  * every page is rendered and compared pixel by pixel, so nothing that changed on a page is missed,
    including chart labels, headline boxes and pictures that the table reader cannot see;
  * the words of each changed page are matched in order, giving the exact text before and after;
  * for each changed spot it writes a before/after picture, with the changed words boxed
    (red = before, green = after, orange = a drawing or picture that changed without text).

A table that only moved up or down the page is not reported: its words are unchanged and its
pixels match after a small vertical shift.

Usage inside the collector:  visual.compare(old_bytes, new_bytes, out_dir, stem, ("v1 · 19 Nov", "v2 · 30 Nov"))
Usage by hand:               python collector/visual.py old.pdf new.pdf --out data/diffs/img --stem test
"""
from __future__ import annotations

import difflib
import re
from pathlib import Path

DIGIT = re.compile(r"\d")
PERIOD = re.compile(r"^\(?(Q[1-4]|H[12]|(19|20)\d\d|(19|20)\d\dQ[1-4]|Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec|January|February|March|April|June|July|August|September|October|November|December)\)?[.,:]?$", re.I)


def _kind(before: str, after: str) -> str:
    toks = (before + " " + after).split()
    if toks and all(PERIOD.match(t) for t in toks):
        return "period"
    if any(DIGIT.search(t) and not PERIOD.match(t) for t in toks):
        return "number"
    return "text"
MAX_PAGES = 800
SCAN_DPI = 40          # quick scan of every page
SHOT_DPI = 110         # pictures of changed spots (kept light: about 10-30 KB each)
NOISE_PX = 25          # changed pixels below this on a page are ignored (anti-aliasing)
MERGE_PT = 28          # changed spots closer than this (points) are shown in one picture
MARGIN_PT = 22
MAX_SHOTS = 6          # pictures per comparison; the table of changes lists everything
MAX_W = 1000           # picture width cap in pixels


def _gray(page, dpi):
    import numpy as np
    pm = page.get_pixmap(dpi=dpi, colorspace="gray")
    return np.frombuffer(pm.samples, np.uint8).reshape(pm.h, pm.w).astype(np.int16)


def _regions(mask, scale):
    """Connected groups of changed pixels on a coarse grid -> list of rects in PDF points."""
    import numpy as np
    cell = 6
    h, w = mask.shape
    gh, gw = (h + cell - 1) // cell, (w + cell - 1) // cell
    grid = np.zeros((gh, gw), bool)
    ys, xs = np.nonzero(mask)
    grid[ys // cell, xs // cell] = True
    seen = np.zeros_like(grid)
    out = []
    for y0, x0 in zip(*np.nonzero(grid)):
        if seen[y0, x0]:
            continue
        stack, cells = [(y0, x0)], []
        seen[y0, x0] = True
        while stack:
            y, x = stack.pop()
            cells.append((y, x))
            for dy in (-2, -1, 0, 1, 2):
                for dx in (-2, -1, 0, 1, 2):
                    yy, xx = y + dy, x + dx
                    if 0 <= yy < gh and 0 <= xx < gw and grid[yy, xx] and not seen[yy, xx]:
                        seen[yy, xx] = True
                        stack.append((yy, xx))
        cy = [c[0] for c in cells]
        cx = [c[1] for c in cells]
        out.append([min(cx) * cell / scale, min(cy) * cell / scale, (max(cx) + 1) * cell / scale, (max(cy) + 1) * cell / scale])
    return out


def _shift_only(a, b, r, scale):
    """True when the region's pixels match after moving up to ~14 pt vertically (layout shift)."""
    import numpy as np
    x0, y0, x1, y1 = (int(v * scale) for v in r)
    pad = int(14 * scale)
    h = a.shape[0]
    ca = a[max(0, y0):min(h, y1), x0:x1]
    if ca.size == 0:
        return True
    best = None
    for s in range(-pad, pad + 1):
        ys, ye = y0 + s, y1 + s
        if ys < 0 or ye > b.shape[0]:
            continue
        cb = b[ys:ye, x0:x1]
        if cb.shape != ca.shape:
            continue
        v = int((np.abs(ca - cb) > 40).sum())
        best = v if best is None else min(best, v)
    return best is not None and best <= max(NOISE_PX, ca.size // 400)


def _inter(a, b, pad=0):
    return not (a[2] + pad < b[0] or b[2] + pad < a[0] or a[3] + pad < b[1] or b[3] + pad < a[1])


def _union(a, b):
    return [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]


def _all(boxes):
    if not boxes:
        return None
    b = list(boxes[0])
    for x in boxes[1:]:
        b = _union(b, x)
    return b


def _merge(boxes):
    boxes = [list(b) for b in boxes]
    changed = True
    while changed:
        changed = False
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                if _inter(boxes[i], boxes[j], MERGE_PT):
                    boxes[i] = _union(boxes[i], boxes.pop(j))
                    changed = True
                    break
            if changed:
                break
    return sorted(boxes, key=lambda b: (b[1], b[0]))


def _line_text(words, idx):
    """Full text of the lines that hold the given word indexes (for context)."""
    keys = {(words[i][5], words[i][6]) for i in idx}
    return " ".join(w[4] for w in words if (w[5], w[6]) in keys)


def _font(size):
    from PIL import ImageFont
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    try:
        return ImageFont.load_default(size)
    except TypeError:
        return ImageFont.load_default()


def _shot(pa, pb, box, marks_a, marks_b, graphics, labels, path):
    """Picture of one changed spot: before and after, changed words boxed."""
    import pymupdf
    from PIL import Image, ImageDraw
    k = SHOT_DPI / 72
    W = max(pa.rect.width, pb.rect.width)
    H = max(pa.rect.height, pb.rect.height)
    clip = pymupdf.Rect(max(0, box[0] - MARGIN_PT), max(0, box[1] - MARGIN_PT), min(W, box[2] + MARGIN_PT), min(H, box[3] + MARGIN_PT))
    imgs = []
    for page, marks, col in ((pa, marks_a, (200, 40, 40)), (pb, marks_b, (25, 135, 60))):
        pm = page.get_pixmap(dpi=SHOT_DPI, clip=clip)
        im = Image.frombytes("RGB", (pm.w, pm.h), pm.samples)
        d = ImageDraw.Draw(im)
        for m in marks:
            if _inter(m, [clip.x0, clip.y0, clip.x1, clip.y1]):
                d.rectangle([(m[0] - clip.x0) * k - 3, (m[1] - clip.y0) * k - 3, (m[2] - clip.x0) * k + 3, (m[3] - clip.y0) * k + 3], outline=col, width=3)
        for g in graphics:
            if _inter(g, [clip.x0, clip.y0, clip.x1, clip.y1]):
                d.rectangle([(g[0] - clip.x0) * k - 2, (g[1] - clip.y0) * k - 2, (g[2] - clip.x0) * k + 2, (g[3] - clip.y0) * k + 2], outline=(230, 140, 0), width=3)
        imgs.append(im)
    font = _font(22)
    bar = 40
    gap = 14
    stacked = clip.width > 300  # wide spots: before above after (reads well on a phone)
    if stacked:
        w = max(i.width for i in imgs)
        h = sum(i.height for i in imgs) + 2 * bar + gap
    else:
        w = sum(i.width for i in imgs) + gap
        h = max(i.height for i in imgs) + bar
    out = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(out)
    heads = [(f"BEFORE  {labels[0]}", (200, 40, 40)), (f"AFTER  {labels[1]}", (25, 135, 60))]
    if stacked:
        y = 0
        for im, (t, c) in zip(imgs, heads):
            d.rectangle([0, y, w, y + bar - 4], fill=c)
            d.text((10, y + 7), t, fill="white", font=font)
            out.paste(im, (0, y + bar))
            y += bar + im.height + gap
    else:
        x = 0
        for im, (t, c) in zip(imgs, heads):
            d.rectangle([x, 0, x + im.width, bar - 4], fill=c)
            d.text((x + 10, 7), t, fill="white", font=font)
            out.paste(im, (x, bar))
            x += im.width + gap
    path.parent.mkdir(parents=True, exist_ok=True)
    if out.width > MAX_W:
        out = out.resize((MAX_W, round(out.height * MAX_W / out.width)), Image.LANCZOS)
    out = out.convert("P", palette=Image.ADAPTIVE, colors=48)
    out.save(path, optimize=True)


def compare(old: bytes, new: bytes, out_dir: Path, stem: str, labels=("old", "new")) -> dict:
    import numpy as np
    import pymupdf

    da, db = pymupdf.open(stream=old, filetype="pdf"), pymupdf.open(stream=new, filetype="pdf")
    n = min(len(da), len(db), MAX_PAGES)
    scale = SCAN_DPI / 72
    pages, shots = [], 0
    for i in range(n):
        pa, pb = da[i], db[i]
        wa, wb = pa.get_text("words"), pb.get_text("words")
        ta, tb = [w[4] for w in wa], [w[4] for w in wb]
        ops = [o for o in difflib.SequenceMatcher(None, ta, tb, autojunk=False).get_opcodes() if o[0] != "equal"]
        ga, gb = _gray(pa, SCAN_DPI), _gray(pb, SCAN_DPI)
        if ga.shape == gb.shape:
            mask = np.abs(ga - gb) > 40
            px = int(mask.sum())
        else:
            mask, px = None, -1
        if not ops and 0 <= px < NOISE_PX:
            continue

        changes, marks_a, marks_b = [], [], []
        for tag, i1, i2, j1, j2 in ops:
            before, after = " ".join(ta[i1:i2]), " ".join(tb[j1:j2])
            ba = [list(w[:4]) for w in wa[i1:i2]]
            bb = [list(w[:4]) for w in wb[j1:j2]]
            marks_a += ba
            marks_b += bb
            ctx_a = _line_text(wa, range(i1, i2)) if i2 > i1 else ""
            ctx_b = _line_text(wb, range(j1, j2)) if j2 > j1 else ""
            kind = _kind(before, after)
            changes.append({"kind": kind, "op": tag, "before": before or None, "after": after or None,
                            "line_before": ctx_a or None, "line_after": ctx_b or None,
                            "box": _all(ba + bb)})

        graphics = []
        if mask is not None and px >= NOISE_PX:
            for r in _regions(mask, scale):
                if any(_inter(r, m, 6) for m in marks_a + marks_b):
                    graphics.append(r)  # around changed words: shown with them
                    continue
                inside = [w for w in wa + wb if _inter(r, list(w[:4]))]
                if inside:
                    continue  # same words, only moved or re-wrapped: not a content change
                if _shift_only(ga, gb, r, scale):
                    continue
                graphics.append(r)
                if not inside:
                    changes.append({"kind": "graphic", "op": "replace", "before": None, "after": None, "box": r})
        if not changes:
            continue
        # a drawing region that holds changed words is a changed chart or box, not a separate change
        pure_graphics = [g for g in graphics if not any(_inter(g, m, 6) for m in marks_a + marks_b)]
        spots = _merge([c["box"] for c in changes if c.get("box")] + graphics)
        files = []
        for k, box in enumerate(spots, start=1):
            if shots >= MAX_SHOTS:
                break
            name = f"{stem}_p{i + 1}_{k}.png"
            _shot(pa, pb, box, marks_a, marks_b, pure_graphics, labels, out_dir / name)
            files.append(name)
            shots += 1
        kinds = sorted({c["kind"] for c in changes})
        pages.append({"page": i + 1, "kinds": kinds, "changes": changes, "images": files,
                      "summary_ar": _page_summary(i + 1, changes)})
    res = {"pages_old": len(da), "pages_new": len(db), "changed_pages": [p["page"] for p in pages], "pages": pages}
    if len(da) != len(db):
        res["page_count_changed"] = True
    res["summary_ar"] = _summary(res)
    return res


AR_KIND = {"number": "أرقام", "period": "تسمية فترة", "text": "نص", "graphic": "رسم أو صورة"}


def _page_summary(page, changes):
    parts = []
    for k in ("number", "period", "text", "graphic"):
        m = [c for c in changes if c["kind"] == k]
        if m:
            parts.append(f"{AR_KIND[k]} ({len(m)})")
    return f"صفحة {page}: تغيّر " + "، ".join(parts) if parts else f"صفحة {page}"


def _summary(res):
    if not res["pages"]:
        s = "المقارنة صفحةً صفحة: لا فرق ظاهر في أي صفحة."
    else:
        s = f"المقارنة صفحةً صفحة: تغيّرت {len(res['pages'])} صفحة ({'، '.join(map(str, res['changed_pages'][:15]))})."
    if res.get("page_count_changed"):
        s += f" عدد الصفحات تغيّر من {res['pages_old']} إلى {res['pages_new']}."
    return s


def report_md(d: dict, img_prefix: str = "img/") -> str:
    """Arabic Markdown report: one section per changed page, exact before/after and pictures."""
    v = d.get("visual") or {}
    t = d.get("title_ar") or d.get("title_en") or d.get("id")
    lines = [f"# ماذا تغيّر: {t}", "",
             f"- **النسختان:** v{d.get('from_v')} ← v{d.get('to_v')} (الملف: {d.get('slot')})",
             f"- **رُصد التعديل:** {d.get('at', '')}",
             f"- **قبل:** {d.get('old_url', '')}",
             f"- **بعد:** {d.get('new_url', '')}",
             f"- **الخلاصة:** {d.get('summary_ar') or v.get('summary_ar', '')}", ""]
    if v.get("page_count_changed"):
        lines += [f"> عدد الصفحات تغيّر من {v['pages_old']} إلى {v['pages_new']}: قد تكون صفحات أُضيفت أو حُذفت؛ راجع الملفين.", ""]
    for p in v.get("pages", []):
        lines += [f"## صفحة {p['page']}", "", "| النوع | قبل | بعد |", "|---|---|---|"]
        for c in p["changes"]:
            if c["kind"] == "graphic":
                lines.append("| رسم أو صورة | (انظر الصورة) | (انظر الصورة) |")
            else:
                b = (c.get("before") or "—").replace("|", "/")
                a = (c.get("after") or "—").replace("|", "/")
                lines.append(f"| {AR_KIND[c['kind']]} | {b} | {a} |")
        lines.append("")
        for c in p["changes"]:
            if c["kind"] != "graphic" and c.get("line_before") and c.get("line_after") and c["line_before"] != (c.get("before") or ""):
                lines += [f"- السطر قبل: `{c['line_before'][:300]}`", f"- السطر بعد: `{c['line_after'][:300]}`"]
        lines.append("")
        for f in p["images"]:
            lines += [f"![صفحة {p['page']}]({img_prefix}{f})", ""]
    if not v.get("pages"):
        lines.append("لا فرق ظاهر في صفحات الملف.")
    lines += ["", "الأحمر = قبل، الأخضر = بعد، البرتقالي = رسم أو صورة تغيّرت دون نص."]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    import argparse
    import json
    ap = argparse.ArgumentParser()
    ap.add_argument("old")
    ap.add_argument("new")
    ap.add_argument("--out", default="data/diffs/img")
    ap.add_argument("--stem", default="manual")
    ap.add_argument("--labels", nargs=2, default=["old", "new"])
    a = ap.parse_args()
    r = compare(Path(a.old).read_bytes(), Path(a.new).read_bytes(), Path(a.out), a.stem, tuple(a.labels))
    print(json.dumps(r, ensure_ascii=False, indent=1))
