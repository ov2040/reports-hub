"""Group extracted cells (site/marsad/data.json) into indicators for the code-only search page.

Indicator = one item row of one table (table + section + item). Each indicator keeps its cells as
(period, breakdown, value, location). Output: site/marsad/catalog.json
"""
import json, os, re, collections

D = json.load(open("site/marsad/data.json"))
M = D["meta"]
C = {c: i for i, c in enumerate(M["cols"])}
TB = {t["id"]: t for t in M["tables"]}
MON = ["", "يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]
NAT = {"Omani": "عمانيون", "Expatriate": "وافدون"}
SEX = {"F": "إناث", "M": "ذكور"}
KIND = {"change_pct": "نسبة التغير %", "weight": "الوزن", "share_pct": "نسبة المساهمة %"}
AR = re.compile(r"[؀-ۿ]")


def unit_ar(u, kind):
    if kind and kind != "value":
        return "%"
    u = str(u or "")
    if re.search(r"rate|معدل|%", u, re.I):
        return "%"
    if re.search(r"mn\.? ?r\.?o|مليون", u, re.I):
        return "مليون ر.ع"
    if re.search(r"r\.?o\.? ?\(000\)|\(000\) ?r\.?o", u, re.I):
        return "ألف ر.ع"
    if re.search(r"^\s*(no\.?|عدد)\s*$", u, re.I):
        return "عدد"
    return u.strip()


def rest_label(h):
    """What a column header says beyond period / nationality / sex / unit (e.g. a governorate or a sub-sector)."""
    h = str(h or "").replace("اال", "الا").replace("األ", "الأ").replace("اإل", "الإ")
    segs = [x.strip() for x in h.split("|") if x.strip()]
    keep = []
    for s in segs:
        t = re.sub(r"(19|20)\d\d|[¹²³⁽⁾()*]", "", s).strip()
        t = re.sub(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*\b|q\d|qr\.?\s*\d", "", t, flags=re.I)
        for w in list(MON[1:]) + ["الربع الأول", "الربع الثاني", "الربع الثالث", "الربع الرابع", "الربع"]:
            t = t.replace(w, "")
        if re.fullmatch(r"\s*((grand\s+)?total|الجملة|الإجمالي|الاجمالي|omanis?|expatriates?|عمانيو?ن?|وافدو?ن?|ال?عمانيين|ال?وافدين|males?|females?|ذكور|إناث|no\.?|عدد|rate\.?|%|mn\.?\s*r\.?o\.?|مليون ريال عماني|-|–)\s*", t, re.I):
            continue
        if AR.search(t):
            t = " ".join(w for w in t.split() if AR.search(w) or re.fullmatch(r"[\d.]+", w))
            if re.fullmatch(r"\s*(الجملة|الإجمالي|الاجمالي|ال?عمانيين|ال?وافدين|عمانيون|وافدون|ذكور|إناث)\s*", t):
                continue
        t = re.sub(r"\s+", " ", t).strip(" -–:")
        if len(t) < 2 or t in keep:
            continue
        keep.append(t)
    ar = [k for k in keep if AR.search(k)]
    out = ar or keep
    return " – ".join(out[-2:])[:60]


def short_hdr(h):
    h = str(h or "").replace("اال", "الا").replace("األ", "الأ").replace("اإل", "الإ")
    segs = [x.strip() for x in h.split("|") if x.strip() and not re.fullmatch(r"\s*(no\.?|عدد)\s*", x.strip(), re.I)]
    ar = [x for x in segs if AR.search(x)]
    use = ar if ar else segs
    out = []
    for x in use:
        x = " ".join(w for w in x.split() if AR.search(w) or re.fullmatch(r"[\d.%()/-]+", w)) if AR.search(x) else x
        if x and x not in out:
            out.append(x)
    return " / ".join(out[-3:])[:70]


def period_of(r):
    y, m, q, cum = r[C["year"]], r[C["month"]], r[C["quarter"]], r[C["cumulative"]]
    if not y:
        return None, ""
    if m and cum:
        return y * 100 + m + 0.5, f"يناير–{MON[m]} {y}"
    if m:
        return y * 100 + m, f"{MON[m]} {y}"
    if q:
        return y * 100 + q * 3, f"الربع {q} {y}"
    return y * 100 + 99, str(y)


def fix_range(x):
    return re.sub(r"(?<![\d.])(\d{1,3})\s*-\s*(\d{1,3})(?![\d.])",
                  lambda m: f"{m.group(2)} - {m.group(1)}" if int(m.group(1)) > int(m.group(2)) else m.group(0), x)


NOISE = re.compile(r"base year|سنة (ال)?[اأ]ساس|^اللون$|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\b|^id$|colou?r|^\(?\w{3}\s*-\s*\w{3}\)?$|^[\d\s()/.-]+$", re.I)


def sec_disp(idxs, sec):
    r = D["rows"][idxs[0]]
    ar = (r[C["section_ar"]] or "").strip()
    cand = ar if ar and not NOISE.search(ar) else (sec or "")
    return "" if not cand or NOISE.search(cand) else cand[:60]


YB = json.load(open("marsad/yearbook.json", encoding="utf-8")) if os.path.exists("marsad/yearbook.json") else None
groups = collections.OrderedDict()
for i, r in enumerate(D["rows"]):
    if YB and str(r[0]).startswith("YB"):
        continue  # الكتاب السنوي من قارئه الجديد (yearbook_grid + yearbook_inds)
    name_ar = fix_range((r[C["item_ar"]] or "").strip())
    name_en = fix_range((r[C["item_en"]] or "").strip())
    name = name_ar or name_en
    if len(name) < 2 or name.replace(" ", "").replace(".", "").isdigit():
        continue
    key = (r[0], r[C["section_en"]] or r[C["section_ar"]], name, name_en)
    groups.setdefault(key, []).append(i)

inds = []
review_pages = collections.Counter()
for (tid, sec, name, name_en), idxs in groups.items():
    t = TB.get(tid, {})
    src = "yb" if tid.startswith("YB") else "bul"
    cells = []
    units = collections.Counter()
    verify = None
    for i in idxs:
        r = D["rows"][i]
        pk, plab = period_of(r)
        bd = [NAT.get(r[C["nationality"]], ""), SEX.get(r[C["sex"]], ""), KIND.get(r[C["kind"]], "")]
        rl = rest_label(r[C["header"]])
        if rl:
            bd.insert(0, rl)
        if not pk:
            rl2 = rest_label(r[C["header"]]) or re.sub(r"\s+", " ", str(r[C["header"]]))[-40:]
            plab = "—"
            bd = [rl2] + bd[1:] if rl else [rl2] + bd
        b = " · ".join(x for x in bd if x) or "الجملة"
        if (r[C["kind"]] or "value") == "value":  # أعمدة نسبة التغير والأوزان لا تحدد وحدة المؤشر
            units[unit_ar(r[C["unit"]], None)] += 1
        verify = r[C["verify"]]
        cells.append([pk or 0, plab, b, r[C["value"]], r[C["cell"]], short_hdr(r[C["header"]])])
    unit = units.most_common(1)[0][0] if units else ""
    yrs = sorted({c[0] // 100 for c in cells if c[0]})
    inds.append({
        "id": len(inds), "src": src, "table": tid, "tnum": "" if re.fullmatch(r"YB p\d+", tid) else tid.replace("YB ", ""),
        "tar": t.get("ar", ""), "ten": t.get("en", ""), "sec": sec_disp(idxs, sec), "name": name, "en": name_en if name_en != name else "",
        "unit": unit, "verify": verify, "note": t.get("note", ""), "years": [yrs[0], yrs[-1]] if yrs else [],
        "dated": bool(yrs), "clean": bool(yrs) and max(collections.Counter((c[1], c[2]) for c in cells).values()) == 1,
        "cells": cells,
    })

NOTES = {str(t.get("pages", [""])[0]): t["note"] for t in M["tables"] if t.get("note") and "خريطة خاصة" not in t["note"]} if YB else {}
if YB:
    for t in M["tables"]:
        if "خريطة خاصة" in (t.get("note") or ""): t["note"] = ""  # قُرئ بالقارئ الجديد
for x in YB["inds"] if YB else []:
    cells = x["cells"]
    yrs = sorted({int(c[0]) // 100 for c in cells if c[0]})
    inds.append({**x, "id": len(inds), "note": NOTES.get(cells[0][4].split()[1], ""), "years": [yrs[0], yrs[-1]] if yrs else [], "dated": bool(yrs),
                 "clean": bool(yrs) and max(collections.Counter((c[1], c[2]) for c in cells).values()) == 1})

# related: same normalized name in another table
def nk(s):
    s = re.sub(r"[ً-ْـ]", "", s.lower())
    s = re.sub(r"[أإآ]", "ا", s).replace("ى", "ي").replace("ة", "ه")
    s = re.sub(r"^(- |ال)", "", s.strip())
    return re.sub(r"\s+", " ", s)

byname = collections.defaultdict(list)
for ind in inds:
    byname[nk(ind["name"])].append(ind["id"])
for ind in inds:
    ind["rel"] = [j for j in byname[nk(ind["name"])] if j != ind["id"]][:8]

for (tid, sec, name, _), idxs in []:
    pass
no_name_pages = collections.Counter()
for r in D["rows"]:
    n = (r[C["item_ar"]] or r[C["item_en"]] or "").strip()
    if len(n) < 2 or n.replace(" ", "").replace(".", "").isdigit():
        no_name_pages[r[C["cell"]]] += 1

out = {"built": M.get("built"), "links": M["links"], "yb": {**M["yb"], **(YB["stats"] if YB else {})}, "revisions": M["revisions"],
       "tables": [{k: t.get(k) for k in ("id", "ar", "en", "source", "note", "pages", "status")} for t in M["tables"]],
       "review": sorted(no_name_pages, key=lambda p: int(re.sub(r"\D", "", p) or 0)) if no_name_pages and not YB else sorted({f"page {x[0]}" for x in YB["lost"]}, key=lambda p: int(p.split()[1])) if YB else [],
       "stats": {"cells": sum(len(i["cells"]) for i in inds), "indicators": len(inds), "dated": sum(i["dated"] for i in inds), "clean": sum(i["clean"] for i in inds),
                 "yb": sum(i["src"] == "yb" for i in inds), "bul": sum(i["src"] == "bul" for i in inds)},
       "inds": inds}
json.dump(out, open("site/marsad/catalog.json", "w"), ensure_ascii=False, separators=(",", ":"))
print(out["stats"], "review pages", len(out["review"]))
