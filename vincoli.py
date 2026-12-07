"""Vincoli paesaggistici (D.Lgs. 42/2004, artt. 136, 142 e 157) dal SITAP del Ministero della Cultura.

Scarica dal servizio WFS pubblico del SITAP tutti gli strati dei vincoli e li salva in
dati/vincoli/<strato>.geojson.gz (WGS84). Poi calcola per ogni comune la quota di territorio sottoposta
a vincolo paesaggistico (unione di tutti gli strati poligonali) e il numero di vincoli puntuali e lineari:
dati/vincoli/vincoli_comuni.csv.

Il SITAP non è esaustivo (lo dichiara il Ministero): per un immobile preciso fa fede il piano paesaggistico
regionale e la verifica presso la Soprintendenza.
"""

import csv
import gzip
import hashlib
import json
import os
import re
import sys
import time
import xml.etree.ElementTree as ET

import requests
from shapely.geometry import shape
from shapely.ops import unary_union
from shapely.strtree import STRtree

WFS = [
    "https://sitap.cultura.gov.it/geoserver/sitap_ws_clone/wfs",
    "https://sitap.cultura.gov.it/geoserver/sitap_wms_bounce/wfs",
    "https://sitap.cultura.gov.it/geoserver/wfs",
    "http://sitap.beniculturali.it:8080/geoserver/apar.public/wfs",
    "http://sitap.beniculturali.it:8080/geoserver/wfs",
    "https://sitap.cultura.gov.it/geoserver/apar.public/wfs",
]
CONFINI = "https://raw.githubusercontent.com/addisfederico-web/istat-portale/main/dati/confini/comuni.geojson"
CARTELLA = os.path.join("dati", "vincoli")
STATO = os.path.join("dati", "stato.json")
PAGINA = 5000

sessione = requests.Session()
sessione.headers["User-Agent"] = "rischi-portale (GitHub Actions)"


def get(url, **kw):
    for tentativo in range(5):
        try:
            r = sessione.get(url, timeout=300, **kw)
            r.raise_for_status()
            return r
        except requests.RequestException as e:
            if tentativo == 4:
                print(f"  errore definitivo {url}: {e}")
                return None
            time.sleep(10 * (tentativo + 1))


def scopri_servizi():
    """Cerca nelle pagine e negli script del SITAP gli indirizzi dei servizi cartografici."""
    trovati = set()
    pagine = ["https://sitap.cultura.gov.it/", "https://sitap.cultura.gov.it/index.php"]
    visti = set()
    while pagine:
        p = pagine.pop()
        if p in visti or len(visti) > 40:
            continue
        visti.add(p)
        r = get(p)
        if r is None:
            continue
        testo = r.text
        for u in re.findall(r"""(?:src|href)=["']([^"']+\.js[^"']*)["']""", testo):
            pagine.append(requests.compat.urljoin(p, u))
        for u in re.findall(r"""(https?://[^"'\s<>)]+|/[A-Za-z0-9_./-]*(?:geoserver|wms|wfs|ows|mapserv|arcgis)[^"'\s<>)]*)""", testo, re.I):
            if re.search(r"geoserver|wms|wfs|ows|mapserv|arcgis", u, re.I):
                trovati.add(requests.compat.urljoin(p, u))
    for u in sorted(trovati):
        print(f"  servizio trovato: {u}")
    basi = set()
    for u in trovati:
        m = re.match(r"(.*?/(?:geoserver(?:/[^/?]+)?|cgi-bin/mapserv[^/?]*))(?:/|\?|$)", u)
        if m:
            basi.add(m.group(1).rstrip("/") + ("/wfs" if "geoserver" in m.group(1) else ""))
    return sorted(basi)


def capacita():
    """Tutti gli strati di tutti i servizi WFS raggiungibili (gli spazi di lavoro del SITAP sono più d'uno:
    vincoli nazionali, regioni con dati aggiornati, UNESCO). Ritorna [(base, nome, titolo)]."""
    tutti, visti = [], set()
    for base in WFS + [b for b in scopri_servizi() if b not in WFS]:
        r = get(base, params={"service": "WFS", "request": "GetCapabilities", "version": "2.0.0"})
        if r is None or b"FeatureType" not in r.content:
            print(f"WFS non disponibile: {base}")
            continue
        radice = ET.fromstring(r.content)
        strati = []
        for ft in radice.iter():
            if ft.tag.endswith("FeatureType"):
                nome = next((c.text for c in ft if c.tag.endswith("Name")), None)
                titolo = next((c.text for c in ft if c.tag.endswith("Title")), "")
                if nome:
                    strati.append((nome, titolo or ""))
        print(f"WFS {base}: {len(strati)} strati")
        for n, t in strati:
            print(f"  {n}: {t}")
            if n.split(":")[-1] not in visti:
                visti.add(n.split(":")[-1])
                tutti.append((base, n, t))
    return tutti


def scarica_strato(base, nome):
    elementi = []
    inizio = 0
    while True:
        r = get(base, params={"service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": nome,
                              "outputFormat": "application/json", "srsName": "EPSG:4326",
                              "count": PAGINA, "startIndex": inizio})
        if r is None:
            break
        try:
            pagina = r.json().get("features", [])
        except ValueError:
            print(f"  {nome}: risposta non JSON ({r.content[:200]!r})")
            break
        elementi.extend(pagina)
        if len(pagina) < PAGINA:
            break
        inizio += PAGINA
    return elementi


def main():
    os.makedirs(CARTELLA, exist_ok=True)
    stato = json.load(open(STATO, encoding="utf-8")) if os.path.exists(STATO) else {}
    strati = capacita()
    if not strati:
        print("SITAP non raggiungibile: nessun aggiornamento")
        return
    poligoni, altri = [], []
    for base, nome, titolo in strati:
        elementi = scarica_strato(base, nome)
        if not elementi:
            print(f"  {nome}: nessun elemento")
            continue
        slug = re.sub(r"[^a-z0-9]+", "_", nome.split(":")[-1].lower()).strip("_")
        dati = json.dumps({"type": "FeatureCollection", "features": elementi}, ensure_ascii=False,
                          separators=(",", ":")).encode()
        impronta = hashlib.sha256(dati).hexdigest()
        tipi = {(e.get("geometry") or {}).get("type") for e in elementi}
        print(f"  {nome}: {len(elementi)} elementi, geometrie {tipi}, campi {list((elementi[0].get('properties') or {}).keys())[:15]}")
        chiave = f"vincoli_{slug}"
        if stato.get(chiave, {}).get("sha256") != impronta:
            with gzip.GzipFile(os.path.join(CARTELLA, f"{slug}.geojson.gz"), "wb", mtime=0) as f:
                f.write(dati)
            stato[chiave] = {"fonte": f"{base} {nome}", "titolo": titolo, "elementi": len(elementi),
                             "sha256": impronta, "aggiornato": time.strftime("%Y-%m-%d")}
        for e in elementi:
            g = e.get("geometry")
            if not g:
                continue
            try:
                geom = shape(g)
            except Exception:
                continue
            if not geom.is_valid:
                geom = geom.buffer(0)
            (poligoni if geom.geom_type in ("Polygon", "MultiPolygon") else altri).append((slug, geom))

    print(f"Geometrie: {len(poligoni)} poligoni, {len(altri)} punti/linee")
    r = get(CONFINI)
    if r is None:
        sys.exit("Confini comunali non disponibili")
    comuni = [(f["properties"]["PRO_COM_T"], f["properties"]["COMUNE"], shape(f["geometry"]))
              for f in r.json()["features"]]
    albero_p = STRtree([g for _, g in poligoni]) if poligoni else None
    albero_a = STRtree([g for _, g in altri]) if altri else None
    righe = []
    for cod, nome, area in comuni:
        quota, n_pol, n_altri, strati_presenti = 0.0, 0, 0, set()
        if albero_p is not None:
            vicini = [poligoni[i] for i in albero_p.query(area)]
            dentro = [g.intersection(area) for s, g in vicini if g.intersects(area)]
            dentro = [g for g in dentro if not g.is_empty]
            n_pol = len(dentro)
            strati_presenti |= {s for s, g in vicini if g.intersects(area)}
            if dentro:
                quota = unary_union(dentro).area / area.area * 100
        if albero_a is not None:
            vicini = [altri[i] for i in albero_a.query(area)]
            inter = [(s, g) for s, g in vicini if g.intersects(area)]
            n_altri = len(inter)
            strati_presenti |= {s for s, _ in inter}
        righe.append([cod, nome, round(quota, 2), n_pol, n_altri, " ".join(sorted(strati_presenti))])
    righe.sort()
    with open(os.path.join(CARTELLA, "vincoli_comuni.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["codice_istat", "comune", "quota_territorio_vincolata", "vincoli_areali", "vincoli_puntuali_lineari",
                    "strati"])
        w.writerows(righe)
    with open(STATO, "w", encoding="utf-8") as f:
        json.dump(stato, f, ensure_ascii=False, indent=1)
    print(f"{len(righe)} comuni; esempio: {righe[:3]}")


if __name__ == "__main__":
    main()
