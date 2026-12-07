"""Vincoli paesaggistici e culturali (D.Lgs. 42/2004, artt. 10, 136, 142) dal SITAP del Ministero della Cultura.

Il SITAP pubblica in WFS gli strati dei vincoli regione per regione (spazi di lavoro sitap_ws_clone e
sitap_wms_bounce di https://sitap.cultura.gov.it/geoserver). Il lavoro è diviso per gruppo (regione, UNESCO, altri)
così da girare in parallelo:

  python vincoli.py --elenco                 scrive gruppi.json (gruppo -> strati) per la matrice del workflow
  python vincoli.py --gruppo lombardia       scarica gli strati del gruppo in dati/vincoli/strati/ e calcola,
                                             per ogni comune toccato, la quota di territorio vincolata per tipo
                                             (risultati/vincoli_<gruppo>.csv)
  python vincoli.py --unisci                 unisce i risultati in dati/vincoli/vincoli_comuni.csv

Il SITAP non è esaustivo (lo dichiara il Ministero): per un immobile preciso fanno fede il piano paesaggistico
regionale e la verifica presso la Soprintendenza.
"""

import argparse
import csv
import glob
import gzip
import json
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

import requests
from shapely.geometry import shape
from shapely.ops import unary_union
from shapely.strtree import STRtree

WFS = [
    "https://sitap.cultura.gov.it/geoserver/sitap_ws_clone/wfs",
    "https://sitap.cultura.gov.it/geoserver/sitap_wms_bounce/wfs",
]
CONFINI = "https://raw.githubusercontent.com/addisfederico-web/istat-portale/main/dati/confini/comuni.geojson"
CARTELLA = os.path.join("dati", "vincoli")
STRATI = os.path.join(CARTELLA, "strati")
PAGINA = 10000
MAX_FILE = 90_000_000

REGIONI = {
    "abruzzo": "abruzzo", "basilicata": "basilicata", "calabria": "calabria", "campania": "campania",
    "emiliaromagna": "emilia_romagna", "fvg": "friuli_venezia_giulia", "lazio": "lazio", "liguria": "liguria",
    "lombardia": "lombardia", "marche": "marche", "molise": "molise", "piemonte": "piemonte", "puglia": "puglia",
    "sardegna": "sardegna", "sicilia": "sicilia", "toscana": "toscana", "umbria": "umbria", "veneto": "veneto",
    "valledaosta": "valle_d_aosta", "trentino": "trentino_alto_adige", "unesco": "unesco",
}
# tipo di vincolo dal nome dello strato: prima la lettera dell'art. 142 comma 1 ("art_142_c_1_d_montagne",
# "art142_g_boschi", "142_c1_lett_m_..."), altrimenti le parole chiave (la prima che corrisponde)
LETTERA_142 = re.compile(r"142_(?:new_)?(?:c_?1_)?(?:lett_)?([a-im])(?![a-z0-9])")
TIPI_142 = {"a": "coste_142a", "b": "laghi_142b", "c": "fiumi_142c", "d": "montagne_142d", "e": "ghiacciai_142e",
            "f": "parchi_142f", "g": "boschi_142g", "h": "usi_civici_142h", "i": "zone_umide_142i",
            "m": "archeologico"}
TIPI = [
    ("unesco", r"unesco"),
    ("archeologico", r"archeo"),
    ("beni_culturali", r"art_?10|monument|archit|emergenze|rimembranza|alberi"),
    ("notevole_interesse_136", r"136|1497|138_141|bell(insieme|singole)|ddmm|cavita|centri_storici"),
    ("coste_142a", r"cost"),
    ("laghi_142b", r"lagh"),
    ("fiumi_142c", r"fium|corsi_acqua|acque_pubbliche"),
    ("montagne_142d", r"monti|montagn"),
    ("ghiacciai_142e", r"ghiacc|circhi"),
    ("parchi_142f", r"parc|riserv|aree_marine|naz_reg|protett"),
    ("boschi_142g", r"bosc|forest|incendiat"),
    ("usi_civici_142h", r"usi_civici"),
    ("zone_umide_142i", r"umide|ramsar"),
    ("vulcani_142l", r"vulcan"),
]
ESCLUSI = re.compile(r"^vw_tab_|base$|_base_|ambiti_paesaggio|geositi|curve|fiumi_base", re.I)

sessione = requests.Session()
sessione.headers["User-Agent"] = "rischi-portale (GitHub Actions)"


def get(url, tentativi=5, **kw):
    for t in range(tentativi):
        try:
            r = sessione.get(url, timeout=300, **kw)
            r.raise_for_status()
            return r
        except requests.RequestException as e:
            if t == tentativi - 1:
                print(f"  errore definitivo {url[:120]}: {e}")
                return None
            time.sleep(10 * (t + 1))


def gruppo_di(nome):
    base = nome.split(":")[-1].lower()
    for chiave in REGIONI:
        if base.startswith(chiave):
            return REGIONI[chiave]
    return "altro"


def tipo_di(nome):
    base = nome.split(":")[-1].lower()
    if "unesco" not in base:
        m = LETTERA_142.search(base)
        if m:
            return TIPI_142[m.group(1)]
    for tipo, regex in TIPI:
        if re.search(regex, base):
            return tipo
    return "altro"


def elenco():
    strati, visti = defaultdict(list), set()
    for base in WFS:
        r = get(base, params={"service": "WFS", "request": "GetCapabilities", "version": "2.0.0"})
        if r is None or b"FeatureType" not in r.content:
            print(f"WFS non disponibile: {base}")
            continue
        for ft in ET.fromstring(r.content).iter():
            if not ft.tag.endswith("FeatureType"):
                continue
            nome = next((c.text for c in ft if c.tag.endswith("Name")), None)
            if not nome or nome.split(":")[-1] in visti or ESCLUSI.search(nome.split(":")[-1]):
                continue
            visti.add(nome.split(":")[-1])
            strati[gruppo_di(nome)].append({"base": base, "nome": nome, "tipo": tipo_di(nome)})
    for g, ss in sorted(strati.items()):
        print(f"{g}: {len(ss)} strati")
        for s in ss:
            print(f"   {s['tipo']:24} {s['nome']}")
    with open("gruppi.json", "w") as f:
        json.dump(strati, f, indent=1)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"gruppi={json.dumps(sorted(strati))}\n")


def scarica(strato):
    elementi, inizio = [], 0
    while True:
        r = get(strato["base"], params={"service": "WFS", "version": "2.0.0", "request": "GetFeature",
                                        "typeNames": strato["nome"], "outputFormat": "application/json",
                                        "srsName": "EPSG:4326", "count": PAGINA, "startIndex": inizio})
        if r is None:
            return strato, None
        try:
            pagina = r.json().get("features", [])
        except ValueError:
            print(f"  {strato['nome']}: risposta non JSON")
            return strato, None
        elementi.extend(pagina)
        if len(pagina) < PAGINA:
            return strato, elementi
        inizio += PAGINA


def salva(slug, elementi):
    """GeoJSON compresso; oltre il limite di GitHub diviso in parti."""
    for vecchio in glob.glob(os.path.join(STRATI, f"{slug}.geojson.gz")) + \
            glob.glob(os.path.join(STRATI, f"{slug}_parte*.geojson.gz")):
        os.remove(vecchio)
    dati = json.dumps({"type": "FeatureCollection", "features": elementi}, ensure_ascii=False,
                      separators=(",", ":")).encode()
    compresso = gzip.compress(dati, mtime=0)
    if len(compresso) <= MAX_FILE:
        with open(os.path.join(STRATI, f"{slug}.geojson.gz"), "wb") as f:
            f.write(compresso)
        return 1
    parti = len(compresso) // MAX_FILE + 1
    passo = len(elementi) // parti + 1
    for k in range(parti):
        pezzo = json.dumps({"type": "FeatureCollection", "features": elementi[k * passo:(k + 1) * passo]},
                           ensure_ascii=False, separators=(",", ":")).encode()
        with open(os.path.join(STRATI, f"{slug}_parte{k + 1}.geojson.gz"), "wb") as f:
            f.write(gzip.compress(pezzo, mtime=0))
    return parti


def geometrie(elementi):
    out = []
    for e in elementi:
        g = e.get("geometry")
        if not g:
            continue
        try:
            geom = shape(g)
            if not geom.is_valid:
                geom = geom.buffer(0)
        except Exception:
            continue
        if not geom.is_empty:
            out.append(geom)
    return out


def gruppo(nome):
    with open("gruppi.json") as f:
        strati = json.load(f).get(nome, [])
    os.makedirs(STRATI, exist_ok=True)
    r = get(CONFINI)
    if r is None:
        sys.exit("Confini comunali non disponibili")
    comuni = [(f["properties"]["PRO_COM_T"], f["properties"]["COMUNE"], shape(f["geometry"]))
              for f in r.json()["features"]]
    comuni = [(c, n, g if g.is_valid else g.buffer(0)) for c, n, g in comuni]
    albero = STRtree([g for _, _, g in comuni])

    pezzi = defaultdict(lambda: defaultdict(list))  # comune -> tipo -> geometrie (aree)
    conteggi = defaultdict(lambda: defaultdict(int))  # comune -> tipo -> elementi puntuali/lineari
    riepilogo = []
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=4) as ex:
        for strato, elementi in ex.map(scarica, strati):
            if not elementi:
                riepilogo.append((strato["nome"], 0, 0))
                continue
            slug = re.sub(r"[^a-z0-9]+", "_", strato["nome"].split(":")[-1].lower()).strip("_")
            parti = salva(slug, elementi)
            geoms = geometrie(elementi)
            riepilogo.append((strato["nome"], len(elementi), parti))
            print(f"  {strato['tipo']:24} {strato['nome']}: {len(elementi)} elementi ({time.time() - t0:.0f} s)",
                  flush=True)
            for g in geoms:
                for i in albero.query(g):
                    cod, _, area = comuni[i]
                    if not g.intersects(area):
                        continue
                    if g.geom_type in ("Polygon", "MultiPolygon"):
                        inter = g.intersection(area)
                        if not inter.is_empty:
                            pezzi[cod][strato["tipo"]].append(inter)
                    else:
                        conteggi[cod][strato["tipo"]] += 1

    nomi = {c: (n, g.area) for c, n, g in comuni}
    os.makedirs("risultati", exist_ok=True)
    with open(os.path.join("risultati", f"vincoli_{nome}.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["codice_istat", "tipo", "quota_territorio", "elementi_areali", "elementi_puntuali_lineari"])
        for cod in sorted(set(pezzi) | set(conteggi)):
            tutti = []
            for tipo in sorted(set(pezzi[cod]) | set(conteggi[cod])):
                aree = pezzi[cod].get(tipo, [])
                quota = unary_union(aree).area / nomi[cod][1] * 100 if aree else 0.0
                tutti += aree
                w.writerow([cod, tipo, round(quota, 2), len(aree), conteggi[cod].get(tipo, 0)])
            quota_tot = unary_union(tutti).area / nomi[cod][1] * 100 if tutti else 0.0
            w.writerow([cod, "totale_areale", round(quota_tot, 2), len(tutti), sum(conteggi[cod].values())])
    with open(os.path.join("risultati", f"strati_{nome}.json"), "w") as f:
        json.dump(riepilogo, f)
    print(f"Gruppo {nome}: {len(strati)} strati, {len(set(pezzi) | set(conteggi))} comuni in {time.time() - t0:.0f} s")


def unisci():
    r = get(CONFINI)
    nomi = {f["properties"]["PRO_COM_T"]: f["properties"]["COMUNE"] for f in r.json()["features"]} if r else {}
    quote = defaultdict(dict)
    tipi = set()
    for f in sorted(glob.glob(os.path.join("risultati", "**", "vincoli_*.csv"), recursive=True)):
        with open(f, encoding="utf-8") as fh:
            for riga in csv.DictReader(fh):
                cod, tipo = riga["codice_istat"], riga["tipo"]
                q = float(riga["quota_territorio"])
                n = int(riga["elementi_areali"]) + int(riga["elementi_puntuali_lineari"])
                vecchio = quote[cod].get(tipo, (0.0, 0))
                # lo stesso comune può comparire in più gruppi (regione e UNESCO/altri): si tiene il massimo
                quote[cod][tipo] = (max(vecchio[0], q), vecchio[1] + n)
                tipi.add(tipo)
    tipi = ["totale_areale"] + sorted(t for t in tipi if t != "totale_areale")
    os.makedirs(CARTELLA, exist_ok=True)
    with open(os.path.join(CARTELLA, "vincoli_comuni.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["codice_istat", "comune"] + [f"quota_{t}" for t in tipi] + [f"n_{t}" for t in tipi])
        for cod in sorted(set(nomi) | set(quote)):
            w.writerow([cod, nomi.get(cod, "")] + [quote[cod].get(t, (0.0, 0))[0] for t in tipi]
                       + [quote[cod].get(t, (0.0, 0))[1] for t in tipi])
    strati = []
    for f in glob.glob(os.path.join("risultati", "**", "strati_*.json"), recursive=True):
        strati += json.load(open(f))
    with open(os.path.join(CARTELLA, "strati.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["strato", "tipo", "elementi", "file"])
        for nome, n, parti in sorted(strati):
            w.writerow([nome, tipo_di(nome), n, parti])
    print(f"{len(quote)} comuni con vincoli, {len(strati)} strati")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--elenco", action="store_true")
    ap.add_argument("--gruppo")
    ap.add_argument("--unisci", action="store_true")
    a = ap.parse_args()
    if a.elenco:
        elenco()
    elif a.gruppo:
        gruppo(a.gruppo)
    elif a.unisci:
        unisci()
