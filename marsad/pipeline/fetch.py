"""Download the latest two Monthly Statistical Bulletins (Excel) and the latest Statistical Year Book (PDF)
from this repository's own archive (GitHub Releases), as listed in data/publications.json."""
import json, os, re, sys, urllib.request

WORK = os.environ.get("MARSAD_WORK", "marsad/work")
os.makedirs(f"{WORK}/files", exist_ok=True)
d = json.load(open("data/publications.json"))
pubs = next(v for v in d.values() if isinstance(v, list))


def archived(p, key):
    vs = (p.get("versions") or {}).get(key) or []
    return vs[-1].get("archive_url") if vs and vs[-1].get("archive_url") else None


bul = [p for p in pubs if re.search(r"monthly statistical bulletin", p["title_en"], re.I) and archived(p, "xls_ar")]
bul.sort(key=lambda p: p["created_at"], reverse=True)
yb = [p for p in pubs if re.search(r"year ?book", p["title_en"], re.I) and archived(p, "pdf_ar")]
yb.sort(key=lambda p: p["created_at"], reverse=True)
if len(bul) < 2 or not yb:
    sys.exit("not enough archived files")
plan = {"bulletin_new.xlsx": archived(bul[0], "xls_ar"), "bulletin_prev.xlsx": archived(bul[1], "xls_ar"),
        "yearbook.pdf": archived(yb[0], "pdf_ar")}

# --check: compare the archive files this build would use with the last build (marsad/state.json).
# Prints changed=true|false (for GitHub Actions) and downloads nothing.
STATE = "marsad/state.json"
if "--check" in sys.argv:
    try:
        last = json.load(open(STATE)).get("files")
    except (OSError, ValueError):
        last = None
    print(f"changed={'true' if last != plan else 'false'}")
    for name, url in plan.items():
        print(f"  {name}: {'same' if last and last.get(name) == url else 'NEW'} {url}", file=sys.stderr)
    sys.exit(0)

json.dump({"files": plan, "titles": {"bulletin_new": bul[0]["title_en"], "bulletin_prev": bul[1]["title_en"],
                                     "yearbook": yb[0]["title_en"]}},
          open(f"{WORK}/state.json", "w"), ensure_ascii=False, indent=1)
for name, url in plan.items():
    path = f"{WORK}/files/{name}"
    print("download", url)
    urllib.request.urlretrieve(url, path)
def official(p, key):
    return ((p.get("files") or {}).get(key) or {}).get("url", "")


json.dump({"bulletin_new": bul[0]["title_en"], "bulletin_prev": bul[1]["title_en"], "yearbook": yb[0]["title_en"],
           "urls": {"bulletin_xls": official(bul[0], "xls_ar"), "bulletin_pdf": official(bul[0], "pdf_ar"),
                    "yearbook_pdf": official(yb[0], "pdf_ar")}},
          open(f"{WORK}/sources.json", "w"), ensure_ascii=False)
