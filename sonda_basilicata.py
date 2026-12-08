"""Sonda temporanea: SITAP risponde da GitHub? direttamente e tramite proxy italiani."""
import requests
U = "https://sitap.cultura.gov.it/geoserver/sitap_ws_clone/wfs?service=WFS&request=GetCapabilities&version=2.0.0"
for nome, u in [("sitap", U), ("cultura.gov.it", "https://cultura.gov.it/"), ("google", "https://www.google.com/")]:
    try:
        r = requests.get(u, timeout=(10, 30)); print("diretto", nome, r.status_code, len(r.content))
    except requests.RequestException as e:
        print("diretto", nome, type(e).__name__)
righe = requests.get("https://cdn.jsdelivr.net/gh/proxifly/free-proxy-list@main/proxies/countries/IT/data.txt", timeout=60).text.split()
print(len(righe), "proxy")
ok = 0
for p in righe[:150]:
    p = p.replace("socks5://", "socks5h://")
    try:
        r = requests.get(U, proxies={"http": p, "https": p}, timeout=(8, 40))
        print(p, r.status_code, len(r.content), r.text[:80].replace("\n", " "))
        if r.status_code == 200 and b"FeatureType" in r.content:
            ok += 1
            if ok >= 2:
                break
    except requests.RequestException as e:
        pass
print("proxy funzionanti:", ok)
