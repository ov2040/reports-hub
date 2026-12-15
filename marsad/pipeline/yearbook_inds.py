"""يحوّل قراءة الجداول (yearbook_grid.py) إلى مؤشرات: اسم، قسم، سنة، تفصيل، قيمة، صفحة.

الاستخدام: python3 marsad/pipeline/yearbook_inds.py grid.json marsad/yearbook.json
"""
import collections, difflib, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from yearbook import validate

MON = ["", "يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]
MEN = "jan feb mar apr may jun jul aug sep oct nov dec".split()
AR = re.compile(r"[؀-ۿ]")
FOOT = re.compile(r"[()]\s*\d\s*[()]|[⁽⁾¹²³*]")
Y4 = re.compile(r"(?<!\d)1?((?:19|20)\d\d)(?:\d(?!\d))?(?!\d)")
norm = lambda s: re.sub(r"[^ء-يa-z0-9 ]", "", re.sub(r"[أإآ]", "ا", s.lower()).replace("ى", "ي").replace("ة", "ه").replace("ھ", "ه")).strip()
TOTAL = re.compile(r"^(ال)?(جمله|اجمالي|مجموع|اجمالي العام)$")


def fix(s):
    """تنظيف اسم مطبوع: الحواشي والنقاط والأقواس المقلوبة."""
    s = s.replace(")+(", "(+)").replace(")-(", "(-)").replace("ديسمرب", "ديسمبر")
    s = FOOT.sub(" ", s.replace("�", "").replace("ھ", "ه"))
    s = re.sub(r"\(cid:\d+\)", "", s)
    if AR.search(s): s = re.sub(r"\s+(Grand )?Total\s*$", "", s)
    s = re.sub(r"(?<!\d)(0{2,3}),(\d{1,3})(?!\d)", r"\2,000", s)
    if s.count("(") == s.count(")") == 1 and s.index(")") < s.index("("):
        s = s.replace("(", "\0").replace(")", "(").replace("\0", ")")
    elif re.search(r"\([^()]*\(", s) : s = re.sub(r"\(([^()]*)\(", r"(\1)", s)
    elif re.search(r"\)[^()]*\)", s): s = re.sub(r"\)([^()]*)\)", r"(\1)", s)
    s = re.sub(r"\s*[:;]\s*-?\s*$|^\s*-?\s*:\s*|\s*-\s*:|:\s*-", " ", s)
    if s.count("(") + s.count(")") == 1: s = re.sub(r"[()]", " ", s)
    s = re.sub(r"\s+([،,.])", r"\1", re.sub(r"\s+", " ", s)).strip()
    s = re.sub(r"\bحكو يم\b", "حكومي", s); s = re.sub(r"\bعما ن ي\b|\bعماين\b", "عماني", s)
    return re.sub(r"^-\s*", "- ", s).strip(" .،") if s.startswith("-") else s.strip(" -–.،")


def ranges(s):  # فئات العمر والدخل: 19 - 15 ← 15 - 19
    return re.sub(r"(?<![\d.])(\d{1,5})\s*-\s*(\d{1,5})(?![\d.])", lambda m: f"{m[2]} - {m[1]}" if int(m[1]) > int(m[2]) else f"{m[1]} - {m[2]}", s)


def years(s):
    """السنة في نص ترويسة: (مفتاح الفترة، تسميتها) أو لا شيء."""
    m = re.search(r"((?:19|20)\d\d)\s*/\s*((?:19|20)\d\d)", s)
    if m:
        a, b = sorted(map(int, m.groups())); return b * 100 + 99, f"{a}/{b}"
    m = re.fullmatch(r"\D*(\d\d)\s*/\s*(\d\d)\D*", FOOT.sub("", s))
    if m:
        a, b = sorted(map(int, m.groups()))
        if b == a + 1: return (2000 + b) * 100 + 99, f"{2000 + a}/{2000 + b}"
    m = Y4.search(FOOT.sub(" ", s)) or Y4.search(s)
    if m: return int(m[1]) * 100 + 99, m[1]
    return None


def month(s):
    n = norm(s)
    for k, (a, e) in enumerate(zip(MON[1:], MEN), 1):
        if n in (norm(a), e) or re.fullmatch(e + r"[a-z]*", n): return k
    return {"ابريل": 4, "يوينو": 6, "اغسطس": 8, "اكتوبر": 10}.get(n)


DROP = re.compile(r"^(الشهر|السنه|السنوات|البيان|المحافظات|المحافظه|نوع الاستخدام|عدد|العدد|no|item|year|years|month|governorates|type of use|رع|ro|mnro|ton|طن|amount|value|)$")
PCT = re.compile(r"^\W*%\W*$|^\W*(?:ال)?نسب[ةه]\W*(?:%|المئوية)?\W*$")


def column(har, hen):
    """عمود ← (الفترة، تسميتها، الشهر، التفصيل)."""
    per = mon = None; lab = []; pct = False
    for x in har + hen:
        if PCT.match(x) or re.fullmatch(r"\W*\(?%\)?\W*", x): pct = True
        y = years(x)
        if y and not per: per = y
        if month(x): mon = month(x)
    for L in (har, hen):
        for x in L:
            t = FOOT.sub(" ", x)
            t = re.sub(r"(?:(?:19|20)\d\d|\d\d)\s*/\s*(?:(?:19|20)\d\d|\d\d)|(?:19|20)\d\d\d?", " ", t)
            t = fix(re.sub(r"\(?\s*(?:\(?%\)?|ر\.\s?ع\.?|R\.O\.?)\s*\)?", " ", t))
            t = re.sub(r"^\W+|\W+$", "", t) if not t.endswith(")") else t
            if len(t) < 2 or month(t) or DROP.match(norm(t)) or t in lab: continue
            lab.append(t)
        if lab: break
    # سطران من تسمية واحدة («جنوب» ثم «الشرقية») يُجمعان، والمستويات تُفصل
    out = []
    for t in lab:
        if out and out[-1] in ("جنوب", "شمال", "المدارس الدولية", "المدارس الحكومية") or out and len(out[-1]) < 60 and re.match(r"^\(|^و(?!افد|زن|فيات)", t): out[-1] += " " + t
        else: out.append(t)
    return per, mon, out, pct


def unit(u, title):
    a, e = u
    s = a + " " + e
    if re.search(r"مليون ر|mn\.? ?r|m\.n ?r", s, re.I): return "مليون ر.ع"
    if re.search(r"\(000\)|\)000|\(ألف\)|000'", s) and re.search(r"ر\.?\s?ع|R\.O", s): return "ألف ر.ع"
    if re.search(r"^\s*عدد\.?\s*$", a) or re.fullmatch(r"\s*no\.?\s*", e, re.I) and not a: return "عدد"
    if "%" in s and not a.strip("()% "): return "%"
    if re.search(r"000|ألف", s) and re.search(r"برميل|طن", a): return "ألف " + re.sub(r"\W", " ", a).strip()
    a = fix(a)
    return "ر.ع" if re.fullmatch(r"ر\.?\s?ع\.?", a) else a[:40]


CHK = [0, 0, collections.Counter()]


def convert(G):
    T = [(v["page"], tuple(map(int, k.split("-"))), k, v) for k, v in G["toc"].items()]
    T.sort(key=lambda x: x[:2])
    inds, prev = [], None
    M = json.load(open("marsad/notes/yb_manual.json", encoding="utf-8"))
    st = next((open(f, encoding="utf-8").read() for f in (os.path.join(os.environ.get("MARSAD_WORK", "marsad/work"), "state.json"), "marsad/state.json") if os.path.exists(f)), "")
    if f"year_book_{M['edition']}" not in st: M.update(headers={}, values=[], names={}, undated=[])  # القراءة اليدوية لعدد بعينه
    nth = collections.Counter()
    lost = []
    for t in G["tables"]:
        p = t["page"]; part = ""
        man = M["headers"].get(str(p), [])
        man = man[nth[p]] if nth[p] < len(man) else None
        nth[p] += 1
        if man == "SKIP": continue
        if man and len(man) != len(t["har"]): lost.append((p, "ترويسة يدوية لا تطابق", len(t["har"]))); man = None
        for f in M["values"]:
            if f["page"] == p and t["rows"][f["row"]]["v"][f["col"]] is None: t["rows"][f["row"]]["v"][f["col"]] = f["value"]; t["rows"][f["row"]]["raw"][f["col"]] = str(f["value"])
        for r in t["rows"]:
            for y, nm in M["names"].get(str(p), {}).items():
                if not r["ar"] and abs(r["y"] - int(y)) < 4: r["ar"] = nm
        ab = " ".join(a for a, _ in t["above"]); ae = " ".join(e for _, e in t["above"])
        cont = bool(re.search(r"تابع", ab)) and not re.search(r"تابع\s*:?\s*\S*\s*(ال)?مؤشرات", ab)
        cand = [x for x in T if p - 6 <= x[0] <= p]
        cand = cand or [max((x for x in T if x[0] <= p), key=lambda x: x[0])]
        if cont and prev and prev["p"] >= p - 2: k, v = prev["k"], prev["v"]
        else:
            score = lambda x: difflib.SequenceMatcher(None, norm(" ".join(a for a, _ in t["above"][-4:])), norm(x[3]["ar"])).ratio() + (0.35 if x[0] == p else 0) + (0.3 if t["nums"] and set(t["nums"]) == set(x[1]) else 0)
            x = max(cand, key=score); k, v = x[2], x[3]
            own = next((a for a, _ in reversed(t["above"]) if len(norm(a)) > 8 and "الكتاب" not in a and not re.match(r"\s*نهاي[ةه]", a)), "")
            letter = re.match(r"^\s*\(?([أاب])\s*[)(-]?\s+(\S.{2,18})$", own)  # «أ) الإنتاج»، «ب) المبيعات»: جزء من الجدول نفسه
            if letter:
                part = letter[2].strip()
                own = next((a for a, _ in reversed(t["above"][:-1]) if len(norm(a)) > 18 and "الكتاب" not in a), "") if t["nums"] else ""
            plain = fix(re.sub(r"^\s*تابع\s*:?\s*", "", own))
            num = t["nums"] and next((f"{a}-{b}" for a, b in (t["nums"][::-1], t["nums"]) if f"{a}-{b}" in G["toc"] and p - 6 <= G["toc"][f"{a}-{b}"]["page"] <= p), None)
            if letter and not t["nums"] and prev: k, v = prev["k"], prev["v"]
            elif t["nums"] and not num and plain:  # سقط من الفهرس: رقمه وعنوانه من صفحته
                chap = max((x for x in T if x[0] <= p), key=lambda x: x[:2])[1][0]
                a, b = t["nums"][::-1] if t["nums"][1] == chap or t["nums"][0] != chap else t["nums"]; k, v = f"{a}-{b}", {"ar": plain, "en": next((e for _, e in reversed(t["above"]) if re.search(r"[A-Za-z]{4}", e)), ""), "page": p}
            elif own and difflib.SequenceMatcher(None, norm(plain), norm(v["ar"])).ratio() < 0.5:  # جدول بلا ذكر في الفهرس
                k, v = prev["k"] if prev and prev["k"][0] == "p" and prev["p"] == p - 1 and prev["v"]["ar"] == plain else f"p{p}", {"ar": plain, "en": re.sub(r"^\W*Contd\W*", "", next((e for _, e in reversed(t["above"]) if re.search(r"[A-Za-z]{4}", e) and "Statistical" not in e), "")), "page": p}
        title = re.sub(r"الثابتة \(?أساس(?! ?2018)\)?", "الثابتة (أساس 2018)", fix(v["ar"]))
        # سنة الجدول كله: من عنوانه
        ty = next((y for s in [t["above"][-1][1] if t["above"] else "", t["above"][-1][0] if t["above"] else ""] + [e for _, e in t["above"][-3:]] + [v["en"]] for y in [years(re.sub(r"\(\s*[Bb]ase.*?\)|2018\s*=?\s*100|Rev\.?\s*\d", "", s))] if y), None)
        if re.search(r"2018", v["ar"] + ab) and ty and ty[1] == "2018": ty = None
        if cont and not ty and prev: ty = prev["ty"]
        cols = [column(a, e) for a, e in zip(t["har"], t["hen"])]
        # عمود النسبة يتبع العمود الذي على يمينه: سنته وتسميته
        for j in range(len(cols) - 2, -1, -1):
            c, d = cols[j], cols[j + 1]
            if c[3] and not d[3]: cols[j] = (c[0] or d[0], c[1] or d[1], d[2] if len(d[2]) >= len(c[2]) else c[2], True)
        # «العدد» بجانب «القيمة»: يُسمى، ولا يُعرض كأنه الجملة
        for j, c in enumerate(cols):
            if not c[2] and not c[3] and any(norm(h) in ("العدد", "عدد", "no", "count") for h in t["har"][j] + t["hen"][j]) and any(d[2] and d[0] == c[0] and not d[3] for d in cols):
                cols[j] = (c[0], c[1], ["العدد"], False)
        if [p, nth[p] - 1] in M["undated"]: cols = [(None, None, c[2] + (["سنة التأسيس"] if c[0] else []), c[3]) for c in cols]; ty = None
        if man:
            for j, h in enumerate(man):
                if h in (None, "YEAR"): cols[j] = None; continue
                y, _, l = h.rpartition("|")
                m_ = month(l)
                cols[j] = (years(y) if y else None, m_, [] if m_ or l == "الجملة" else l.split(" · "), False)
            if "YEAR" in man:
                j = man.index("YEAR")
                for r in t["rows"]: r["year"] = int(r["v"][j]) if r["v"][j] else max(int(x["v"][j]) for x in t["rows"] if x["v"][j]) + 1
        # وحدة السعر/الوزن الأساس: سنة الأساس ليست فترة
        u = unit(t["unit"], title)
        if "مؤشرات" in title and u != "مليون ر.ع": u = ""  # جدول مؤشرات: لكل بند وحدته في اسمه
        val = {"title_en": ae, "title_ar": title, "headers": [" | ".join(a + e) for a, e in zip(t["har"], t["hen"])],
               "rows": [{"en": r["en"], "ar": r["ar"], "year": str(r["year"] or ""), "v": list(r["v"]), "raw": list(r["raw"])} for r in t["rows"]]}
        ch, _ = validate(val)
        ok = sum(o for _, o in ch)
        own_rows = val["rows"]
        if ch and ok < len(ch) and prev and prev["k"] == k and prev.get("rows") and len(prev["rows"][0]["v"]) == len(own_rows[0]["v"]):
            c2, _ = validate({**val, "rows": json.loads(json.dumps(prev["rows"] + own_rows))})  # المجموع يشمل الصفحة السابقة
            o2 = sum(o for _, o in c2)
            if len(c2) - o2 < len(ch) - ok: ch, ok = c2, o2
        status = "validated" if ch and ok == len(ch) else "partial" if ch and ok >= .8 * len(ch) else "failed" if ch else "unchecked"
        CHK[0] += len(ch); CHK[1] += ok; CHK[2][status] += 1
        items = sorted([("h", h["y"], h) for h in t["heads"] if h["y"] > 0] + [("r", r["y"], r) for r in t["rows"]], key=lambda x: x[1])
        head = prev["head"] if cont and prev else ""; parent = ""; ry = None
        head = part or head
        place = prev.get("place", "") if cont and prev else ""
        rows = [x[2] for x in items if x[0] == "r"]
        isy = [bool(re.fullmatch(r"\W*(19|20)\d\d\d?\W*", fix(r["ar"]) or r["en"])) for r in rows]
        # صفوف سنوات متتالية تحت كل بند (بند ← 2023، 2024، 2025) أو سنة تتبعها بنودها
        runs = sum(a and b for a, b in zip(isy, isy[1:])) >= max(1, sum(isy) // 3)
        out = []
        for kind, _, r in items:
            ar, en = fix(ranges(r["ar"])), fix(ranges(r["en"]))
            if kind == "h":
                if re.fullmatch(r"\W*|\W*(no|عدد|\d+)\W*", (ar or en), re.I): continue
                if re.fullmatch(r"[\d\s]+", ar or en): continue
                nm = (ar or en).lstrip("- ")
                if re.match(r"مطار|ميناء", nm): place = nm
                elif place: nm = f"{place} · {nm}"
                head, parent = nm, ""; continue
            name = ar or en
            yy = years(name) if re.fullmatch(r"\W*(19|20)\d\d\d?\W*", name) else None
            if yy:
                ry = yy
                name = head if runs and head else "الجملة"
                en = ""
                sec = ""
            else:
                dash = name.startswith("- ")
                if not dash: parent = name
                sec = parent if dash and parent else head
            if re.search(r"سن[ةه] (ال)?[أا]ساس", name) and kind == "r" and sum(x is not None for x in r["v"]) < 2: continue
            if not name: 
                lost.append((p, [x for x in r["raw"] if x])); continue
            per = (r["year"] * 100 + 99, str(r["year"])) if r["year"] else ry if any(isy) else None
            out.append((name.lstrip("- "), en.lstrip("- "), "" if norm(sec) == norm(name) else sec.lstrip("- "), per, r, r["ar"].strip().startswith("-") or r["en"].strip().startswith("-")))
        prev = {"p": p, "k": k, "v": v, "ty": ty, "head": head, "place": place, "rows": (prev["rows"] if prev and prev["k"] == k and prev.get("rows") and len(prev["rows"][0]["v"]) == len(own_rows[0]["v"]) else []) + own_rows}
        # بند يتكرر اسمه داخل الجدول (عماني، وافد، مسقط…): قسمه هو البند غير المكرر الذي قبله
        rep = collections.Counter((sec, name, per) for name, _, sec, per, _, dash in out if not dash)
        last = up = ""; before = None
        for n_, (name, en, sec, per, r, dash) in enumerate(out):
            if dash:
                if up and sec == up and last and last != up: sec = f"{last} · {up}"
            elif rep[(sec, name, per)] > 1 and not TOTAL.match(norm(name)):
                if before == (name, per): sec = name  # محافظة ثم ولاية بالاسم نفسه
                elif n_ + 1 < len(out) and out[n_ + 1][0] == name: last = name
                elif last: sec = last
                up = name
            else: last = up = name
            before = (name, per)
            out[n_] = (name, en, sec, per, r)
        for name, en, sec, per, r in out:
            mrow = month(name)
            cells, pend = [], None
            for j, x in enumerate(r["v"]):
                if x is None or cols[j] is None: continue
                cp, cm, lab, pct = cols[j]
                P = cp or per or ty
                if cp and per and cp[0] != per[0]: P = cp
                m = cm
                base = any(re.search(r"سنة الأساس|سنة الاساس|base", h, re.I) for h in t["har"][j] + t["hen"][j])
                if any(norm(h) in ("الاوزان", "weights") for h in t["har"][j] + t["hen"][j]): P, lab = None, ["الوزن"]
                pk, pl = (P[0] // 100 * 100 + m, f"{MON[m]} {P[0] // 100}") if P and m else P if P else (0, "—")
                if mrow and P and not m and "/" not in P[1] and not re.search(r"أشهر|اشهر|الشهر|شهري", name): pass
                b = " · ".join(lab + (["النسبة %"] if pct else [])) or "الجملة"
                cells.append([pk, pl, b, x, f"page {p}", "" if pk else " / ".join(t["har"][j] or t["hen"][j])[:70]])
            if not cells: continue
            inds.append({"src": "yb", "table": f"YB {k}", "tnum": "" if k[0] == "p" else k, "tar": title, "ten": v["en"], "sec": sec[:80], "name": name, "en": en if en != name else "", "unit": u, "verify": status, "cells": cells})
    # البند نفسه في صفوف متتالية لسنوات مختلفة = مؤشر واحد
    J = collections.OrderedDict()
    for i in inds:
        key = (i["table"], norm(i["sec"]), norm(i["name"]))
        if key in J:
            have = {(c[0], c[2]) for c in J[key]["cells"]}
            if not any((c[0], c[2]) in have for c in i["cells"]): J[key]["cells"] += i["cells"]; J[key]["merged"] = len({c[4] for c in J[key]["cells"]}) > 1; continue
            key += (len(J),)
        J[key] = i
    return list(J.values()), lost


if __name__ == "__main__":
    G = json.load(open(sys.argv[1], encoding="utf-8"))
    I, lost = convert(G)
    seen = set(); 
    n = sum(len(i["cells"]) for i in I)
    tot = sum(v is not None for t in G["tables"] for r in t["rows"] for v in r["v"])
    st = {}
    for i in I: st[i["table"]] = i["verify"]
    json.dump({k: [fix(v["ar"]), v["en"], v["page"]] for k, v in G["toc"].items()}, open("marsad/notes/yb_toc.json", "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    json.dump({"stats": {"tables": sum(CHK[2].values()), "checks": CHK[0], "passed": CHK[1], "values": n, **{k: CHK[2][k] for k in ("validated", "partial", "unchecked", "failed")}}, "tables": len(G["tables"]), "lost": lost, "inds": I}, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    U = collections.Counter(i["cells"][0][4] for i in I for c in i["cells"] if not c[0] and c[2] != "الوزن")
    D = collections.Counter(i["cells"][0][4] for i in I if max(collections.Counter((c[0], c[2]) for c in i["cells"]).values()) > 1)
    print("بلا سنة", U.most_common(30)); print("تسمية مكررة", D.most_common(60))
    print(f"{len(I)} مؤشراً، {n} رقماً من {tot}؛ بلا اسم: {lost}؛ بلا سنة: {sum(not c[0] for i in I for c in i['cells'])}؛ {collections.Counter(st.values())}")
