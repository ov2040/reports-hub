"""ترتيب العرض حتى لا يرى المستخدم المكرر. لا يُحذف أي رقم ولا تتغير أي قيمة.

  1. المؤشر المقسوم في الكتاب على صفحتين (2016–2020 ثم 2021–2025) يُعرض سلسلة واحدة تضم كل أرقامه.
  2. البند المطبوع في أكثر من جدول بالأرقام نفسها: يظهر مرة واحدة في النتائج، والنسخ الأخرى
     تبقى محفوظة وتُفتح من صفحته («البند نفسه في جداول أخرى»).
  3. عمود السنة في جدول التجارة بالنشرة يُسمى بفترته الصحيحة بعد التأكد من نسبة التغير المطبوعة.
"""
import collections, re

GENERIC = re.compile(r"^[-\s]*(ال)?(جمل[ةه]|[إا]جمال[يى]|مجموع)( العام)?\W*$")
CHANGE = re.compile(r"نسبة التغ")


def norm(s):
    s = re.sub(r"[ً-ْـ⁽⁾¹²³]", "", str(s or "").lower())
    s = re.sub(r"[أإآ]", "ا", s).replace("ى", "ي").replace("ة", "ه").replace("ھ", "ه")
    return re.sub(r"\s+", " ", re.sub(r"\(\d\)|[^؀-ۿa-z0-9%]", " ", s)).strip()


STOP = set("في من حسب على و او عدد اجمالي جمله مجموع الاجمالي الجمله المجموع قيمه".split())


def stems(*t):
    return {re.sub(r"^(وال|بال|لل|ال|و)", "", w)[:5] for x in t for w in norm(x).split() if len(w) > 2 and w not in STOP and not w.isdigit()}


def sig(v):
    return len(re.sub(r"\D", "", f"{abs(v):.4f}".rstrip("0").rstrip(".")).strip("0"))


def num(c):
    return isinstance(c[3], (int, float)) and not isinstance(c[3], bool)


def annual(c):
    return bool(c[0]) and c[0] % 100 == 99


def clean(inds):
    R = collections.OrderedDict(before=sum(len(i["cells"]) for i in inds), inds_before=len(inds))
    gone = {}  # معرّف محذوف -> المعرّف الباقي

    # عمود «2025» في جدول التجارة معناه نفس الفترة التراكمية من العام السابق: يُسمى باسمه بعد التأكد من نسبة التغير المطبوعة
    n = 0
    for i in inds:
        if i["src"] != "bul":
            continue
        cum = [c for c in i["cells"] if c[0] and not annual(c) and "نهاي" in norm(c[2]) and num(c)]
        yr = [c for c in i["cells"] if annual(c) and num(c)]
        pct = [c[3] for c in i["cells"] if CHANGE.search(c[2]) and num(c)]
        if len(yr) == 2 and cum and yr[0][0] == yr[1][0]:
            a = cum[0]
            for c in yr:
                if c[3] and any(abs((a[3] / c[3] - 1) * 100 - p) < 0.01 for p in pct):
                    c[0], c[1], c[2] = int(a[0]) - 100, re.sub(r"\d{4}", str(yr[0][0] // 100), a[1]), a[2]
                    n += 1
                    break
    R["relabelled"] = n

    # 2. صفحتا المؤشرات المتتاليتان
    pages = collections.defaultdict(list)
    for i in inds:
        m = re.fullmatch(r"YB p(\d+)", i["table"]) if i["src"] == "yb" else None
        if m:
            pages[int(m[1])].append(i)
    n = 0
    for p in sorted(pages):
        A, B = pages[p], pages.get(p + 1, [])
        ya, yb = {y for i in A for y in i["years"]}, {y for i in B for y in i["years"]}
        if not ya or not yb or not max(ya) == min(yb) - 1:
            continue
        key = lambda L: {(norm(x["name"]), [norm(z["name"]) for z in L[:k]].count(norm(x["name"]))): x for k, x in enumerate(L)}
        ka, kb = key(A), key(B)
        for k, b in kb.items():
            a = ka.get(k)
            # عدد مرات ورود الاسم يجب أن يتساوى في الصفحتين حتى لا يُخلط بندان بالاسم نفسه
            if a and sum(x[0] == k[0] for x in ka) == sum(x[0] == k[0] for x in kb):
                b["cells"] += a["cells"]
                b["years"] = [a["years"][0], b["years"][-1]] if a["years"] and b["years"] else b["years"]
                b["merged"] = True
                gone[a["id"]] = b["id"]
                n += 1
    R["series_joined"] = n
    inds = [i for i in inds if i["id"] not in gone]
    joined, dup = dict(gone), {}

    # 3. البند نفسه بالأرقام نفسها داخل المرجع الواحد
    sign, n, nc = collections.defaultdict(list), 0, 0
    for i in inds:
        t = {}
        for c in i["cells"]:
            if c[0] and num(c):
                t.setdefault(c[0], set()).add(round(c[3], 4))
        i["_v"] = t
        if t:
            sign[(i["src"], max(t), max(t[max(t)], key=abs))].append(i)
    for g in sign.values():
        g.sort(key=lambda i: (-len(i["cells"]), i["id"]))
        for x in range(len(g)):
            a = g[x]
            if a["id"] in dup:
                continue
            for b in g[x + 1:]:
                if b["id"] in dup:
                    continue
                va, vb = a["_v"], b["_v"]
                undated = any(not c[0] for c in b["cells"])
                inside = all(p in va and v <= va[p] for p, v in vb.items())  # كل أرقام b موجودة في a
                strong = sum(1 for v in vb.values() for z in v if sig(z) >= 4) >= 2 or any(sig(z) >= 6 for v in vb.values() for z in v)
                both = GENERIC.match(a["name"]) and GENERIC.match(b["name"])
                if a["table"] == b["table"]:  # داخل الجدول الواحد: المجاميع المتكررة فقط، فالبنود المختلفة قد تتساوى أرقامها
                    same = both
                else:
                    same = both or norm(a["name"]) == norm(b["name"]) or stems(a["name"], a["tar"]) & stems(b["name"]) or stems(b["name"], b["tar"]) & stems(a["name"])
                # لا يُحذف البند الواضح لصالح بند تتكرر فيه الفترة بقيم مختلفة (مثل الجاري والثابت معاً)
                amb = lambda i: max(collections.Counter((c[0], c[2]) for c in i["cells"] if c[0]).values()) > 1
                if inside and amb(a) and not amb(b):
                    continue
                if inside and strong and same and not undated:
                    dup[b["id"]] = a["id"]
                    a.setdefault("aka", []).append(b["name"] + " " + b["tar"])  # يُعثر عليه باسمه الآخر أيضاً
                    n, nc = n + 1, nc + len(b["cells"])
    R["repeat_inds"] = n
    for i in inds:
        i.pop("_v", None)
        i["ann"] = [c[3] for c in i["cells"] if annual(c) and num(c)]
        i["dup"] = dup.get(i["id"])
        same = [k for k, v in dup.items() if v == i["id"]]
        i["rel"] = same + sorted({joined.get(j, j) for j in i["rel"]} - {i["id"], *same})
    R["after"], R["inds_after"] = sum(len(i["cells"]) for i in inds), len(inds)
    assert R["after"] == R["before"], "لا يجوز أن يضيع أي رقم"
    return inds, R
