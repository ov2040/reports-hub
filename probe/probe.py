"""Probe 2: what does data.gov.om (Knoema) actually give: dataset ids, metadata, data."""
import json, re, requests
H = {"User-Agent": "Mozilla/5.0 reports-hub-probe", "Accept": "application/json, */*"}
B = "https://data.gov.om"
def get(path, **kw):
    try:
        r = requests.get(B + path, headers=H, timeout=(15, 60), **kw)
        return r
    except Exception as e:
        print("   ERR", path, type(e).__name__); return None
def show(label, r, n=1200):
    if r is None: return
    print(f"== {label} [{r.status_code}] {r.headers.get('content-type','')} {len(r.content)}b {r.url}")
    print("   " + r.text[:n].replace("\n", " "))

ids = set()
for q in ["population", "gdp", "unemployment", "inflation", "السكان"]:
    r = get("/api/1.0/search", params={"query": q})
    if r is None or r.status_code != 200: continue
    t = r.text
    found = set(re.findall(r'"(?:datasetId|dataset|DatasetId|id)"\s*:\s*"([A-Za-z0-9_-]{5,12})"', t))
    print(f"== search {q}: ids {sorted(found)[:20]}")
    j = r.json()
    for k in ("searchPart", "dashboardContent", "terms", "keywordSearchInfo"):
        print(f"   {k}: {json.dumps(j.get(k), ensure_ascii=False)[:700]}")
    ids |= found

# home page: dataset ids in embeds / links
h = get("/")
if h is not None:
    print("== home links:", sorted(set(re.findall(r'href="(/[^"]{3,80})"', h.text)))[:60])
    ids |= set(re.findall(r'/resource/embed/([a-z0-9]{5,10})/', h.text))

print("== candidate ids:", sorted(ids)[:30])
for i in sorted(ids)[:6]:
    show(f"meta {i}", get(f"/api/1.0/meta/dataset/{i}"))
    show(f"data {i}", get(f"/api/1.0/data/{i}"), 600)
for p in ["/api/1.0/meta/dataset?client_id=", "/sitemap.xml", "/api/1.0/frontend/tags", "/atlas", "/data", "/api/1.0/data/details"]:
    show(p, get(p), 800)
