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

import requests
import shapely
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
    solo = [g.strip() for g in os.environ.get("SOLO", "").split(",") if g.strip()]
    if solo:
        strati = {g: v for g, v in strati.items() if g in solo}
        print(f"Solo: {sorted(strati)}")
    with open("gruppi.json", "w") as f:
        json.dump(strati, f, indent=1)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"gruppi={json.dumps(sorted(strati))}\n")


MAX_PAGINA_BYTE = 200_000_000
MAX_VERTICI = 200_000
SEMPLIFICA = 0.00001  # gradi, circa 1 m  # pagine più grandi (strati con geometrie enormi) si richiedono più piccole


def rss_mb():
    try:
        with open("/proc/self/status") as f:
            return next(int(r.split()[1]) for r in f if r.startswith("VmRSS")) / 1024
    except (OSError, StopIteration):
        return 0


TROPPO_GRANDE = object()


def pagina(strato, inizio, quanti):
    """Una richiesta WFS. Restituisce gli elementi (dizionari GeoJSON), TROPPO_GRANDE se la risposta supera
    MAX_PAGINA_BYTE (va divisa) o None in caso di errore definitivo."""
    params = {"service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": strato["nome"],
              "outputFormat": "application/json", "srsName": "EPSG:4326", "count": quanti, "startIndex": inizio}
    for t in range(5):
        try:
            with sessione.get(strato["base"], params=params, timeout=(30, 900), stream=True) as r:
                r.raise_for_status()
                byte, parti = 0, []
                for c in r.iter_content(1 << 20):
                    byte += len(c)
                    if byte > MAX_PAGINA_BYTE and quanti > 1:
                        return TROPPO_GRANDE
                    parti.append(c)
            return json.loads(b"".join(parti)).get("features", [])
        except (requests.RequestException, ValueError) as e:
            if t == 4:
                print(f"  errore definitivo {strato['nome']} da {inizio}: {e}")
                return None
            time.sleep(10 * (t + 1))


def in_geometrie(feat):
    """Dizionari GeoJSON -> (geometria shapely, proprietà), subito: i dizionari occupano ~7 volte il testo."""
    out = []
    for e in feat:
        g = e.get("geometry")
        if not g:
            continue
        try:
            geom = shape(g)
            # alcuni strati hanno poligoni con milioni di vertici (boschi della Basilicata: 105 MB per un
            # solo elemento): semplificati a ~1 m, irrilevante per le quote
            if shapely.get_num_coordinates(geom) > MAX_VERTICI:
                geom = shapely.simplify(geom, SEMPLIFICA, preserve_topology=True)
            if not geom.is_valid:
                geom = shapely.make_valid(geom)
        except Exception:  # noqa: BLE001
            continue
        if not geom.is_empty:
            out.append((geom, e.get("properties") or {}))
    return out


def scarica(strato):
    """Elementi dello strato come (geometria shapely, proprietà). Le pagine troppo grandi si dividono e ogni
    pezzo si converte subito: in memoria non resta mai il GeoJSON di più di una pagina."""
    elementi = []
    da_fare = [(0, PAGINA, True)]  # (inizio, quanti, ultima pagina dello strato?)
    while da_fare:
        inizio, quanti, aperta = da_fare.pop(0)
        feat = pagina(strato, inizio, quanti)
        if feat is None:
            return strato, None
        if feat is TROPPO_GRANDE:
            meta = max(1, quanti // 4)
            print(f"  {strato['nome']}: pagina da {inizio} oltre {MAX_PAGINA_BYTE // 1_000_000} MB, "
                  f"la divido ({quanti} -> {meta})", flush=True)
            pezzi = [(k, min(meta, inizio + quanti - k), False) for k in range(inizio, inizio + quanti, meta)]
            if aperta:  # dopo l'ultimo pezzo lo strato può continuare
                pezzi.append((inizio + quanti, PAGINA, True))
            da_fare = pezzi + da_fare
            continue
        n = len(feat)
        elementi.extend(in_geometrie(feat))
        del feat
        print(f"  {strato['nome']}: {len(elementi)} elementi, memoria del processo {rss_mb():.0f} MB", flush=True)
        if n < quanti:
            # pagina incompleta: lo strato è finito, i pezzi successivi già in coda sarebbero vuoti
            da_fare = [d for d in da_fare if d[0] < inizio]
            if aperta:
                break
        elif aperta:
            da_fare.insert(0, (inizio + quanti, PAGINA, True))
    return strato, elementi


def salva(slug, elementi):
    """GeoJSON compresso scritto un elemento alla volta; oltre il limite di GitHub diviso in parti."""
    import shapely
    for vecchio in glob.glob(os.path.join(STRATI, f"{slug}.geojson.gz")) + \
            glob.glob(os.path.join(STRATI, f"{slug}_parte*.geojson.gz")):
        os.remove(vecchio)
    parti, k, f, scritti = 0, 0, None, 0

    def apri(n):
        nome = os.path.join(STRATI, f"{slug}_parte{n}.geojson.gz")
        g = gzip.GzipFile(nome, "wb", mtime=0)
        g.write(b'{"type":"FeatureCollection","features":[')
        return nome, g

    nome, f = apri(1)
    parti = 1
    primo = True
    for geom, prop in elementi:
        riga = ('{"type":"Feature","properties":' + json.dumps(prop, ensure_ascii=False, separators=(",", ":"))
                + ',"geometry":' + shapely.to_geojson(geom) + "}").encode()
        f.write((b"" if primo else b",") + riga)
        primo = False
        if f.fileobj.tell() > MAX_FILE:
            f.write(b"]}")
            f.close()
            parti += 1
            nome, f = apri(parti)
            primo = True
    f.write(b"]}")
    f.close()
    if parti == 1:  # un solo file: nome senza "_parte1"
        os.replace(nome, os.path.join(STRATI, f"{slug}.geojson.gz"))
    return parti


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
    # uno strato alla volta: alcuni (es. boschi della Basilicata) superano i 2 GB di GeoJSON
    if True:
        for strato, elementi in map(scarica, strati):
            if not elementi:
                riepilogo.append((strato["nome"], 0, 0))
                continue
            slug = re.sub(r"[^a-z0-9]+", "_", strato["nome"].split(":")[-1].lower()).strip("_")
            parti = salva(slug, elementi)
            geoms = [g for g, _ in elementi]
            riepilogo.append((strato["nome"], len(elementi), parti))
            print(f"  {strato['tipo']:24} {strato['nome']}: {len(elementi)} elementi ({time.time() - t0:.0f} s)",
                  flush=True)
            for g in geoms:
                for i in albero.query(g):
                    cod, _, area = comuni[i]
                    if not g.intersects(area):
                        continue
                    if g.geom_type in ("Polygon", "MultiPolygon", "GeometryCollection"):
                        # prima il ritaglio rettangolare (veloce), poi l'intersezione col confine comunale
                        inter = shapely.clip_by_rect(g, *area.bounds).intersection(area)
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
    """Riepilogo nazionale dai risultati per gruppo. I risultati di ogni gruppo restano in dati/vincoli/gruppi/:
    un gruppo non rielaborato (o fallito) in questa esecuzione mantiene i valori precedenti."""
    import shutil
    gruppi_dir = os.path.join(CARTELLA, "gruppi")
    os.makedirs(gruppi_dir, exist_ok=True)
    for f in glob.glob(os.path.join("risultati", "**", "vincoli_*.csv"), recursive=True) + \
            glob.glob(os.path.join("risultati", "**", "strati_*.json"), recursive=True):
        shutil.copy(f, gruppi_dir)
    r = get(CONFINI)
    nomi = {f["properties"]["PRO_COM_T"]: f["properties"]["COMUNE"] for f in r.json()["features"]} if r else {}
    quote = defaultdict(dict)
    tipi = set()
    for f in sorted(glob.glob(os.path.join(gruppi_dir, "vincoli_*.csv"))):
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
    for f in glob.glob(os.path.join(gruppi_dir, "strati_*.json")):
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
