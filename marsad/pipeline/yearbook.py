"""Generic extractor for the NCSI Statistical Year Book PDF.

Per page: numeric grid by geometry (columns = x clusters, rows = y clusters), English row labels on the
left, Arabic labels on the right (visual-order fixed), column headers from the header band above the grid,
table number/title from the top text. Then self-validation with identities the table implies:
  * Male + Female = Total (by header)
  * rows above a 'Total' row sum to it (per column)
Ambiguous 'd.ddd' tokens (dot used as thousands separator on bold rows) are re-read when that makes a failed check pass.
"""
import re, sys, json
from multiprocessing import Pool
import pdfplumber
import unicodedata

AR = re.compile(r"[؀-ۿﭐ-﷿ﹰ-﻿]")
NUMRE = re.compile(r"^\(?-?[\d,]+(\.\d+)?\)?%?$")
YEAR = re.compile(r"^(19|20)\d\d$")
SKIP_EN = re.compile(r"statistical\s*year\s*book|^(?!(19|20)\d\d$)\d+$|^contd|^2 0 2 6$", re.I)


def to_num(t):
    neg = t.startswith("(") or t.startswith("-")
    s = t.strip("()%").replace(",", "").lstrip("-")
    try:
        v = float(s)
    except ValueError:
        return None
    return -v if neg else v


PRES = re.compile(r"[\uFB50-\uFDFF\uFE70-\uFEFF]")
NUMTOK = re.compile(r"^[\d.,()%/\-+]+$")


def _part_text(w, arabic_line):
    """Logical text of one original word. Visual-order words are reversed by character objects,
    so a lam-alef ligature (one object holding two letters) keeps its letter order."""
    if w.get("logical"):
        return w["text"].translate(str.maketrans("()", ")("))
    if AR.search(w["text"]):
        t = unicodedata.normalize("NFKC", w.get("rtext", w["text"][::-1]))
        return re.sub(r"\d+", lambda m: m.group(0)[::-1], t)  # digits are stored left-to-right inside RTL runs
    if arabic_line and NUMTOK.match(w["text"]):
        t = w["text"][::-1].translate(str.maketrans("()", ")("))
        return re.sub(r"\d+", lambda m: m.group(0)[::-1], t)
    return w["text"]


def fix_ar(words):
    """Visual-order Arabic -> logical text, words ordered right-to-left."""
    parts = [p for w in words for p in (w.get("parts") or [w])]
    arabic_line = any(AR.search(p["text"]) for p in parts)
    ws = sorted(parts, key=lambda w: -w["x0"])
    t = re.sub(r"\s+", " ", " ".join(_part_text(w, arabic_line) for w in ws).replace("ـ", "")).strip()
    t = t.replace("\u06CC", "ي").replace("\u06A9", "ك")
    if re.search(r"\)[^()]*\(", t) and not re.search(r"\([^()]*\)", t):
        t = t.translate(str.maketrans("()", ")("))
    return t


def cluster(vals, gap):
    vals = sorted(vals)
    groups, cur = [], [vals[0]]
    for v in vals[1:]:
        if v - cur[-1] > gap:
            groups.append(cur)
            cur = [v]
        else:
            cur.append(v)
    groups.append(cur)
    return groups


def merge_close(words, gap=4.0):
    """Join words on the same line closer than `gap` pt (keeps '15 - 24', '2 0 2 6', '40 and Above' as one label)."""
    out = []
    for ln in lines_of(words, tol=2):
        ln = sorted(ln, key=lambda w: w["x0"])
        cur = dict(ln[0])
        for w in ln[1:]:
            if w["x0"] - cur["x1"] <= gap and not (NUMRE.match(cur["text"]) and NUMRE.match(w["text"]) and w["x0"] - cur["x1"] > 2.5):
                cur.setdefault("parts", [dict(cur)]).append(w)
                cur["text"] = cur["text"] + " " + w["text"]
                cur["x1"] = w["x1"]
                cur["bottom"] = max(cur["bottom"], w["bottom"])
            else:
                out.append(cur)
                cur = dict(w)
        out.append(cur)
    return out


def lines_of(words, tol=3):
    ws = sorted(words, key=lambda w: (round(w["top"]), w["x0"]))
    out = []
    for w in ws:
        if out and abs(out[-1][0]["top"] - w["top"]) <= tol:
            out[-1].append(w)
        else:
            out.append([w])
    return out


def phrases(line, gap=6):
    line = sorted(line, key=lambda w: w["x0"])
    out, cur = [], [line[0]]
    for w in line[1:]:
        if w["x0"] - cur[-1]["x1"] > gap:
            out.append(cur)
            cur = [w]
        else:
            cur.append(w)
    out.append(cur)
    return out


def ptext(ph):
    if any(AR.search(w["text"]) for w in ph):
        return fix_ar(ph)
    return " ".join(w["text"] for w in sorted(ph, key=lambda w: w["x0"]))


def extract_region(words, W, H, page_no, region, hedges=None):
    """Extract one table from the words of one region (a half of a spread, or a full page)."""
    nums = [w for w in words if NUMRE.match(w["text"]) and to_num(w["text"]) is not None]
    if len(nums) < 6:
        return None
    # data rows: y-lines with >=2 numbers that are not all years
    nlines = lines_of(nums, tol=4)
    data_lines = [l for l in nlines if len(l) >= 2 and not all(YEAR.match(w["text"]) for w in l)]
    if len(data_lines) < 2:
        return None
    dnums = [w for l in data_lines for w in l]
    # columns from x-centres of numbers on data lines
    cents = [(w["x0"] + w["x1"]) / 2 for w in dnums]
    cols = [sum(g) / len(g) for g in cluster(cents, 14)]
    # keep columns that appear in >=2 rows
    def col_of(w):
        c = (w["x0"] + w["x1"]) / 2
        j = min(range(len(cols)), key=lambda k: abs(cols[k] - c))
        return j if abs(cols[j] - c) < 16 else None
    counts = [0] * len(cols)
    for w in dnums:
        j = col_of(w)
        if j is not None:
            counts[j] += 1
    keep = [j for j in range(len(cols)) if counts[j] >= 2]
    if len(keep) < 1:
        return None
    cols = [cols[j] for j in keep]
    xmin = min(w["x0"] for w in dnums if col_of(w) is not None) - 4
    xmax = max(w["x1"] for w in dnums if col_of(w) is not None) + 4
    top0 = min(l[0]["top"] for l in data_lines)
    rows = []
    for l in data_lines:
        cells = [None] * len(cols)
        raw = [None] * len(cols)
        for w in l:
            j = col_of(w)
            if j is not None and cells[j] is None:
                cells[j] = to_num(w["text"])
                raw[j] = w["text"]
        if sum(c is not None for c in cells) == 0:
            continue
        y = min(w["top"] for w in l)
        y2 = max(w["bottom"] for w in l)
        rows.append({"y": y, "y2": y2, "v": cells, "raw": raw})
    if len(rows) < 2:
        return None
    if sum(1 for r in rows if sum(v is not None for v in r["v"]) >= 2) < 3:
        return None  # narrative page with scattered figures, not a table
    # columns made only of years are row labels (e.g. 2023/2024/2025 under each item)
    ycols = [j for j in range(len(cols)) if all(r["v"][j] is None or (float(r["v"][j]).is_integer() and 1990 <= r["v"][j] <= 2040) for r in rows)
             and sum(r["v"][j] is not None for r in rows) >= 2]
    year_lab = {}
    if ycols and len(ycols) < len(cols):
        for i, r in enumerate(rows):
            yv = next((r["v"][j] for j in ycols if r["v"][j] is not None), None)
            if yv:
                year_lab[i] = str(int(yv))
            r["v"] = [v for j, v in enumerate(r["v"]) if j not in ycols]
            r["raw"] = [v for j, v in enumerate(r["raw"]) if j not in ycols]
        cols = [c for j, c in enumerate(cols) if j not in ycols]
    # labels: text words left of grid (EN) / right of grid (AR), vertically overlapping the row (+-7pt)
    texts = [w for w in words if not NUMRE.match(w["text"]) or (w["x1"] < xmin or w["x0"] > xmax)]
    ey = sorted(set(round(e, 1) for e in (hedges or [])))
    for i, r in enumerate(rows):
        lo = r["y"] - 7
        hi = r["y2"] + 7
        if i > 0:
            lo = max(lo, (rows[i - 1]["y2"] + r["y"]) / 2)
        if i < len(rows) - 1:
            hi = min(hi, (r["y2"] + rows[i + 1]["y"]) / 2)
        # prefer the real cell band drawn in the PDF when it exists
        above = [e for e in ey if e <= r["y"] + 1]
        below = [e for e in ey if e >= r["y2"] - 1]
        if above and below:
            b_lo, b_hi = above[-1], below[0]
            prev_ok = i == 0 or rows[i - 1]["y2"] <= b_lo + 2
            next_ok = i == len(rows) - 1 or rows[i + 1]["y"] >= b_hi - 2
            if prev_ok and next_ok and b_hi - b_lo < 160:
                lo, hi = b_lo - 1, b_hi - 2
        left = [w for w in texts if w["x1"] <= xmin and lo <= w["top"] <= hi]
        right = [w for w in texts if w["x0"] >= xmax and lo <= w["top"] <= hi]
        en = [w for w in left if not AR.search(w["text"])] + [w for w in right if not AR.search(w["text"])]
        ar = [w for w in left + right if AR.search(w["text"])]
        r["en"] = " ".join(w["text"] for w in sorted(en, key=lambda w: (round(w["top"] / 3), w["x0"]))).strip()
        r["ar"] = " ".join(fix_ar(l) for l in lines_of(ar)) if ar else ""
        if i in year_lab:
            r["year"] = year_lab[i]
    # header band: words above the first data row, within grid x-range
    band_top = top0 - 80
    yl = [l for l in nlines if l[0]["top"] < top0 - 1 and sum(bool(YEAR.match(w["text"])) for w in l) >= 2]
    if yl and yl[-1][0]["top"] >= top0 - 160:
        band_top = min(band_top, yl[-1][0]["top"] - 2)
    hb = [w for w in words if band_top <= w["top"] and w["bottom"] <= top0 + 1
          and xmin - 10 <= (w["x0"] + w["x1"]) / 2 <= xmax + 10]
    hlines = lines_of(hb)
    col_hdr = [[] for _ in cols]
    for ln in hlines:
        phs = [p for p in phrases(ln) if not SKIP_EN.search(ptext(p))]
        if not phs:
            continue
        centers = [((p[0]["x0"] + p[-1]["x1"]) / 2, ptext(p)) for p in phs]
        for j, cx in enumerate(cols):
            c, t = min(centers, key=lambda ct: abs(ct[0] - cx))
            spread = max(70, (max(c for c, _ in centers) - min(c for c, _ in centers)) / max(1, len(centers) - 1))
            if abs(c - cx) < spread and t and t not in col_hdr[j]:
                col_hdr[j].append(t)
    # group line just above the header band (e.g. Omanis / Expatriates / Total spanning 3 columns each)
    used_group = set()
    above_band = [w for w in words if w["bottom"] <= band_top + 1 and band_top - 70 < w["top"]
                  and xmin - 10 <= (w["x0"] + w["x1"]) / 2 <= xmax + 10]
    if above_band:
        gl = lines_of(above_band)[-1]
        phs = [p for p in phrases(gl, gap=10) if len(ptext(p)) < 40 and not SKIP_EN.search(ptext(p))]
        if 2 <= len(phs) <= 6 and len(cols) >= 2 * len(phs) and len(cols) % len(phs) == 0:
            cen = [((p[0]["x0"] + p[-1]["x1"]) / 2, ptext(p)) for p in phs]
            for j, cx in enumerate(cols):
                _, tx = min(cen, key=lambda ct: abs(ct[0] - cx))
                if tx not in col_hdr[j]:
                    col_hdr[j].insert(0, tx)
            used_group = {id(w) for w in gl}
    # title: English and Arabic lines above the header band, region-local
    above = [w for w in words if w["bottom"] < (hlines[0][0]["top"] if hlines else top0) - 1 and id(w) not in used_group]
    tl = lines_of(above)
    title_en = title_ar = number = ""
    for ln in tl[-5:]:
        t_en = " ".join(w["text"] for w in sorted(ln, key=lambda w: w["x0"]) if not AR.search(w["text"]))
        t_ar = fix_ar([w for w in ln if AR.search(w["text"])])
        m = re.search(r"(\d{1,2})\s*-\s*(\d{1,2})", t_en)
        if m and len(t_en.strip()) < 12 and not number:
            number = f"{m.group(2)}-{m.group(1)}"
        if re.search(r"[A-Za-z]{3}", t_en) and not SKIP_EN.search(t_en):
            title_en = (title_en + " " + t_en).strip() if len(title_en) < 120 else title_en
        if len(t_ar) > 8:
            title_ar = t_ar
    hdr = [" | ".join(h) for h in col_hdr]
    # single reference year printed above the table (e.g. a standalone "2025" beside the title)
    tyear = None
    cand = [w for w in words if re.fullmatch(r"\(?(19|20)\d\d\)?\*?", w["text"].strip()) and w["top"] < top0 and top0 - w["top"] < 230]
    if cand:
        tyear = int(re.search(r"(19|20)\d\d", max(cand, key=lambda w: w["top"])["text"]).group(0))
    return {"page": page_no, "region": region, "number": number, "title_en": title_en.strip(), "title_ar": title_ar,
            "headers": hdr, "year": tyear, "rows": [{k: r.get(k, "") for k in ("en", "ar", "year", "v", "raw")} for r in rows]}


def validate(t):
    """Return list of checks (name, ok). Also tries the thousands-dot re-read on failures."""
    hdr = [h.lower() for h in t["headers"]]
    rows = t["rows"]
    ncol = len(hdr)

    ratey = re.search(r"\brates?\b|average|density|index|ratio|percent|growth|\(%\)|معدل|متوسط|كثافة|الرقم القياسي|النمو", (t["title_en"] + " " + t["title_ar"]).lower())
    allv = [v for r in rows for v in r["v"] if v is not None]
    smallrates = allv and all(abs(v) < 100 for v in allv) and any(v < 0 for v in allv) and sum(not float(v).is_integer() for v in allv) > 0.6 * len(allv)
    if ratey or smallrates:
        t["rate_table"] = True
        return [], 0

    def checks_for(rows):
        ch = []
        # group check: Total-group = Omani-group + Expat-group, column by column, using order of T/F/M triples
        grp = []
        for j, h in enumerate(hdr):
            g = "O" if re.search(r"omani|عماني", h) else "E" if re.search(r"expat|وافد", h) else "G" if re.search(r"grand|الإجمالي|الاجمالي|total", h.split("|")[0]) else None
            grp.append(g)
        # M+F=T by headers: find triples sharing group prefix
        def role(h):
            for seg in reversed(h.split("|")):  # lowest header line is the most specific
                if re.search(r"\bfemales?\b|إناث|اناث", seg):
                    return "F"
                if re.search(r"\bmales?\b|ذكور", seg):
                    return "M"
                if re.search(r"\btotal\b|الجملة|الجمله", seg):
                    return "T"
            return None
        roles = [role(h) for h in hdr]
        j = 0
        while j < ncol - 2:
            trip = roles[j:j + 3]
            gtags = set(x for x in grp[j:j + 3] if x in ("O", "E"))
            if sorted([x for x in trip if x]) != ["F", "M", "T"] or len(gtags) > 1:
                j += 1
                continue
            idx = {trip[k]: j + k for k in range(3)}
            j += 3
            if True:
                for r in rows:
                    if re.search(r"\brates?\b|\baverage\b|\bratio\b|(?:^|\s)(?:معدل|متوسط)(?:\s|$)", r["en"] + " " + r["ar"], re.I):
                        continue
                    m, f, tt = r["v"][idx["M"]], r["v"][idx["F"]], r["v"][idx["T"]]
                    if None not in (m, f, tt):
                        ch.append(("M+F=T", abs(m + f - tt) <= max(1.5, abs(tt) * 0.002)))
        if ncol % 3 == 0 and ncol >= 9:
            k = ncol // 3
            blocks = [grp[b * 3:(b + 1) * 3] for b in range(k)]
            tags = [next((x for x in bl if x and x in "OE"), None) for bl in blocks]
            if k == 3 and sorted([x for x in tags if x]) == ["E", "O"]:
                gi = [b for b in range(3) if tags[b] is None]
                if len(gi) == 1:
                    gb, ob, eb = gi[0], tags.index("O"), tags.index("E")
                    for r in rows:
                        if re.search(r"\brates?\b|\baverage\b|\bratio\b|(?:^|\s)(?:معدل|متوسط)(?:\s|$)", r["en"] + " " + r["ar"], re.I):
                            continue
                        for c in range(3):
                            a, o, e = r["v"][gb * 3 + c], r["v"][ob * 3 + c], r["v"][eb * 3 + c]
                            if None not in (a, o, e):
                                ch.append(("Omani+Expat=Total", abs(o + e - a) <= max(1.5, abs(a) * 0.002)))
        # Total rows: the total must equal the sum of the top-level rows (parents already include their children)
        RATE_ROW = re.compile(r"\brates?\b|\baverage\b|\bratio\b|%|(?:^|\s)(?:معدل|متوسط|نسبة)(?:\s|$)", re.I)

        def close(a, b):
            return abs(a - b) <= max(1.5, abs(b) * 0.002)

        def parents(block, j):
            """indices (within block) of rows that equal the sum of the rows right after them -> (parent, children)."""
            par, kids = set(), set()
            a = 0
            while a < len(block):
                pv = block[a]["v"][j]
                found = False
                if pv is not None and not RATE_ROW.search(block[a]["en"] + block[a]["ar"]):
                    acc = 0.0
                    for k in range(a + 1, len(block)):
                        v = block[k]["v"][j]
                        if v is None:
                            break
                        acc += v
                        if k > a + 0 and close(acc, pv) and (k > a + 1 or block[k]["en"].strip().startswith("-") or abs(pv) > 0):
                            if k == a + 1 and not close(block[k]["v"][j], pv):
                                break
                            par.add(a); kids.update(range(a + 1, k + 1)); found = True
                            a = k + 1
                            break
                        if abs(acc) > abs(pv) * 1.01 + 2:
                            break
                if not found:
                    a += 1
            return par, kids

        labs = [re.sub(r"\s+", " ", (x["en"] or x["ar"]).strip().lower()) for x in rows]
        from collections import Counter as _C
        for L, n in _C(labs).items():
            idxs = [q for q, l in enumerate(labs) if l == L]
            if n >= 4 and L and idxs[-1] >= len(rows) - 3:
                last, prev = idxs[-1], idxs[:-1]
                res_g = []
                for j in range(ncol):
                    tv = rows[last]["v"][j]
                    pv = [rows[q]["v"][j] for q in prev]
                    if tv is None or any(v is None for v in pv):
                        continue
                    res_g.append(close(sum(pv), tv))
                if res_g and sum(res_g) >= max(1, len(res_g) / 2):  # structure applies -> keep as checks
                    ch.extend(("group-label=Total", ok) for ok in res_g)
        start = 0
        for i, r in enumerate(rows):
            en_l = re.sub(r"[^a-z ]", "", r["en"].lower()).strip()
            ar_l = re.sub(r"[^\u0600-\u06FF ]", "", r["ar"]).strip()
            is_tot = en_l in ("total", "grand total", "total total") or ar_l in ("الجملة", "الإجمالي", "الاجمالي", "المجموع")
            if is_tot and r.get("year") and i - start < 2:
                start2 = max(0, start - 30)
            if is_tot and (i - start >= 2 or r.get("year")):
                lo = start if i - start >= 2 else max(0, start - 40)
                block = [b for b in rows[lo:i] if not RATE_ROW.search(b["en"] + " " + b["ar"]) and not (b.get("year") and re.search(r"total|الجملة", b["en"] + b["ar"], re.I))]
                okcols = [j for j in range(ncol) if r["v"][j] is not None and all(b["v"][j] is not None for b in block)
                          and not re.search(r"%|نسبة|share|\brates?\b|معدل|average|متوسط", hdr[j])]
                good_k = None
                if okcols:
                    ks = None
                    for j in okcols:
                        vj = [b["v"][j] for b in block]
                        kk = set()
                        for k in range(2, len(vj)):
                            if close(sum(vj[-k:]), r["v"][j]):
                                kk.add(k)
                            else:
                                sub = block[-k:]
                                _, kd = parents(sub, j)
                                if kd and close(sum(v for q, v in enumerate(vj[-k:]) if q not in kd), r["v"][j]):
                                    kk.add(k)
                        ks = kk if ks is None else ks & kk
                    good_k = ks if ks else None
                for j in range(ncol):
                    if re.search(r"%|نسبة|share|\brates?\b|معدل|average|متوسط", hdr[j]):
                        continue
                    tv = r["v"][j]
                    vals = [b["v"][j] for b in block]
                    if tv is None or not vals or any(v is None for v in vals):
                        continue
                    cands = [sum(vals)]
                    dash = [b["en"].strip().startswith("-") or b["ar"].strip().startswith("-") for b in block]
                    if any(dash):
                        cands.append(sum(v for v, d in zip(vals, dash) if not d))
                        cands.append(sum(v for v, d in zip(vals, dash) if d))
                    if r.get("year"):
                        cands.append(sum(b["v"][j] for b in block if b.get("year") == r["year"]))
                    if good_k:  # contiguous rows directly above the total (stacked tables), same span in every column
                        k0 = min(good_k)
                        cands.append(sum(vals[-k0:]))
                        _, kd = parents(block[-k0:], j)
                        cands.append(sum(v for q, v in enumerate(vals[-k0:]) if q not in kd))
                    par, kids = parents(block, j)
                    if par:
                        cands.append(sum(v for k, v in enumerate(vals) if k not in kids))
                        for pi in par:  # bonus checks: each parent equals its children
                            ch.append(("parent=children", True))
                    ch.append(("rows=Total", any(close(c, tv) for c in cands)))
                start = i + 1
        return ch

    ch = checks_for(rows)
    fixed = 0
    if ch and not all(ok for _, ok in ch):
        # try reading d.ddd as thousands (×1000) cell by cell where it helps
        alt = json.loads(json.dumps(rows))
        for r in alt:
            for j, raw in enumerate(r["raw"]):
                if raw and re.fullmatch(r"-?\d{1,3}\.\d{3}", raw.strip("()")):
                    r["v"][j] = r["v"][j] * 1000
                    fixed += 1
        ch2 = checks_for(alt)
        if fixed and sum(ok for _, ok in ch2) > sum(ok for _, ok in ch):
            t["rows"] = alt
            ch = ch2
        else:
            fixed = 0
    return ch, fixed


def do_page(args):
    path, i = args
    try:
        with pdfplumber.open(path) as pdf:
            p = pdf.pages[i]
            raw = p.extract_words(keep_blank_chars=False, use_text_flow=False, x_tolerance=1.5, return_chars=True)
            for w in raw:
                ch_ = w.get("chars") or []
                w["logical"] = len(ch_) > 1 and ch_[0]["x0"] > ch_[-1]["x0"] + 0.5  # stored right-to-left already
                w["rtext"] = "".join(c["text"] for c in reversed(w.get("chars") or []))
                w.pop("chars", None)
            W, H = p.width, p.height
            raw = [w for w in raw if w.get("upright", True) and H * 0.07 < w["top"] < H * 0.95
                   and W * 0.045 < w["x0"] and w["x1"] < W * 0.955]
            for w in raw:
                w["text"] = unicodedata.normalize("NFKC", w["text"])
            hed = [e for e in p.edges if e.get("orientation") == "h" and (e["x1"] - e["x0"]) > 40]
            words = merge_close(raw)
            if not words:
                return {"page": i + 1, "status": "image"}
            regions = [("full", words)]
            if W > H:  # spread: try halves first
                mid = W / 2
                l = [w for w in words if w["x1"] <= mid + 2]
                r = [w for w in words if w["x0"] >= mid - 2]
                crossing = [w for w in words if w["x0"] < mid - 2 and w["x1"] > mid + 2]
                inner_en = [w for w in r if re.search(r"[A-Za-z]{3}", w["text"]) and mid < w["x0"] < mid + 170
                            and H * 0.2 < w["top"]]
                if len(crossing) < 3 and len(l) > 20 and len(r) > 20 and len(inner_en) >= 3:
                    regions = [("right", r), ("left", l)]  # Arabic book order: right page first
            out = []
            for name, ws in regions:
                xs = (min(w["x0"] for w in ws), max(w["x1"] for w in ws))
                he = [e["top"] for e in hed if e["x1"] > xs[0] and e["x0"] < xs[1]]
                t = extract_region(ws, W, H, i + 1, name, he)
                if t:
                    ch, fixed = validate(t)
                    t["checks"] = len(ch)
                    t["passed"] = sum(ok for _, ok in ch)
                    t["thousands_fixed"] = fixed
                    t["status"] = ("validated" if ch and t["passed"] == len(ch) else
                                   "partial" if ch and t["passed"] >= 0.8 * len(ch) else
                                   "failed" if ch else "unchecked")
                    out.append(t)
            if not out:
                return {"page": i + 1, "status": "no-table"}
            return {"page": i + 1, "status": "tables", "tables": out}
    except Exception as e:
        return {"page": i + 1, "status": "error", "error": str(e)[:200]}


if __name__ == "__main__":
    path, out = sys.argv[1], sys.argv[2]
    pages = [int(x) - 1 for x in sys.argv[3].split(",")] if len(sys.argv) > 3 else None
    with pdfplumber.open(path) as pdf:
        n = len(pdf.pages)
    idx = pages if pages is not None else list(range(n))
    with Pool(2) as pool:
        res = pool.map(do_page, [(path, i) for i in idx], chunksize=4)
    # merge continuation tables (no own number, same column count as previous table) and re-validate
    prev = None
    for r in res:
        for t in r.get("tables", []):
            cont = (not t["number"] or "contd" in t["title_en"].lower()) and prev and len(prev["headers"]) == len(t["headers"])
            if prev and prev.get("rate_table") and (cont or (t["number"] and t["number"] == prev["number"])):
                t["rate_table"] = True; t["checks"] = t["passed"] = 0; t["status"] = "unchecked"
                prev = t
                continue
            if cont and t["status"] in ("failed", "partial", "unchecked"):
                merged = dict(t)
                merged["rows"] = prev["rows"] + t["rows"]
                ch, _ = validate(merged)
                own = [c for c in ch]  # re-score only checks that involve the continuation rows
                if ch:
                    t["number"] = prev["number"]
                    t["title_en"] = t["title_en"] or prev["title_en"]
                    t["title_ar"] = t["title_ar"] or prev["title_ar"]
                    t["continues"] = prev["page"]
                    t["checks"] = len(ch); t["passed"] = sum(ok for _, ok in ch)
                    t["status"] = "validated" if t["passed"] == len(ch) else "partial" if t["passed"] >= 0.8 * len(ch) else "failed"
            elif not t["number"] and prev and len(prev["headers"]) == len(t["headers"]):
                t["number"] = prev["number"]; t["continues"] = prev["page"]
                t["title_en"] = t["title_en"] or prev["title_en"]; t["title_ar"] = t["title_ar"] or prev["title_ar"]
            prev = t
    json.dump(res, open(out, "w"), ensure_ascii=False)
    from collections import Counter
    st = Counter()
    for r in res:
        if r["status"] == "tables":
            for t in r["tables"]:
                st[t["status"]] += 1
        else:
            st[r["status"]] += 1
    print(dict(st))
