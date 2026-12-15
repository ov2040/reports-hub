"""يحوّل catalog.json إلى ملفات صغيرة تجعل صفحة البحث سريعة. مكتبات بايثون القياسية فقط.

  index.json    فهرس خفيف يُحمَّل أولاً: اسم كل مؤشر وآخر قيمه ومصدره
  d/<n>.json    تفاصيل المؤشرات، 240 في كل ملف، يُحمَّل منها ما يُفتح فقط
  numbers.json  كل القيم، يُحمَّل عند البحث برقم فقط
  about.json    محتوى صفحتي المصادر والمنهجية

لإضافة مصدر جديد (تقرير دولي مثلاً): ملف في marsad/lake/ بالشكل المشروح في marsad/README.md.
الاستخدام: python3 marsad/pipeline/build_index.py [مجلد الإخراج]
"""
import collections, glob, hashlib, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from clean import clean, norm, num, annual

IN = "site/marsad/catalog.json"
OUT = sys.argv[1] if len(sys.argv) > 1 else "site/marsad"
LAKE = os.environ.get("MARSAD_LAKE", "marsad/lake")
SHARD = 240
dump = lambda o, p: json.dump(o, open(p, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))

cat = json.load(open(IN, encoding="utf-8"))
L = cat["links"]
sources = [
    {"id": "bul", "name": L["bulletin"]["name"], "short": "النشرة الشهرية", "group": "وطني", "link": L["bulletin"]["xls"], "page": False},
    {"id": "yb", "name": L["yearbook"]["name"], "short": "الكتاب السنوي", "group": "وطني", "link": L["yearbook"]["pdf"], "page": True},
]
inds = cat["inds"]
ALL = list(inds)  # يشمل المصادر المخفية: تُستخدم للتحقق فقط
for f in sorted(glob.glob(os.path.join(LAKE, "*.json"))):
    d = json.load(open(f, encoding="utf-8"))
    s = d["source"]
    assert all(s.get(k) for k in ("id", "name", "short", "group", "link")), f"{f}: بيانات المصدر ناقصة"
    assert s["id"] not in [x["id"] for x in sources], f"{f}: معرّف المصدر مكرر"
    sources.append({**s, "page": bool(s.get("page"))})
    for i in d["inds"]:
        ys = sorted({int(c[0]) // 100 for c in i["cells"] if c[0]})
        inds.append({"src": s["id"], "tnum": "", "ten": "", "sec": "", "en": "", "unit": "", "note": "", "verify": "official", **i,
                     "id": len(inds), "years": [ys[0], ys[-1]] if ys else [], "rel": []})
SHOW = json.load(open("marsad/notes/sources.json", encoding="utf-8"))["show"]
hidden = [s["id"] for s in sources if not SHOW.get(s["id"], True)]
sources = [s for s in sources if s["id"] not in hidden]
inds = [i for i in inds if i["src"] not in hidden]
SI = {s["id"]: n for n, s in enumerate(sources)}

MONTHS = "يناير|فبراير|مارس|أبريل|ابريل|مايو|يونيو|يوينو|يوليو|إبريل|أغسطس|اغسطس|سبتمبر|أكتوبر|اكتوبر|نوفمبر|ديسمبر"
MON_EN = re.compile(r"^(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*\.?$", re.I)
MON_AR = "يناير فبراير مارس أبريل مايو يونيو يوليو أغسطس سبتمبر أكتوبر نوفمبر ديسمبر".split()
UNITLAB = re.compile(r"مليون ر\.?ع\.?|مليون ريال( عماني)?|[أا]لف ر\.?ع\.?|المبلغ ر\.ع|عدد\.|\(?0*000'?\)?|برميل|نقطة|جيجاوات ساعة|ميجاوات|سنة الاساس|Year|السنة|Grand|M\.?n\.?\s?R\.?\s?O\.?|000' R\.O|\bMW\b|نسبة التغير %$", re.I)
WHO = re.compile(r"عماني|وافد|ذكور|إناث")
PCT = re.compile(r"نسبة|النسبة|الوزن|الأوزان|%")


def flat(s):
    return re.sub(r"[ً-ْـ]", "", str(s or ""))


def label(b, tar):
    """تسمية التفصيل بلا وحدات ولا أسماء أشهر ولا تكرار لعنوان الجدول."""
    parts = []
    for p in re.split(r" · | – ", flat(b)):
        p = re.sub(r"\s+", " ", UNITLAB.sub("", p)).strip(" -–/()ـ")
        if re.fullmatch(rf"(?:{MONTHS})?|(ال)?(جملة|[إا]جمالي|مجموع)( العام)?|(تابع:? )?مؤشرات .*|معدل|عدد", p) or (tar and len(p) > 19 and flat(tar).startswith(p)):
            continue
        p = {"عماني": "عمانيون", "وافد": "وافدون"}.get(p, p)
        if p not in parts:
            parts.append(p)
    return " · ".join(parts)


def kind(c):
    """نوع الفترة: m شهر، q ربع، y سنة، s سنة دراسية، c تراكمي منذ يناير."""
    if re.fullmatch(r"\d{4}/\d{4}", c[1]):
        return "s"
    if c[0] % 1 or "نهاي" in flat(c[2]):
        return "c"
    return "q" if "الربع" in c[1] else "y" if c[0] % 100 == 99 else "m"


def headline(i, pick="", head=None):
    """سلسلة (فترة، قيمة) لأوضح رقم في المؤشر، من النوع نفسه. لا تُرجع شيئاً إذا لم يكن الرقم محدداً بوضوح."""
    cells = [c for c in i["cells"] if c[0] and isinstance(c[3], (int, float))]
    if head:
        cells = [c for c in cells if flat(c[2]).startswith(flat(head))]
        kinds = {id(c): "q" if "الربع" in c[1] else "m" for c in cells}
    else:
        cells = [c for c in cells if not PCT.search(flat(c[2])) and kind(c) != "c"] or [c for c in cells if not PCT.search(flat(c[2]))]
        kinds = {id(c): kind(c) for c in cells}
    if not cells:
        return None
    last = max(c[0] for c in cells)
    t = next(kinds[id(c)] for c in cells if c[0] == last)
    by = collections.defaultdict(list)
    for c in cells:
        if kinds[id(c)] == t:
            by[c[0]].append(c)
    one = all(len(v) == 1 for v in by.values())
    out, lab = [], ""
    for pk in sorted(by, reverse=True):
        v = by[pk]
        if pick:
            v = [c for c in v if label(c[2], i["tar"]) == pick]
        elif not one and not head:
            v = [c for c in v if not label(c[2], i["tar"])]
        elif one and pk == last:
            # تسمية العمود تظهر بجانب الرقم إذا كانت تصف المقياس (مثل: تدفقات، عدد الحوادث)
            lab = label(v[0][2], i["tar"])
            if not re.fullmatch(r"[\u0600-\u06ff ()·]{4,32}", lab) or re.search(r"مؤشرات|تابع|جدول|حسب|الشهر|^طن$|^ملم$|مليون", lab):
                lab = ""
        if v and len({c[3] for c in v}) == 1:
            out.append(v[0])
        elif pk == last:
            return None
    return {"t": t, "s": [x for c in out for x in (c[0], c[3])], "w": out[0][4], "b": lab or pick, "old": next(([c[0], c[4]] for c in out if i.get("merged") and c[4] != out[0][4]), None)}


def several(i):
    """كل أرقام آخر فترة بتسمياتها، للبند الذي له أكثر من رقم في الفترة نفسها: (النوع، الفترة، الصفحة، [(التسمية، القيمة)])."""
    cells = [c for c in i["cells"] if c[0] and isinstance(c[3], (int, float)) and kind(c) != "c"]
    if not cells:
        return None
    last = max(c[0] for c in cells)
    v = [(label(c[2], "") or "الجملة", c[3]) for c in cells if c[0] == last]
    if len(v) > 40 or len({a for a, _ in v}) < len(v):
        return None
    c = next(c for c in cells if c[0] == last)
    return kind(c), last, c[4], v


def unit(i, h):
    n, u = i["name"], i["unit"]
    if "%" in n:
        return "%"
    if re.search(r"\([^)]*(عدد|000|ر\.ع|سنة|لكل|دولار|كم)[^)]*\)", n) or "القياسي" in i["tar"] or u in ("عدد", "No.", "0"):
        return ""
    if u == "%" and h and max(map(abs, h["s"][1::2])) > 100:
        return "?"
    return u if u in ("%", "مليون ر.ع", "ألف ر.ع") or i["src"] not in ("yb", "bul") else "?"  # ?: لم تُقرأ الوحدة


def key(i):
    return hashlib.sha1("|".join((i["src"], i["tnum"] or i["tar"] or i["table"], i["sec"], i["name"], i["en"])).encode()).hexdigest()[:8]


def context(i):
    """عنوان بديل عندما لا يُقرأ عنوان الجدول: ترويسة الأعمدة، وإلا رقم الصفحة."""
    c = collections.Counter()
    for x in i["cells"]:
        for p in re.split(r" / |\|", flat(x[5] if len(x) > 5 else "")):
            p = re.sub(r"\s+", " ", UNITLAB.sub("", p)).strip(" -–/()")
            if len(p) > 12 and re.search(r"[\u0600-\u06ff]{3}", p) and not WHO.search(p):
                c[p] += 1
    if c:
        t = c.most_common(1)[0][0]
        return t if len(t) < 60 else t.rsplit(" ", 1)[0] + "…"
    return i["cells"][0][4].replace("page ", "صفحة ") if i["cells"] else ""


# عناوين جداول الكتاب السنوي وقطاعاتها من فهرسه المطبوع
TOC = json.load(open("marsad/notes/yb_toc.json", encoding="utf-8"))
TOCP = sorted((v[2], tuple(map(int, k.split("-"))), v) for k, v in TOC.items())
SECTORS = ["", "المناخ", "السكان", "الإسكان والعقار", "العمل", "الزراعة", "الأسماك", "النفط والغاز والمعادن", "الكهرباء والمياه", "المؤسسات والمنشآت", "التجارة الخارجية",
           "النقل", "الاتصالات والبريد", "الحسابات القومية", "المالية العامة", "البنوك والتأمين", "الأسعار", "الصحة", "التعليم", "الحماية الاجتماعية والسلامة", "الثقافة والإعلام", "السياحة", "الاستثمار"]


def printed(i):
    """(عنوان عربي، إنجليزي، رقم القطاع) للجدول كما في فهرس الكتاب."""
    if i["src"] != "yb":
        return i["tar"] or context(i), i["ten"], SECTORS.index(i["sector"]) if i.get("sector") in SECTORS else len(SECTORS) - 1 if i["src"] == "fi" else 0
    if i["tnum"]:
        return i["tar"], i["ten"], int(i["tnum"].split("-")[0])
    p = min(int(c[4].split()[1]) for c in i["cells"])
    ch = max((x for x in TOCP if x[0] <= p), key=lambda x: (x[0], x[1]))[1][0]
    return i["tar"], i["ten"], 18 if "التعليم" in i["tar"] else ch


tables, TI, units, rows, seen, numbers = [], {}, [""], [], collections.Counter(), []
plabs, blabs, labs, many = {}, {}, {}, 0
idx = lambda d, k: d.setdefault(k, len(d))
shards = collections.defaultdict(dict)
kept = []
raw = []
for i in inds:
    m = MON_EN.match(i["name"])
    if m and i["src"] != "bul":  # شهر مكتوب بالإنجليزية في الكتاب: يُعرض بالعربية
        i["en"], i["name"] = i["name"], MON_AR["jan feb mar apr may jun jul aug sep oct nov dec".split().index(m[1].lower())]
        m = None
    if m or (i["sec"].startswith("- %") and i["src"] == "bul"):
        continue  # صفوف مساعدة للرسوم البيانية في ملف النشرة، وليست مؤشرات
    raw.append(i)
raw, cleaning = clean(raw)
for i in raw:
    kept.append(i)
    tk = (i["src"], i["table"])
    if tk not in TI:
        TI[tk] = len(tables)
        a, e, sec = printed(i)
        tables.append([i["tnum"], a, e, i["verify"], i["note"], sec])
    h = headline(i)
    u = unit(i, h)
    if u not in units:
        units.append(u)
    k = key(i)
    seen[k] += 1
    if seen[k] > 1:
        k += "-" + str(seen[k])
    i["_k"] = k
    rows.append([i["id"], k, SI[i["src"]], i["name"], i["en"], TI[tk], i["sec"], units.index(u), i["years"], h["t"] if h else "", h["s"] if h else [], h["w"] if h else "", h["b"] if h else "", h["old"] if h and h["old"] else 0, " ".join(i.get("aka", [])), i["dup"] if i.get("dup") is not None else -1])
    m = None if h else several(i)
    if m:
        rows[-1].append([m[0], m[1], m[2], [x for a, v in m[3] for x in (idx(labs, a), v)]])
        many += 1
    cells = [[c[0], c[1], label(c[2], i["tar"]), c[3], c[4], c[5] if len(c) > 5 else "", kind(c) if c[0] else ""] for c in i["cells"]]
    shards[i["id"] // SHARD][i["id"]] = {"c": cells, "rel": i["rel"], "url": i.get("url", "")}
    for c in i["cells"]:
        if isinstance(c[3], (int, float)) and abs(c[3]) >= 10 or isinstance(c[3], float) and c[3] % 1:
            numbers.append([c[3], i["id"], idx(plabs, c[1]), idx(blabs, label(c[2], i["tar"]))])


def find(q, src, now=None):
    hits = [i for i in kept if i["src"] == src and i.get("dup") is None and i["name"] == q["name"]
            and (not q.get("table") or i["table"] == q["table"]) and (not q.get("title") or i["tar"] == q["title"]) and (not q.get("not") or q["not"] not in i["tar"]) and (not q.get("sec") or i["sec"] == q["sec"])]
    if q.get("with"):  # بند آخر في الجدول نفسه، للتمييز بين بنود متشابهة الاسم
        tb = {i["table"] for i in kept if i["src"] == src and i["name"] == q["with"]}
        hits = [i for i in hits if i["table"] in tb]
    if q.get("check"):  # السنوي في الكتاب يجب أن يطابق السنوي لنفس البند في النشرة
        ref = [c[3] for i in ALL if now and i["table"] == now["table"] and i["name"] == now["name"] for c in i["cells"] if annual(c) and num(c)]
        hits = [i for i in hits if (h := headline(i)) and any(abs(h["s"][1] - v) <= abs(v) * 0.0005 for v in ref)]
    return max(hits, key=lambda i: (i["years"][-1:] or [0], -i["id"])) if hits else None


quick, missed = [], []
for it in json.load(open("marsad/notes/quick_answers.json", encoding="utf-8"))["items"]:
    e = {"t": it["title"], "ask": it["ask"], "home": it.get("home", 0)}
    for part, src in (("now", "bul"), ("year", "yb")):
        q = it.get(part)
        src = (q or {}).get("src", src)
        if not q or src in hidden or src not in SI:
            continue
        i = find(q, src, it.get("now"))
        h = None
        if i and q.get("change") == "year":
            # التغير السنوي: يُقرأ من عمود المصدر، ويُقبل فقط إذا طابق حسابه من الرقمين
            s = headline(i)["s"]
            v = dict(zip(s[::2], s[1::2]))
            b = next((c[3] for c in i["cells"] if c[0] == s[0] - 100 and not PCT.search(flat(c[2]))), None)
            if b:
                calc = (v[s[0]] / b - 1) * 100
                c = next((c for c in i["cells"] if PCT.search(flat(c[2])) and abs(c[3] - calc) < 0.01), None)
                h = c and {"t": "m", "s": [s[0], c[3]], "w": c[4], "b": "مقارنة بالشهر نفسه من العام السابق"}
        elif i:
            h = headline(i, q.get("pick", ""), q.get("head"))
        if not h:
            missed.append(f"{it['title']} ({part})")
            continue
        e[part] = [i["id"], h["t"], h["s"], q["unit"], h["w"], h["b"], h.get("old") or 0]
    if "now" in e or "year" in e:
        quick.append(e)

cnt = collections.Counter(i["src"] for i in kept)
for s in sources:
    s["n"] = cnt[s["id"]]
    s["sum"] = os.path.exists(f"marsad/books/{s['id']}.summary.json")
os.makedirs(os.path.join(OUT, "d"), exist_ok=True)
for f in glob.glob(os.path.join(OUT, "d", "*.json")):
    os.remove(f)
for n, d in shards.items():
    dump(d, os.path.join(OUT, "d", f"{n}.json"))
dump({"built": cat["built"], "shard": SHARD, "sources": sources, "sectors": SECTORS, "units": units, "tables": tables, "quick": quick, "labs": list(labs), "rows": rows}, os.path.join(OUT, "index.json"))
dump({"p": list(plabs), "b": list(blabs), "n": numbers}, os.path.join(OUT, "numbers.json"))
# الملخصات المكتوبة للكتب الظاهرة
summaries = [json.load(open(f, encoding="utf-8")) for f in sorted(glob.glob("marsad/books/*.summary.json"))]
summaries = {s["id"]: s for s in summaries if s["id"] in SI}

# المكتبة: كل إصدار رصده «مستودع البيانات والتقارير»، للبحث بالعنوان. المصدر data/publications.json ويتحدث مع كل رصد.
lib, inside = [], {s["link"]: s["id"] for s in sources}
if os.path.exists("data/publications.json"):
    for p in json.load(open("data/publications.json", encoding="utf-8"))["publications"]:
        f = p["files"].get("pdf_ar") or p["files"].get("pdf_en") or next(iter(p["files"].values()), None)
        if not f or not f.get("url"):
            continue
        made = (p.get("published_date") or p.get("created_at") or "")[:10]
        t = re.sub(r"\s+", " ", p.get("title_ar") or p.get("title_en") or "").strip()
        ys = [int(y) for y in re.findall(r"(?:19|20)\d\d", t) if int(y) <= int(made[:4] or 2100)]
        lib.append([t, re.sub(r"\s+", " ", p.get("title_en") or ""), p.get("category_ar") or "", max(ys) if ys else int(made[:4] or 0), made, f["url"], inside.get(f["url"], "")])
    lib.sort(key=lambda x: (x[3], x[4]), reverse=True)
dump(lib, os.path.join(OUT, "library.json"))
dump({k: cat[k] for k in ("built", "links", "yb", "revisions", "review")} | {"cleaning": cleaning, "summaries": summaries, "library": len(lib), "cells": sum(len(i["cells"]) for i in kept), "notes": [t for t in cat["tables"] if t["note"]]}, os.path.join(OUT, "about.json"))
print(f"{len(rows)} مؤشراً من {len(sources)} مصادر؛ {sum(bool(r[10]) for r in rows)} برقم مباشر، و{many} بعدة أرقام مباشرة؛ {len(quick)} إجابة شائعة")
print("ترتيب العرض:", dict(cleaning))
if missed:
    print("تنبيه: إجابات شائعة لم تُطابق المصدر:", "، ".join(missed))
