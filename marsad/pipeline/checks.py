"""Quality checks over extracted records: (1) items sum to their Total, (2) revisions between two issues."""
import json, re, sys
from collections import defaultdict

nov = json.load(open(sys.argv[1]))["records"]
oct_ = json.load(open(sys.argv[2]))["records"]

def key(x):
    return (x["table"], x["section_en"].strip(), x["item_en"].strip(), x.get("occ"), x.get("year"), x.get("month"),
            x.get("quarter"), x.get("sex"), x.get("nationality"), x["kind"], bool(x.get("cumulative")))

# 1) sum check: within table+section+column, non-total items vs the Total row
groups = defaultdict(list)
for x in nov:
    if x["kind"] != "value":
        continue
    groups[(x["table"], x["section_en"], x["header"])].append(x)
passed = failed = 0
fails = []
for g, rows in groups.items():
    tot = [r for r in rows if re.match(r"\s*total\b", r["item_en"], re.I)]
    items = [r for r in rows if not re.search(r"total|^\s*-|\d\.\d", r["item_en"], re.I)]
    if len(tot) != 1 or len(items) < 2 or "rate" in (rows[0]["unit"] or "").lower() or "%" in rows[0]["header"]:
        continue
    s = sum(r["value"] for r in items)
    t = tot[0]["value"]
    if abs(s - t) <= max(1.0, abs(t) * 0.005):
        passed += 1
    else:
        failed += 1
        fails.append({"table": g[0], "section": g[1], "column": g[2], "sum_items": round(s, 2), "total": round(t, 2)})

# 2) revisions between issues for the same period
on = {key(x): x for x in oct_ if x["kind"] == "value" and x.get("year")}
revs = []
shared = 0
for x in nov:
    if x["kind"] != "value" or not x.get("year"):
        continue
    o = on.get(key(x))
    if not o:
        continue
    shared += 1
    if abs(o["value"] - x["value"]) > 1e-6 * max(1, abs(x["value"])):
        revs.append({"table": x["table"], "table_ar": x["table_ar"], "item_en": x["item_en"], "item_ar": x["item_ar"],
                     "year": x.get("year"), "month": x.get("month"), "quarter": x.get("quarter"), "sex": x.get("sex"),
                     "nationality": x.get("nationality"),
                     "oct_issue": o["value"], "nov_issue": x["value"], "cell_oct": o["cell"], "cell_nov": x["cell"]})

out = {"sum_checks": {"passed": passed, "failed": failed, "failures": fails},
       "revisions": {"shared_values": shared, "revised": len(revs), "items": revs}}
json.dump(out, open(sys.argv[3], "w"), ensure_ascii=False, indent=1)
print(f"sum checks: {passed} passed, {failed} failed")
print(f"shared values between issues: {shared}, revised: {len(revs)}")
from collections import Counter
print(Counter(r["table"] for r in revs).most_common(10))
for f in fails[:8]:
    print("FAIL", f)
