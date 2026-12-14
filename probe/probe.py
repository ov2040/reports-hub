"""One-off probe: which NCSI data sources answer from GitHub, and what do they return."""
import json, requests, time
H = {"User-Agent": "Mozilla/5.0 reports-hub-probe", "Accept": "application/json, */*"}
T = [
 ("data.gov.om home", "https://data.gov.om/"),
 ("knoema dataset list", "https://data.gov.om/api/1.0/meta/dataset"),
 ("knoema sources", "https://data.gov.om/api/1.0/meta/source"),
 ("knoema search", "https://data.gov.om/api/1.0/search?query=population"),
 ("nsdp home", "https://nsdp.ncsi.gov.om/"),
 ("nsdp CPI xml", "https://nsdp.ncsi.gov.om/.%5CConsumerPriceIndex.xml"),
 ("ncsi publications api", "https://api.ncsi.gov.om/V1/publications/list"),
 ("ncsi site", "https://www.ncsi.gov.om/"),
 ("geo portal", "https://map.ncsi.gov.om/"),
 ("geo hub datasets v3", "https://map.ncsi.gov.om/api/v3/datasets?page[size]=5"),
 ("geo dcat feed", "https://map.ncsi.gov.om/api/feed/dcat-us/1.1.json"),
 ("geo search v2", "https://map.ncsi.gov.om/api/search/v1/collections/dataset/items?limit=5"),
]
out = {}
for name, url in T:
    t = time.time()
    try:
        if "publications/list" in url:
            r = requests.post(url, json={"pagesize": 2, "currentpage": 1, "searchstring": "", "is_frontend": True,
                              "sortorder": {"field": "created_at", "direction": "desc"},
                              "filter": {"type": "", "classification_id": "", "status": 1, "publication_status": "published"}},
                              headers=H, timeout=(15, 60))
        else:
            r = requests.get(url, headers=H, timeout=(15, 60))
        body = r.text
        res = {"status": r.status_code, "type": r.headers.get("content-type", ""), "bytes": len(r.content),
               "final_url": r.url, "head": body[:1500]}
        try:
            j = r.json()
            if isinstance(j, list):
                res["json_list_len"] = len(j); res["json_sample"] = j[:3]
            elif isinstance(j, dict):
                res["json_keys"] = list(j)[:20]
        except Exception:
            pass
    except Exception as e:
        res = {"error": f"{type(e).__name__}: {str(e)[:200]}"}
    res["secs"] = round(time.time() - t, 1)
    out[name] = res
    print(f"== {name} | {url}\n   {json.dumps({k: v for k, v in res.items() if k not in ('head', 'json_sample')}, ensure_ascii=False)}", flush=True)
json.dump(out, open("probe_result.json", "w"), ensure_ascii=False, indent=1)
