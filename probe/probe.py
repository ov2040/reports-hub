"""Probe 5 (approved by the user): anonymous data request for OMPOP2016, no keys."""
import requests
H = {"User-Agent": "Mozilla/5.0 reports-hub-probe", "Accept": "application/json"}
B = "https://data.gov.om"
def out(label, r):
    print(f"== {label} [{r.status_code}] {r.headers.get('content-type','')} {len(r.content)}b")
    print("   " + r.text[:1500].replace("\n", " "))
r = requests.get(f"{B}/api/1.0/data/OMPOP2016", params={"region": "1000000", "Frequencies": "A"}, headers=H, timeout=(15, 60)); out("GET data", r)
body = {"Dataset": "OMPOP2016", "Header": [{"DimensionId": "Time", "Members": [], "UiMode": "allData"}],
        "Stub": [{"DimensionId": "region", "Members": [1000000]}], "Filter": [], "Frequencies": ["A"]}
r = requests.post(f"{B}/api/1.0/data/pivot", json=body, headers=H, timeout=(15, 60)); out("POST pivot", r)
