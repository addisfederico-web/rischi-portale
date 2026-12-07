"""Sonda temporanea: dimensioni dello strato boschi della Basilicata e memoria usata."""
import json, resource, time
import requests
from shapely.geometry import shape
B = "https://sitap.cultura.gov.it/geoserver/sitap_ws_clone/wfs"
N = "sitap_ws_clone:BASILICATA_art142_g_boschi"
r = requests.get(B, params={"service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": N,
                            "resultType": "hits"}, timeout=300)
print(r.text[:400])
t = time.time()
r = requests.get(B, params={"service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": N,
                            "outputFormat": "application/json", "srsName": "EPSG:4326", "count": 10000,
                            "startIndex": 0}, timeout=1800, stream=True)
n = 0
with open("/tmp/b.json", "wb") as f:
    for c in r.iter_content(1 << 20):
        f.write(c); n += len(c)
print(f"{n/1e6:.0f} MB in {time.time()-t:.0f} s")
fe = json.load(open("/tmp/b.json"))["features"]
print(len(fe), "elementi; RSS MB", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
v = sorted(((len(json.dumps(e["geometry"])), i) for i, e in enumerate(fe)), reverse=True)[:5]
print("geometrie più grandi (caratteri):", v)
g = shape(fe[v[0][1]]["geometry"]); print(g.geom_type, len(getattr(g, "geoms", [g])), g.is_valid)
print("RSS MB", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
