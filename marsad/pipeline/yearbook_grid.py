"""قارئ جداول الكتاب السنوي من حدود الخلايا المرسومة: الترويسة رمادية، وعمودا الأسماء أزرقان، وبينهما الأرقام.

يُخرج لكل جدول: رقمه وعنوانه من فهرس الكتاب، وبنوده بأقسامها، وأعمدته بكل مستويات ترويستها.
الاستخدام: python3 marsad/pipeline/yearbook_grid.py book.pdf out.json [pages]
"""
import collections, json, os, re, sys, unicodedata
from multiprocessing import Pool
import pdfplumber
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from yearbook import AR, fix_ar, lines_of, to_num

VAL = re.compile(r"^[(]?[-–]?[\d,]*\d(\.\d+)?[)]?%?$|^-\.\d+$|^\.\d+$")
UNIT = re.compile(r"^(no\.?|عدد\.?|%|mn\.?|r\.?o\.?|mn\.r\.o|مليون|ر\.?ع\.?|\(?000'?\)?|ton|طن|نسبة)", re.I)


def col(o):
    c = o.get("non_stroking_color")
    if isinstance(c, (int, float)): c = (c,)
    return tuple(round(x, 2) for x in c) if c else ()


def grey(c): return len(c) == 1 and 0.75 < c[0] < 0.93 or len(c) == 3 and max(c) - min(c) < 0.1 and 0.75 < c[0] < 0.93 and c[2] < 0.97
def light(c): return len(c) == 3 and 0.8 < c[0] < 0.88 and 0.92 < c[1] < 0.96 and c[2] > 0.97
def blue(c): return len(c) == 3 and c[2] - c[0] > 0.08 and c[2] > 0.9
def white(c): return len(c) in (1, 3) and min(c) > 0.97


def words_of(p):
    raw = p.extract_words(keep_blank_chars=False, use_text_flow=False, x_tolerance=1.5, return_chars=True)
    out = []
    for w in raw:
        ch = w.pop("chars", None) or []
        if not w.get("upright", True):
            continue
        size = max((c["size"] for c in ch), default=0)
        w["logical"] = len(ch) > 1 and ch[0]["x0"] > ch[-1]["x0"] + 0.5
        w["rtext"] = "".join(c["text"] for c in reversed(ch))
        w["size"] = size
        # الموضع الرأسي من خط الأساس لا من حدود الخط: بعض الخطوط تزيح الحدود سطراً كاملاً
        base = float(p.height) - sorted(c["matrix"][5] for c in ch)[len(ch) // 2]
        w["shift"] = (w["top"] + w["bottom"]) / 2 - (base - size * 0.3)
        w["top"], w["bottom"] = base - size * 0.75, base + size * 0.15
        w["bold"] = any("bold" in c["fontname"].lower() for c in ch)
        w["text"] = unicodedata.normalize("NFKC", w["text"])
        if "(cid:" in w["text"]:  # أرقام خط Cambria بلا ترميز: 882 = صفر، 481 فاصلة، 484 نقطة
            g = [int(x) for x in re.findall(r"\(cid:(\d+)\)", w["text"])]
            if all(882 <= x <= 891 or x in (481, 484) for x in g) and not re.sub(r"\(cid:\d+\)", "", w["text"]):
                w["text"] = w["rtext"] = "".join("," if x == 481 else "." if x == 484 else str(x - 882) for x in g)
        w["cx"], w["cy"] = (w["x0"] + w["x1"]) / 2, (w["top"] + w["bottom"]) / 2
        out.append(w)
    return out


def text(ws):
    """(عربي، إنجليزي) لمجموعة كلمات، سطراً سطراً."""
    ar = " ".join(fix_ar(l) for l in lines_of([w for w in ws if AR.search(w["text"])], tol=4)) if any(AR.search(w["text"]) for w in ws) else ""
    en = " ".join(" ".join(w["text"] for w in sorted(l, key=lambda w: w["x0"])) for l in lines_of([w for w in ws if not AR.search(w["text"])], tol=4)) if any(not AR.search(w["text"]) for w in ws) else ""
    return re.sub(r"\s+", " ", ar).strip(), re.sub(r"\s+", " ", en).strip()


def side(ws, ar):
    """نص عمود الأسماء: الأرقام فيه جزء من الاسم (فئة عمر، ترقيم)، فتبقى في موضعها."""
    out = []
    for l in lines_of(ws, tol=4) if ws else []:
        out.append(fix_ar(l) if ar and any(AR.search(w["text"]) for w in l) else " ".join(w["text"] for w in sorted(l, key=lambda w: w["x0"])))
    return re.sub(r"\s+", " ", " ".join(out)).strip()


def merge(vals, tol):
    out = []
    for v in sorted(vals):
        if out and v - out[-1][-1] <= tol: out[-1].append(v)
        else: out.append([v])
    return [sum(g) / len(g) for g in out]


def headers_on(p):
    """ترويسات الجداول في الصفحة: مستطيلات رمادية متجاورة على ارتفاع واحد."""
    g = [r for r in p.rects if grey(col(r)) and r["x1"] - r["x0"] > 15 and r["bottom"] - r["top"] > 6]
    g.sort(key=lambda r: r["top"])
    bands = []
    for r in g:
        for b in bands:
            if r["top"] < b["bottom"] + 1.5 and r["bottom"] > b["top"] - 1.5:
                b["top"], b["bottom"] = min(b["top"], r["top"]), max(b["bottom"], r["bottom"]); b["r"].append(r); break
        else:
            bands.append({"top": r["top"], "bottom": r["bottom"], "r": [r]})
    return bands


def read_page(p, page):
    W = words_of(p)
    med = sorted(w["size"] for w in W)[len(W) // 2] if W else 0
    W = [w for w in W if not (w["size"] < med * 0.78 and re.fullmatch(r"[()\d*,]{1,5}", w["text"]))]  # أرقام الحواشي الصغيرة
    R = p.rects
    bl = [r for r in R if blue(col(r))]
    vs = [r for r in R if white(col(r)) and r["x1"] - r["x0"] < 4 and r["bottom"] - r["top"] > 8]
    hs = [r for r in R if r["bottom"] - r["top"] < 3 and r["x1"] - r["x0"] > 30]
    out = []
    bands = headers_on(p)
    for n, b in enumerate(bands):
        x0, x1 = min(r["x0"] for r in b["r"]), max(r["x1"] for r in b["r"])
        lim = min([q["top"] for q in bands[n + 1:] if q["top"] > b["bottom"] + 5], default=p.height * 0.96)
        body = [r for r in bl if r["top"] >= b["bottom"] - 4 and r["top"] < lim - 2 and r["x1"] > x0 and r["x0"] < x1]
        if not body:
            continue
        bot = b["bottom"]  # تتوقف عند أول فراغ كبير: ما بعده رسم بياني أو جدول آخر
        for r in sorted(body, key=lambda r: r["top"]):
            if r["top"] > bot + 45: break
            bot = max(bot, r["bottom"])
        bot = min(lim, bot)
        body = [r for r in body if r["top"] < bot]
        inb = [w for w in W if b["bottom"] - 1 <= w["cy"] <= bot + 1 and x0 - 6 <= w["cx"] <= x1 + 6]
        seps = sorted((r["x0"] + r["x1"]) / 2 for r in vs if r["bottom"] > b["bottom"] + 4 and r["top"] < bot)
        letters = [w for w in inb if re.search(r"[A-Za-z؀-ۿ]{2}", w["text"])]
        # حدود عمودي الأسماء: من الفواصل، وإلا من مستطيلات الترويسة
        cand = merge(seps + [r["x0"] for r in b["r"]] + [r["x1"] for r in b["r"]] + [r["x0"] for r in body] + [r["x1"] for r in body], 4)
        nums = [w for w in inb if VAL.match(w["text"]) and to_num(w["text"]) is not None and not re.fullmatch(r"\(?000\)?", w["text"])]
        if len(nums) < 3:
            continue
        unit_y = b["bottom"] + 16
        en_l = [w for w in letters if not AR.search(w["text"]) and w["cy"] > unit_y]
        ar_l = [w for w in letters if AR.search(w["text"]) and w["cy"] > unit_y]
        mid = sorted(w["cx"] for w in nums)[len(nums) // 2]
        le = [w for w in en_l if w["cx"] < mid]; ri = [w for w in ar_l if w["cx"] > mid]
        L = max([w["x1"] for w in le], default=None); RR = min([w["x0"] for w in ri], default=None)
        def bound(v, up):
            c = [x for x in cand if (x >= v - 3 if up else x <= v + 3)]
            return (min(c) if up else max(c)) if c else v
        lo = bound(L, True) if L is not None else None
        hi = bound(RR, False) if RR is not None else None
        # عمود الأسماء الأيسر قد يكون أرقاماً فقط (الأعمار مثلاً): يُعرف من تكراره يميناً
        if lo is None or lo > mid: lo = min([x for x in cand if x > x0 + 15], default=x0)
        if hi is None or hi < mid: hi = max([x for x in cand if x < x1 - 15], default=x1)
        li = [r for r in body if light(col(r)) and r["bottom"] - r["top"] > 8]
        if li:
            a, c = min(r["x0"] for r in li), max(r["x1"] for r in li)
            lo, hi = (min(lo, a) if le else a), (max(hi, c) if ri else c)
        V = [w for w in nums if lo - 1 <= w["cx"] <= hi + 1]
        if len(V) < 3:
            continue
        # الأعمدة: الفواصل المرسومة إن وُجدت، وإلا تجمّع مراكز الأرقام
        inner = [x for x in merge(seps, 4) if lo + 6 < x < hi - 6]
        groups = []
        for w in sorted(V, key=lambda w: w["cx"]):
            if groups and w["cx"] - groups[-1][-1]["cx"] < 9 and not any(groups[-1][-1]["cx"] < s < w["cx"] for s in inner): groups[-1].append(w)
            else: groups.append([w])
        # دمج تجمعات متجاورة لا تجتمع في سطر واحد ولا يفصلها خط
        k = 0
        while k < len(groups) - 1:
            a, c = groups[k], groups[k + 1]
            same = any(abs(u["cy"] - v["cy"]) < 4 for u in a for v in c)
            if not same and c[0]["cx"] - a[-1]["cx"] < 26 and not any(a[-1]["cx"] < s < c[0]["cx"] for s in inner):
                groups[k] = a + c; del groups[k + 1]
            else: k += 1
        C = [sum(w["cx"] for w in g) / len(g) for g in groups]
        colof = {id(w): j for j, g in enumerate(groups) for w in g}
        # الصفوف: أسطر الأرقام، وحدود كل صف من الخطوط الأفقية
        vl = lines_of(V, tol=5.5)
        ys = [sum(w["cy"] for w in l) / len(l) for l in vl]
        edges = merge([r["top"] for r in hs if b["bottom"] - 2 < r["top"] < bot + 3 and r["x0"] < lo] + [b["bottom"], bot], 2.5)
        lab = [w for w in inb if not (lo - 1 <= w["cx"] <= hi + 1)]
        uw = [w for w in inb if lo - 30 <= w["cx"] <= hi + 30 and id(w) not in colof and w["cy"] < ys[0] - 3]
        unit_ws = [w for w in uw if w["cy"] < b["bottom"] + 18]
        uid = {id(w) for w in unit_ws if UNIT.match(w["text"]) or UNIT.match(fix_ar([w]))}
        lab = [w for w in lab if id(w) not in uid]
        # كل كلمة اسم تُنسب إلى صف: ضمن حدوده المرسومة، وإلا أقرب سطر
        bandsy = list(zip(edges, edges[1:]))
        def bandof(y): return next((k for k, (a, c) in enumerate(bandsy) if a <= y < c), None)
        rowband = [bandof(y) for y in ys]
        per = collections.Counter(rowband)
        rows = [{"v": [None] * len(C), "raw": [None] * len(C), "y": y, "w": []} for y in ys]
        for r, l in zip(rows, vl):
            for w in l:
                j = colof[id(w)]
                if r["v"][j] is None: r["v"][j], r["raw"][j] = to_num(w["text"]), w["text"]
            r["bold"] = sum(w["bold"] for w in l) > len(l) / 2
        heads = []  # أسطر أسماء بلا أرقام: عناوين أقسام
        lines = lines_of(lab, tol=4)
        loose = []
        for l in lines:
            y = sum(w["cy"] for w in l) / len(l)
            k = bandof(y)
            own = [i for i in range(len(rows)) if rowband[i] == k and k is not None]
            near = min(range(len(rows)), key=lambda i: abs(ys[i] - y))
            if len(own) == 1: rows[own[0]]["w"] += l
            elif abs(ys[near] - y) < 5: rows[near]["w"] += l
            else: loose.append((y, k, l))
        for y, k, l in loose:
            if heads and heads[-1]["k"] == k and k is not None and not any(heads[-1]["y2"] < yy < y for yy in ys) or heads and y - heads[-1]["y2"] < 11 and not any(heads[-1]["y2"] < yy < y for yy in ys):
                heads[-1]["w"] += l; heads[-1]["y2"] = y
            else: heads.append({"y": y, "y2": y, "k": k, "w": list(l)})
        def names(ws):
            a = [w for w in ws if w["cx"] < lo]; c = [w for w in ws if w["cx"] > hi]
            return side(c, True), side(a, False)
        # اسم مطبوع على سطرين حول رقمه
        for r in rows:
            if not r["w"]:
                for h in [h for h in heads if abs((h["y"] + h["y2"]) / 2 - r["y"]) < 10]:
                    r["w"] += h["w"]; heads.remove(h)
        # انزياح الأسماء عن الأرقام: إذا تساوى العددان فالترتيب هو الحكم
        if any(not r["w"] for r in rows):
            blocks = []
            for l in lines_of([w for w in lab if w["cy"] > b["bottom"] + 3], tol=4) if lab else []:
                y = sum(w["cy"] for w in l) / len(l)
                if blocks and y - blocks[-1][0] < 10: blocks[-1][1] += l; blocks[-1][0] = y
                else: blocks.append([y, list(l)])
            if len(blocks) == len(rows):
                for r, (y, l) in zip(rows, blocks): r["w"] = l
                heads = []
        # عمود سنوات داخل الجدول: البند الواحد يمتد على عدة صفوف، لكل سنة صف
        YR = re.compile(r"^(?:\(\d\))?((?:19|20)\d\d)(?:\(?\d\)?)?$")
        yc = next((j for j in range(len(C)) if sum(1 for r in rows if r["v"][j] and 1980 <= r["v"][j] <= 2035 and float(r["v"][j]).is_integer()) >= max(3, 0.55 * len(rows))
                   and all(r["raw"][j] is None or YR.match(r["raw"][j]) for r in rows)), None)
        if yc is not None:
            near = [w for w in inb if abs(w["cx"] - C[yc]) < 22 and YR.match(w["text"])]
            for r in rows:
                y = next((YR.match(w["text"])[1] for w in near if abs(w["cy"] - r["y"]) < 5), None)
                r["year"] = int(y) if y else None
            for r in rows: del r["v"][yc], r["raw"][yc]
            del C[yc], groups[yc]
            grp = []
            for r in rows:
                if grp and r["year"] and grp[-1][-1]["year"] and r["year"] > grp[-1][-1]["year"]: grp[-1].append(r)
                else: grp.append([r])
            mids = [(g[0]["y"], g[-1]["y"], g) for g in grp]
            for g in grp: g[0]["w"] = []
            pool = {id(g[0]): [] for g in grp}
            for l in lines_of([w for w in lab if w["cy"] > ys[0] - 14], tol=4):
                y = sum(w["cy"] for w in l) / len(l)
                a, c, g = min(mids, key=lambda m: 0 if m[0] - 4 <= y <= m[1] + 4 else min(abs(y - m[0]), abs(y - m[1])))
                pool[id(g[0])] += l
            for g in grp:
                for r in g: r["w"] = pool[id(g[0])]
            heads = []
        rows = [r for r in rows if any(v is not None for v in r["v"])]
        for r in rows: r["ar"], r["en"] = names(r["w"])
        for h in heads: h["ar"], h["en"] = names(h["w"])
        # الترويسة: لكل سطر فيها، الخلية التي تحوي مركز العمود
        hw = [w for w in W if b["top"] - 1 <= w["cy"] <= b["bottom"] + 1 and lo - 4 <= w["cx"] <= hi + 4]
        hvs = [r for r in vs if r["top"] < b["bottom"] and r["bottom"] > b["top"]]
        hdr = [[] for _ in C]
        for l in lines_of(hw, tol=4) if hw else []:
            y = sum(w["cy"] for w in l) / len(l)
            cut = merge([(r["x0"] + r["x1"]) / 2 for r in hvs if r["top"] - 2 <= y <= r["bottom"] + 2] + [lo, hi], 4)
            cells = []
            for a, c in zip(cut, cut[1:]):
                ws = sorted((w for w in l if a - 1 <= w["cx"] <= c + 1), key=lambda w: w["x0"])
                js = [j for j in range(len(C)) if a - 1 <= C[j] <= c + 1]
                if not ws or not js: continue
                # خلية بلا فواصل تحوي عدة عناوين: تُقسم على الأعمدة بالتساوي أو بالأقرب
                ph = [[ws[0]]]
                for w in ws[1:]:
                    if w["x0"] - ph[-1][-1]["x1"] > 7: ph.append([w])
                    else: ph[-1].append(w)
                tx = [(sum(w["cx"] for w in q) / len(q), text(q)) for q in ph]
                langs = [[t for t in tx if t[1][0]], [t for t in tx if t[1][1]]]
                for li, tt in enumerate(langs):
                    if not tt: continue
                    for j in js:
                        if len(tt) == 1: hdr[j].append((y, li, tt[0][1][li]))
                        elif len(js) % len(tt) == 0: hdr[j].append((y, li, tt[js.index(j) // (len(js) // len(tt))][1][li]))
                        else: hdr[j].append((y, li, min(tt, key=lambda t: abs(t[0] - C[j]))[1][li]))
        heads_ar = [[t for _, li, t in h if li == 0] for h in hdr]
        heads_en = [[t for _, li, t in h if li == 1] for h in hdr]
        ua, ue = text([w for w in unit_ws if lo - 30 <= w["cx"] <= hi + 30 and id(w) not in colof])
        top = [w for w in W if b["top"] - 95 < w["cy"] < b["top"] and w["cx"] > 40 and (n == 0 or w["cy"] > bands[n - 1]["bottom"] + 20)]
        tl = [(text(l), l) for l in lines_of(top, tol=4)] if top else []
        num = next((m for (a, e), l in tl for m in [re.search(r"(?<!\d)(\d{1,2})\s*-\s*(\d{1,2})(?!\d)", e)] if m and len(e) < 22), None)
        out.append({"page": page, "n": n, "nums": [int(num[1]), int(num[2])] if num else None, "above": [t for t, _ in tl][-5:], "shift": round(max(abs(w["shift"]) for w in V), 1),
                    "har": heads_ar, "hen": heads_en, "unit": [ua, ue],
                    "rows": [{k: r.get(k) for k in ("ar", "en", "v", "raw", "y", "bold", "year")} for r in rows], "heads": [{k: h[k] for k in ("ar", "en", "y")} for h in heads]})
    return out


def toc(pdf):
    """فهرس الكتاب: رقم الجدول ← عنوانه العربي والإنجليزي وصفحته."""
    T = {}
    for i in range(8, 27):
        p = pdf.pages[i]
        for l in lines_of(words_of(p), tol=4):
            a, e = text(l)
            m = re.search(r"^(\d{1,2}) ?- ?(\d{1,2})\b", e)
            en = bool(re.search(r"[A-Za-z]{4}", e)) and not a
            if en and m:
                q = re.search(r"\s(\d{2,3})$", e)
                if q: T.setdefault(f"{m[1]}-{m[2]}", {}).update(en=e[m.end():q.start()].strip(), page=int(q[1]) + 1)
            elif a:
                s = re.sub(r"\s+", " ", e)
                q = [w["text"] for w in sorted(l, key=lambda w: w["x0"])]
                m = re.search(r"(\d{1,2}) ?- ?(\d{1,2})$", s)
                pg = re.match(r"(\d{2,3})\b", s)
                if m and pg:
                    for k in (f"{m[2]}-{m[1]}", f"{m[1]}-{m[2]}"):
                        T.setdefault("ar", {}).setdefault(k, []).append((int(pg[1]) + 1, a))
    ar = T.pop("ar", {})
    for k, t in T.items():
        t["ar"] = next((a for pg, a in ar.get(k, []) if pg == t.get("page")), "")
    return T


def work(a):
    path, i = a
    try:
        with pdfplumber.open(path) as pdf: return read_page(pdf.pages[i], i + 1)
    except Exception as e:
        return [{"page": i + 1, "error": repr(e)[:200]}]


if __name__ == "__main__":
    path, dst = sys.argv[1:3]
    with pdfplumber.open(path) as pdf:
        n = len(pdf.pages); T = toc(pdf)
    ps = [int(x) - 1 for x in sys.argv[3].split(",")] if len(sys.argv) > 3 else range(n)
    with Pool(2) as pool: res = [t for r in pool.map(work, [(path, i) for i in ps], chunksize=4) for t in r]
    json.dump({"toc": T, "tables": res}, open(dst, "w"), ensure_ascii=False)
    print(len(T), "في الفهرس؛", sum(bool(t.get("ar")) for t in T.values()), "بعنوان عربي؛", len(res), "جدولاً؛ أخطاء", [t for t in res if "error" in t][:5])
