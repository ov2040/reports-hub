"""كتاب «الاستثمار الأجنبي» من المركز الوطني للإحصاء: جداوله الخمسون إلى marsad/lake/fi.json

الاستخدام: python3 marsad/books/foreign_investment.py ملف.pdf رابط_الملف_الرسمي
يحتاج pdfplumber وبرنامج pdftotext. حدود الخلايا من pdfplumber والنص من pdftotext، لأن الأول يُسقط الأرقام 1 و3 و4 في خط هذا الكتاب.
"""
import collections, html, json, re, subprocess, sys
import pdfplumber

PDF, URL = sys.argv[1], sys.argv[2]
FIRST, LAST = 22, 48
TITLES = {1: "المؤشرات العامة لمسح الاستثمار الأجنبي", 2: "إجمالي الاستثمار الأجنبي حسب النوع", 3: "إجمالي الاستثمار الأجنبي حسب النوع، نسبة التغير %", 4: "إجمالي الاستثمار الأجنبي حسب النوع، الأهمية النسبية %",
 5: "إجمالي الاستثمار الأجنبي حسب النشاط", 6: "إجمالي الاستثمار الأجنبي حسب النشاط، الأهمية النسبية %", 7: "الاستثمار الأجنبي المباشر حسب النشاط", 8: "الاستثمار الأجنبي المباشر حسب النشاط، الأهمية النسبية %",
 9: "الاستثمار الأجنبي المباشر حسب الدولة", 10: "الاستثمار الأجنبي المباشر حسب الدولة، الأهمية النسبية %", 11: "الاستثمار الأجنبي المباشر حسب الدولة والنشاط لعام 2025", 12: "الاستثمار الأجنبي المباشر حسب الدولة والنشاط لعام 2025، الأهمية النسبية %",
 13: "الاستثمار الأجنبي المباشر من دول مجلس التعاون", 14: "الاستثمار الأجنبي المباشر من دول مجلس التعاون، الأهمية النسبية %", 15: "الاستثمار الأجنبي المباشر من دول مجلس التعاون حسب النشاط لعام 2025",
 16: "الاستثمار الأجنبي المباشر في استخراج النفط والغاز حسب الدولة", 17: "الاستثمار الأجنبي المباشر في الوساطة المالية حسب الدولة", 18: "الاستثمار الأجنبي المباشر في الصناعة التحويلية حسب الدولة", 19: "الاستثمار الأجنبي المباشر في الأنشطة العقارية والإيجارية والمشاريع التجارية حسب الدولة",
 20: "الاستثمار الأجنبي المباشر في التجارة حسب الدولة", 21: "الاستثمار الأجنبي المباشر في النقل والتخزين والاتصالات حسب الدولة", 22: "الاستثمار الأجنبي المباشر في الإنشاءات حسب الدولة", 23: "الاستثمار الأجنبي المباشر في الفنادق والمطاعم حسب الدولة", 24: "الاستثمار الأجنبي المباشر في الأنشطة الأخرى حسب الدولة",
 25: "استثمارات الحافظة الأجنبية حسب النشاط", 26: "استثمارات الحافظة الأجنبية حسب الدولة", 27: "الاستثمارات الأجنبية الأخرى حسب النشاط", 28: "الاستثمارات الأجنبية الأخرى حسب النشاط، الأهمية النسبية %",
 29: "استثمارات الحافظة الأجنبية في مؤسسات الاستثمار الأجنبي المباشر حسب النشاط", 30: "الاستثمارات الأجنبية الأخرى في مؤسسات الاستثمار الأجنبي المباشر حسب النشاط", 31: "الاستثمارات الأجنبية الأخرى في مؤسسات الاستثمار الأجنبي المباشر حسب النشاط، الأهمية النسبية %",
 32: "الدخل المدفوع في مؤسسات الاستثمار الأجنبي", 33: "الدخل المدفوع في مؤسسات الاستثمار الأجنبي، الأهمية النسبية %", 34: "الاستثمارات العمانية في الخارج حسب النوع", 35: "الاستثمارات العمانية في الخارج حسب النوع، نسبة التغير %", 36: "الاستثمارات العمانية في الخارج حسب النوع، الأهمية النسبية %",
 37: "الاستثمارات العمانية المباشرة في الخارج حسب النشاط", 38: "الاستثمارات العمانية المباشرة في الخارج حسب النشاط، الأهمية النسبية %", 39: "الاستثمارات العمانية المباشرة في الخارج حسب الدولة", 40: "الاستثمارات العمانية المباشرة في الخارج حسب الدولة، الأهمية النسبية %",
 41: "الاستثمارات العمانية المباشرة في الخارج حسب الدولة والنشاط لعام 2025", 42: "الاستثمارات العمانية المباشرة في الخارج حسب الدولة والنشاط لعام 2025، الأهمية النسبية %", 43: "الدخل المستلم للاستثمارات العمانية في الخارج", 44: "معاملات الخدمات لمؤسسات الاستثمار الأجنبي مع غير المقيمين",
 45: "قائمة الدخل لمؤسسات الاستثمار الأجنبي حسب النشاط", 46: "قائمة الدخل لمؤسسات الاستثمار الأجنبي حسب النشاط، الأهمية النسبية %", 47: "العمالة في مؤسسات الاستثمار الأجنبي حسب النشاط والجنسية", 48: "العمالة في مؤسسات الاستثمار الأجنبي حسب النشاط والجنسية، الأهمية النسبية %",
 49: "الرواتب والأجور في مؤسسات الاستثمار الأجنبي حسب النشاط والجنسية", 50: "الرواتب والأجور في مؤسسات الاستثمار الأجنبي حسب النشاط والجنسية، الأهمية النسبية %"}
N = {"gross domestic product (gdp) at market prices": "الناتج المحلي الإجمالي بالأسعار الجارية", "foreign investment (fi)": "الاستثمار الأجنبي", "foreign direct investment (fdi)": "الاستثمار الأجنبي المباشر", "flows of foreign investments": "تدفقات الاستثمار الأجنبي",
 "flows of foreign direct investment (fdi)": "تدفقات الاستثمار الأجنبي المباشر", "dividends on fdi": "الأرباح الموزعة للمستثمرين الأجانب المباشرين", "reinvested earning of fdi": "الأرباح المعاد استثمارها للمستثمرين الأجانب المباشرين", "oman investment abroad": "الاستثمار العماني في الخارج", "oman direct investment abroad": "الاستثمار العماني المباشر في الخارج",
 "no. of employees in foreign investment enterprises": "عدد العمالة في مؤسسات الاستثمار الأجنبي", "wages & salaries in foreign investment enterprises": "الرواتب والأجور في مؤسسات الاستثمار الأجنبي", "fdi as a percentage (%) of fi": "نسبة الاستثمار الأجنبي المباشر من الاستثمار الأجنبي (%)",
 "flows of foreign investment as a per- centage (%) of gdp": "نسبة تدفقات الاستثمار الأجنبي من الناتج المحلي (%)", "flows of fdi as a percentage (%) of gdp": "نسبة تدفقات الاستثمار الأجنبي المباشر من الناتج المحلي (%)", "foreign portfolio investment (fpi)": "استثمارات الحافظة الأجنبية", "financial derivatives (fd)": "المشتقات المالية", "financial derivatives": "المشتقات المالية",
 "other foreign investment (ofi)": "استثمارات أجنبية أخرى", "total": "المجموع", "oil and gas exploration": "استخراج النفط والغاز", "financial intermediation": "الوساطة المالية", "manufacturing": "الصناعة التحويلية", "transport - storage & communication": "النقل والتخزين والاتصالات", "transport - storage and communications": "النقل والتخزين والاتصالات",
 "electricity and water": "الكهرباء والمياه", "real estate - renting and business activities": "الأنشطة العقارية والإيجارية وأنشطة المشاريع التجارية", "real estate - renting & business activities": "الأنشطة العقارية والإيجارية وأنشطة المشاريع التجارية", "real estate- renting and business activities": "الأنشطة العقارية والإيجارية وأنشطة المشاريع التجارية",
 "trade": "التجارة", "hotels and restaurants": "الفنادق والمطاعم", "construction": "الإنشاءات", "other": "أخرى", "others": "أخرى", "united kingdom": "المملكة المتحدة", "united states of america": "الولايات المتحدة الأمريكية", "kuwait": "الكويت", "china": "الصين", "united arab emirates": "الإمارات العربية المتحدة", "qatar": "قطر", "netherlands": "هولندا", "switzerland": "سويسرا",
 "kingdom of bahrain": "البحرين", "india": "الهند", "kingdom of saudi arabia": "المملكة العربية السعودية", "islamic republic of iran": "إيران", "lebanon": "لبنان", "mauritius": "موريشيوس", "singapore": "سنغافورة", "greece": "اليونان", "cayman islands": "جزر كايمان", "egypt": "مصر",
 "foreign direct investment (fdi) :-": "الاستثمار الأجنبي المباشر", "direct investment :-": "الاستثمار المباشر", "- dividends": "الأرباح", "- reinvested earnings": "المتحصلات المعاد استثمارها", "- interest": "الفائدة", "other investment :-": "استثمارات أخرى", "direct investment": "الاستثمار المباشر", "portfolio investment": "استثمارات الحافظة الأجنبية", "other investment": "استثمارات أخرى",
 "insurance services": "خدمات التأمين", "transportation services": "خدمات النقل", "royalties and license fees": "رسوم ومقابل حقوق الامتياز", "operational leasing": "خدمات التمويل التشغيلي", "communication services": "خدمات الاتصالات", "computer and software services": "خدمات الحاسب الآلي والبرامج", "construction services": "خدمات البناء والتشييد", "financial services": "خدمات مالية", "other business services": "خدمات تجارية أخرى"}
COL = [("net income", "صافي الدخل"), ("expenses", "المصروفات"), ("income", "الدخل"), ("non omani", "وافدون"), ("omani", "عمانيون"), ("inflow", "تدفقات للداخل"), ("outflow", "تدفقات للخارج"), ("flow", "تدفقات"), ("change", "نسبة التغير"),
       ("oil & gas", "استخراج النفط والغاز"), ("financial intermediation", "الوساطة المالية"), ("manufacturing", "الصناعة التحويلية"), ("transport", "النقل والتخزين والاتصالات"), ("real estate", "الأنشطة العقارية والإيجارية وأنشطة المشاريع التجارية"), ("trade", "التجارة"), ("hotels", "الفنادق والمطاعم"), ("construction", "الإنشاءات"), ("electricity", "الكهرباء والمياه"), ("other", "أخرى"), ("total", "الجملة")]
plain = lambda s: re.sub("[‎‏‪-‮⁦-⁩]", "", s)
en = lambda s: re.sub(r"\s+", " ", re.sub(r"[^\x20-\x7e]|\*", "", s or "")).strip()


def number(s):
    s = (s or "").replace(" ", "")
    if not re.fullmatch(r"-?[\d,]+(\.\d+)?", s):
        return None
    v = float(s.replace(",", ""))
    return v


def grids():
    bb = subprocess.run(["pdftotext", "-bbox", "-f", str(FIRST), "-l", str(LAST), PDF, "-"], capture_output=True, text=True, check=True).stdout
    pages = [[(float(a), float(b), float(c), float(d), plain(html.unescape(t))) for a, b, c, d, t in
              re.findall(r'<word xMin="([\d.-]+)" yMin="([\d.-]+)" xMax="([\d.-]+)" yMax="([\d.-]+)">(.*?)</word>', p)] for p in bb.split("<page ")[1:]]
    last = 0
    with pdfplumber.open(PDF) as pdf:
        for k, ws in enumerate(pages):
            page = pdf.pages[FIRST - 1 + k]
            for t in page.find_tables():
                if len(t.rows) < 3 or len(t.rows[0].cells) < 4:
                    continue
                g = []
                for r in t.rows:
                    row = []
                    for c in r.cells:
                        w = [x for x in ws if c and c[0] - 1 <= (x[0] + x[2]) / 2 <= c[2] + 1 and c[1] - 1 <= (x[1] + x[3]) / 2 <= c[3] + 1]
                        row.append(" ".join(x[4] for x in sorted(w, key=lambda x: (round(x[1] / 5), x[0]))) if c else None)
                    g.append(row)
                head = " ".join(x[4] for x in sorted((x for x in ws if t.bbox[1] - 75 < x[1] < t.bbox[1]), key=lambda x: (round(x[1] / 4), x[0])))
                nums = [int(n) for n in re.findall(r"Table\s*\(\s*(\d+)\s*\)", head)]
                last = nums[-1] if nums else last
                assert last, head
                yield last, FIRST + k, g


inds, order, checks, fails = {}, [], 0, []
col_sum = collections.defaultdict(list)
unknown = set()
parent = ""
for tn, page, g in grids():
    two = g[1][0] in (None, "")
    heads, year, sup = [], None, ""
    for j in range(1, len(g[0]) - 1):
        top = en(g[0][j]) if g[0][j] is not None else None
        low = en(g[1][j]) if two and g[1][j] is not None else ""
        if top is not None:
            sup = top
        y = re.search(r"20[12]\d", low) or re.search(r"20[12]\d", sup)
        text = (sup + " " + low).lower()
        lab = next((a for k, a in COL if k in text), "الجملة")
        heads.append((int(y[0]) if y else 2025, lab))
    for r in g[2 if two else 1:]:
        name = en(r[0])
        if not name or name.lower().startswith("provisional"):
            continue
        ar = N.get(re.sub(r"\s+", " ", name.lower()).strip())
        if not ar:
            unknown.add(name)
            continue
        # بنود فرعية بالاسم نفسه تحت «الاستثمار المباشر» و«استثمارات أخرى»
        if name.endswith(":-"):
            parent = ar
        elif name.startswith("- "):
            ar = f"{ar} ({parent})"
        key = (tn, ar, "")
        if key not in inds:
            inds[key] = {"table": f"t{tn}", "tnum": str(tn), "tar": TITLES[tn], "name": ar, "en": name, "unit": "", "cells": []}
            order.append(key)
        for (yr, lab), c in zip(heads, r[1:-1]):
            v = number(c)
            if v is None:
                continue
            inds[key]["cells"].append([yr * 100 + 99, str(yr), lab, v, f"page {page}", str(yr)])
            col_sum[(tn, page, tuple(map(str, g[0])), yr, lab)].append((ar, name, v))
assert not unknown, unknown
PEOPLE = {47}
for k in order:
    i, tn = inds[k], k[0]
    i["unit"] = "%" if "%" in i["tar"] or "(%)" in i["name"] else "" if tn in PEOPLE or "عدد العمالة" in i["name"] else "مليون ر.ع"
# فحص المجاميع المطبوعة: مجموع البنود = المجموع
ok = collections.defaultdict(list)
for (tn, page, _, yr, lab), v in col_sum.items():
    if tn in (1, 3, 12, 35, 32, 33, 42, 43) or lab == "نسبة التغير":
        continue
    tot = [x for x in v if x[0] == "المجموع"]
    if tot:
        s = sum(x[2] for x in v if x[0] != "المجموع")
        good = abs(s - tot[0][2]) <= max(0.06 * len(v), abs(tot[0][2]) * 0.0002)
        checks += 1
        ok[tn].append(good)
        if not good:
            fails.append((tn, page, yr, lab, round(s, 1), tot[0][2]))
for k in order:
    r = ok.get(k[0])
    inds[k]["verify"] = "official" if not r else "validated" if all(r) else "partial"
out = [inds[k] for k in order]
dupes = [(i["tnum"], i["name"]) for i in out if max(collections.Counter((c[0], c[2]) for c in i["cells"]).values()) > 1]
json.dump({"source": {"id": "fi", "name": "الاستثمار الأجنبي 2021–2025، الإصدار 20", "short": "الاستثمار الأجنبي", "group": "وطني", "link": URL, "page": True}, "inds": out},
          open("marsad/lake/fi.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
print(len({k[0] for k in order}), "جدولاً،", len(out), "بنداً،", sum(len(i["cells"]) for i in out), "رقماً؛ فحوص المجاميع:", checks - len(fails), "من", checks)
for f in fails:
    print("فرق:", f)
print("بنود متكررة الاسم في جدولها:", dupes)
