"""Extract every table of an NCSI Monthly Statistical Bulletin Excel file into long-format records.

Each record = one number with: table, section, item (EN/AR), column header path,
parsed period (year / month / quarter), sex, measure kind, unit, and the exact cell it came from.
"""
import re, sys, json
import openpyxl
from openpyxl.utils import get_column_letter

MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
AR_MONTHS = {
    "يناير": 1, "فبراير": 2, "مارس": 3, "أبريل": 4, "ابريل": 4, "مايو": 5, "يونيو": 6,
    "يوليو": 7, "أغسطس": 8, "اغسطس": 8, "سبتمبر": 9, "أكتوبر": 10, "اكتوبر": 10,
    "نوفمبر": 11, "ديسمبر": 12,
}
AR = re.compile(r"[؀-ۿ]")


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def clean(s):
    return re.sub(r"\s+", " ", str(s).replace("\n", " ")).strip()


def grid_with_merges(ws):
    """Values grid where merged ranges are filled with their top-left value (header use only)."""
    maxr, maxc = ws.max_row, ws.max_column
    g = [[ws.cell(r, c).value for c in range(1, maxc + 1)] for r in range(1, maxr + 1)]
    filled = [row[:] for row in g]
    for mr in ws.merged_cells.ranges:
        v = g[mr.min_row - 1][mr.min_col - 1]
        for r in range(mr.min_row, mr.max_row + 1):
            for c in range(mr.min_col, mr.max_col + 1):
                if r <= maxr and c <= maxc:
                    filled[r - 1][c - 1] = v
    return g, filled


def parse_header(h):
    """Turn a header path like 'Oct أكتوبر 2026 Total الجملة' into structured fields."""
    low = h.lower()
    out = {}
    hy = re.sub(r"(base year|سنة الا?أ?ساس)\s*\d{4}", "", h, flags=re.I)
    yrs = re.findall(r"(?<!\d)(20\d\d|19\d\d)(?!\d)", hy)
    kind = "value"
    if re.search(r"change|التغير|التغيـر|%|/ *\d\d|\(\d\d */ *\d\d\)", low):
        kind = "change_pct"
    if "weight" in low or "الأوزان" in h:
        kind = "weight"
    if "share" in low or "نسبة المساهمة" in h:
        kind = "share_pct"
    out["kind"] = kind
    if yrs and kind == "value":
        out["year"] = int(yrs[-1])
    m = None
    for k, n in MONTHS.items():
        if re.search(r"\b" + k, low):
            m = n
    for k, n in AR_MONTHS.items():
        if k in h:
            m = m or n
    if m and kind == "value":
        out["month"] = m
    q = re.search(r"(?:qr|q|quarter)\.?\s*([1-4])", low) or re.search(r"الربع ال(أول|ثاني|ثالث|رابع)", h)
    if q and kind == "value":
        qq = q.group(1)
        out["quarter"] = {"أول": 1, "ثاني": 2, "ثالث": 3, "رابع": 4}.get(qq, None) or int(qq)
    if re.search(r"jan *- *(\w+)|يناير *- *", h, re.I) and kind == "value":
        out["cumulative"] = True
    if re.search(r"end of|نهاية", h, re.I):
        out["cumulative"] = True
    segs = [x for x in h.split("|") if x.strip()] or [h]
    for seg in reversed(segs):  # lowest header line is the most specific
        if re.search(r"\bomanis?\b(?!\s*rial)|(?<!ريال )عماني(?!\s*ريال)", seg, re.I) and not re.search(r"ريال\s*عماني|rial", seg, re.I):
            out["nationality"] = "Omani"; break
        if re.search(r"expatriates?|وافد", seg, re.I):
            out["nationality"] = "Expatriate"; break
    for seg in reversed(segs):
        if re.search(r"\bfemales?\b|إناث", seg, re.I):
            out["sex"] = "F"; break
        if re.search(r"\bmales?\b|ذكور", seg, re.I):
            out["sex"] = "M"; break
        if re.search(r"\btotal\b|الجملة", seg, re.I):
            out["sex"] = "T"; break
    return out


MONTHISH = re.compile(r"^\(?\s*(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*\.?\s*(/\s*\w+)?\)?$|^\(?\d{2}\s*/\s*\d{2}\)?$|^(يناير|فبراير|مارس|أبريل|مايو|يونيو|يوليو|أغسطس|سبتمبر|أكتوبر|نوفمبر|ديسمبر)(/\S+)?$", re.I)


def extract_sheet(ws, source):
    g, f = grid_with_merges(ws)
    nr, nc = len(g), len(g[0]) if g else 0
    # title: first two text rows
    texts = []
    for r in range(min(6, nr)):
        for c in range(nc):
            v = g[r][c]
            if isinstance(v, str) and len(v.strip()) > 3:
                texts.append(clean(v))
                break
    title_ar = next((t for t in texts if AR.search(t)), "")
    title_en = next((t for t in texts if not AR.search(t)), "")
    # data rows: rows with >=1 numeric cell AND a text label
    def row_label(r):
        en = ar = None
        for c in range(nc):
            v = g[r][c]
            if isinstance(v, str) and v.strip():
                if AR.search(v):
                    ar = clean(v)
                elif en is None and not re.fullmatch(r"[\d\s.\-/()%]+", v.strip()):
                    en = clean(v)
        return en, ar

    first_data = None
    for r in range(nr):
        nums = [c for c in range(nc) if is_num(g[r][c])
                and not (float(g[r][c]).is_integer() and 1990 <= g[r][c] <= 2040)]
        en, ar = row_label(r)
        if en and re.fullmatch(r"(item|البيان|group items?|المجموعة.*)", en.strip(), re.I):
            continue
        if len(nums) >= 1 and (en or ar):
            # skip unit rows like "No." with numbers? numbers on unit rows are rare
            first_data = r
            break
    if first_data is None:
        return [], {"title_en": title_en, "title_ar": title_ar, "note": "no data rows"}
    # numeric columns
    num_cols = sorted({c for r in range(first_data, nr) for c in range(nc) if is_num(g[r][c])})
    # header path per column from title rows (after first 2 text rows) to first_data
    hstart = 0
    headers = {}
    for c in num_cols:
        parts = []
        for r in range(hstart, first_data):
            v = f[r][c]
            if v is None:
                continue
            s = clean(v)
            if s and (s == title_ar or s == title_en):
                continue
            if is_num(v):
                s = str(int(v)) if float(v).is_integer() else str(v)
            if s and s not in parts:
                parts.append(s)
        headers[c] = " | ".join(parts)
    # unit detection from header rows text
    unit = ""
    for r in range(hstart, first_data):
        for c in range(nc):
            v = g[r][c]
            if isinstance(v, str):
                s = clean(v)
                if re.search(r"mn\.? ?r\.?o|million|مليون|^no\.?$|^rate\.?$|^%|thousand|ألف|بالألف", s, re.I):
                    unit = unit or s
    recs = []
    section_en = section_ar = ""
    for r in range(first_data - 1, max(first_data - 4, 0), -1):
        en, ar = row_label(r)
        if (en or ar) and not MONTHISH.match((en or ar or "").strip()) and not any(is_num(v) for v in g[r]) and not re.fullmatch(
                r"(rate|no|%|mn\.? ?r\.?o\.?)\.?", (en or "").strip(), re.I) and not re.search(
                r"total|الجملة|male|ذكور|إناث|item|البيان|^\(?\d", (en or "") + (ar or ""), re.I):
            section_en, section_ar = en or "", ar or ""
            break
    seen = {}
    for r in range(first_data, nr):
        en, ar = row_label(r)
        nums = [c for c in num_cols if is_num(g[r][c])]
        if not nums:
            if en or ar:
                # notes/sources at bottom are long; section headers are short
                txt = (en or "") + (ar or "")
                if len(txt) < 90 and not MONTHISH.match((en or ar or "").strip()) and not re.search(r"source|المصدر|note|ملاحظة|\*", txt, re.I):
                    section_en, section_ar = en or "", ar or ""
                    # unit rows inside body
                    if re.fullmatch(r"(rate|no|%|mn\.? ?r\.?o\.?)\.?", (en or "").strip(), re.I):
                        unit = en
                        section_en, section_ar = recs[-1]["section_en"] if recs else "", recs[-1]["section_ar"] if recs else ""
            continue
        if not (en or ar):
            continue
        lk = (section_en, (en or ar or "").strip())
        seen[lk] = seen.get(lk, 0) + 1
        for c in nums:
            h = headers.get(c, "")
            rec = {
                "table": ws.title,
                "table_en": title_en,
                "table_ar": title_ar,
                "section_en": section_en,
                "section_ar": section_ar,
                "item_en": en or "",
                "item_ar": ar or "",
                "occ": seen[lk],
                "header": h,
                "value": float(g[r][c]),
                "unit": unit,
                "cell": f"{get_column_letter(c + 1)}{r + 1}",
                "source": source,
            }
            rec.update(parse_header(h))
            recs.append(rec)
    return recs, {"title_en": title_en, "title_ar": title_ar, "rows": len(recs), "unit": unit,
                  "headers": sorted(set(headers.values()))}


def extract(path, source):
    wb = openpyxl.load_workbook(path, data_only=True)
    allrecs, meta = [], {}
    for s in wb.sheetnames:
        recs, m = extract_sheet(wb[s], source)
        allrecs += recs
        meta[s] = m
    return allrecs, meta


if __name__ == "__main__":
    path, source, out = sys.argv[1], sys.argv[2], sys.argv[3]
    recs, meta = extract(path, source)
    json.dump({"records": recs, "tables": meta}, open(out, "w"), ensure_ascii=False)
    print(len(recs), "records from", len(meta), "tables")
