"""Probe 4: anonymous access, exactly as documented at data.gov.om/xyrsavg/authentication (no keys)."""
import requests
H = {"User-Agent": "Mozilla/5.0 reports-hub-probe", "Accept": "application/json"}
for p in ["/api/1.0/meta/dataset/OMAGLS2016/dimension/Country",
          "/api/1.0/meta/dataset/OMAGLS2016",
          "/api/1.0/meta/dataset/OMPOP2016",
          "/api/1.0/meta/dataset/OMPOP2016/dimension/Region"]:
    try:
        r = requests.get("https://data.gov.om" + p, headers=H, timeout=(15, 60))
        print(f"== {p} [{r.status_code}] {r.headers.get('content-type','')} {len(r.content)}b  www-auth={r.headers.get('www-authenticate')}")
        print("   " + r.text[:600].replace("\n", " "))
    except Exception as e:
        print("==", p, "ERR", type(e).__name__)
