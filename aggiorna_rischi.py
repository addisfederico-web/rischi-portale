"""Rischi e territorio per comune.

Parti (eseguibili singolarmente: python aggiorna_rischi.py sismica suolo idrogeo):
  sismica  classificazione sismica dei comuni (zone 1-4) - Dipartimento della Protezione Civile
  suolo    consumo di suolo per comune, serie storica - ISPRA / SNPA
  idrogeo  indicatori di pericolosità e rischio frane e alluvioni per comune
           (aree, popolazione, famiglie, edifici, imprese e beni culturali esposti) - ISPRA IdroGEO
  radon    concentrazione media di radon nelle abitazioni per comune - ISIN (SINRAD)
  rifiuti  produzione di rifiuti urbani e raccolta differenziata per comune, dal 2010 - ISPRA Catasto rifiuti

Ogni parte riscrive i file solo se la fonte è cambiata (impronta SHA-256 in dati/stato.json).
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import sys
import time
from datetime import date
from pathlib import Path

import requests

DATI = Path("dati")
STATO_PATH = DATI / "stato.json"
S = requests.Session()
S.headers["User-Agent"] = "Mozilla/5.0 (X11; Linux x86_64) dati-comuni/1.0"


def get(url: str, tentativi: int = 4, **kw) -> requests.Response | None:
    for n in range(tentativi):
        try:
            r = S.get(url, timeout=kw.pop("timeout", 180), **kw)
            if r.status_code == 200:
                return r
            print(f"  HTTP {r.status_code} {url}")
            if r.status_code == 404:
                return None
        except requests.RequestException as e:
            print(f"  errore {str(e)[:150]}")
        time.sleep(5 * (n + 1))
    return None


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def scrivi(path: Path, head, righe) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(head)
        n = 0
        for r in righe:
            w.writerow(r)
            n += 1
    return n


# ------------------------------------------------------------ classificazione sismica
DPC_PAGINA = "https://rischi.protezionecivile.gov.it/it/sismico/attivita/classificazione-sismica/"


def sismica(stato: dict) -> None:
    r = get(DPC_PAGINA)
    if r is None:
        raise RuntimeError("pagina DPC non raggiungibile")
    testo = r.text.replace("\\/", "/").replace("\\u002F", "/")
    link = sorted(set(re.findall(r'(?:https?://[^"\'\s<>]+|/[^"\'\s<>]+)\.(?:csv|xlsx)', testo)))
    link = [l for l in link if "sismic" in l.lower() or "classific" in l.lower()] or link
    if not link:
        raise RuntimeError("link al file della classificazione non trovato nella pagina DPC")
    url = link[-1] if link[-1].startswith("http") else "https://rischi.protezionecivile.gov.it" + link[-1]
    print(f"  file: {url}")
    f = get(url)
    if f is None:
        raise RuntimeError(f"download fallito {url}")
    impronta = sha(f.content)
    if stato.get("sismica", {}).get("sha256") == impronta:
        print("sismica: invariata")
        return
    if url.endswith(".xlsx"):
        import openpyxl
        ws = openpyxl.load_workbook(io.BytesIO(f.content), read_only=True).worksheets[0]
        righe = [["" if c is None else str(c).strip() for c in row] for row in ws.iter_rows(values_only=True)]
    else:
        t = f.content.decode("utf-8-sig", "replace") if b"\xc3" in f.content[:5000] else f.content.decode("cp1252", "replace")
        sep = ";" if t.count(";") > t.count(",") else ","
        righe = [[c.strip() for c in x] for x in csv.reader(io.StringIO(t), delimiter=sep)]
    righe = [x for x in righe if any(x)]
    inizio = next(i for i, x in enumerate(righe) if any(re.search(r"istat|comune", c, re.I) for c in x))
    head = [re.sub(r"[^a-z0-9]+", "_", c.lower()).strip("_") for c in righe[inizio]]
    corpo = [x for x in righe[inizio + 1:] if len(x) >= len(head) // 2]
    for i, h in enumerate(head):
        if "istat" in h:
            for x in corpo:
                if i < len(x) and x[i].isdigit():
                    x[i] = x[i].zfill(6)
    n = scrivi(DATI / "classificazione_sismica.csv", head, corpo)
    stato["sismica"] = {"url": url, "sha256": impronta, "righe": n, "aggiornato": str(date.today())}
    print(f"sismica: {n} righe")


# ------------------------------------------------------------ consumo di suolo
ISPRA_PAGINA = "https://www.isprambiente.gov.it/it/attivita/suolo-e-territorio/suolo/il-consumo-di-suolo/i-dati-sul-consumo-di-suolo"


def suolo(stato: dict) -> None:
    import openpyxl
    r = get(ISPRA_PAGINA)
    if r is None:
        raise RuntimeError("pagina ISPRA non raggiungibile")
    link = sorted(set(re.findall(r'href="([^"]+\.xlsx)"', r.text)))
    link = [l for l in link if "suolo" in l.lower()]
    if not link:
        raise RuntimeError("nessun file xlsx del consumo di suolo nella pagina ISPRA")
    url = link[-1]
    f = get(url, timeout=600)
    if f is None:
        raise RuntimeError(f"download fallito {url}")
    impronta = sha(f.content)
    if stato.get("suolo", {}).get("sha256") == impronta:
        print("suolo: invariato")
        return
    wb = openpyxl.load_workbook(io.BytesIO(f.content), read_only=True, data_only=True)
    scritti = []
    for ws in wb.worksheets:
        righe = [["" if c is None else str(c).strip() for c in row] for row in ws.iter_rows(values_only=True)]
        righe = [x for x in righe if any(x)]
        if len(righe) < 50:
            continue  # fogli di note o riepiloghi nazionali
        i_h = next((i for i, x in enumerate(righe[:15]) if sum(1 for c in x if c) >= 3 and
                    any(re.search(r"pro_?com|istat|comun|provinc|region", c, re.I) for c in x)), 0)
        head = [re.sub(r"[^a-z0-9]+", "_", c.lower()).strip("_") or f"col{j}" for j, c in enumerate(righe[i_h])]
        nome = re.sub(r"[^a-z0-9]+", "_", ws.title.lower()).strip("_")
        n = scrivi(DATI / "consumo_suolo" / f"{nome}.csv", head, righe[i_h + 1:])
        scritti.append(f"{nome} ({n})")
    stato["suolo"] = {"url": url, "sha256": impronta, "fogli": scritti, "aggiornato": str(date.today())}
    print(f"suolo: {', '.join(scritti)}")


# ------------------------------------------------------------ IdroGEO
IDROGEO = "https://idrogeo.isprambiente.it/api/pir/comuni"


def idrogeo(stato: dict) -> None:
    ultimo = stato.get("idrogeo", {}).get("aggiornato")
    if ultimo and (date.today() - date.fromisoformat(ultimo)).days < 90 and not os.environ.get("FORZA"):
        print(f"idrogeo: aggiornato il {ultimo}, prossimo controllo dopo 90 giorni")
        return
    r = get(IDROGEO, timeout=300)
    if r is None:
        raise RuntimeError("elenco comuni IdroGEO non disponibile")
    elenco = r.json()
    if os.environ.get("IDROGEO_LIMITE"):  # solo per prove
        elenco = elenco[: int(os.environ["IDROGEO_LIMITE"])]
    righe, campi = [], []
    for i, c in enumerate(elenco):
        d = get(f"{IDROGEO}/{c['uid']}", tentativi=3)
        time.sleep(0.25)
        if d is None:
            continue
        x = d.json()
        piatti = {k: v for k, v in x.items() if isinstance(v, (int, float)) and k not in ("uid", "osmid")}
        for k in piatti:
            if k not in campi:
                campi.append(k)
        righe.append((str(c["uid"]).zfill(6), x.get("nome", c.get("nome", "")),
                      (c.get("breadcrumb") or [{}] * 3)[2].get("name", ""), piatti))
        if i % 1000 == 0:
            print(f"  idrogeo {i}/{len(elenco)}", flush=True)
    if len(righe) < 0.9 * len(elenco):
        raise RuntimeError(f"idrogeo: solo {len(righe)}/{len(elenco)} comuni, file non sovrascritto")
    n = scrivi(DATI / "idrogeo_comuni.csv", ["codice_istat", "comune", "sigla_provincia"] + campi,
               ([a, b, p] + [v.get(k, "") for k in campi] for a, b, p, v in sorted(righe)))
    stato["idrogeo"] = {"comuni": n, "campi": len(campi), "aggiornato": str(date.today())}
    print(f"idrogeo: {n} comuni, {len(campi)} indicatori")



# ------------------------------------------------------------ rifiuti e raccolta differenziata
RIFIUTI = "https://www.catasto-rifiuti.isprambiente.it/get/getDettaglioComunale.csv.php?aa={anno}"


def rifiuti(stato: dict) -> None:
    st = stato.setdefault("rifiuti", {})
    ultimo = date.today().year - 1
    for anno in range(2010, ultimo + 1):
        out = DATI / "rifiuti" / f"rifiuti_{anno}.csv"
        if out.exists() and str(anno) in st and anno < ultimo - 1:
            continue  # gli ultimi due anni si ricontrollano (ISPRA rivede i dati)
        r = get(RIFIUTI.format(anno=anno), tentativi=2)
        if r is None or len(r.content) < 10000:
            continue
        impronta = sha(r.content)
        if out.exists() and st.get(str(anno), {}).get("sha256") == impronta:
            continue
        t = r.content.decode("cp1252", errors="replace")
        righe = [x for x in csv.reader(io.StringIO(t), delimiter=";") if any(c.strip() for c in x)]
        i_h = next(i for i, x in enumerate(righe) if x and x[0].strip().lower().startswith("istat"))
        head = [re.sub(r"[^a-z0-9]+", "_", re.sub(r"\(\d+\)", "", h).strip().lower()).strip("_") for h in righe[i_h]]
        head = ["codice_istat" if h == "istatcomune" else h for h in head]
        corpo = []
        for x in righe[i_h + 1:]:
            x = [c.strip() for c in x] + [""] * (len(head) - len(x))
            if x[0].isdigit():
                x[0] = x[0].zfill(6)
                corpo.append(x[:len(head)])
        n = scrivi(out, head, corpo)
        st[str(anno)] = {"sha256": impronta, "comuni": n}
        print(f"rifiuti {anno}: {n} comuni")


# ------------------------------------------------------------ radon
RADON_WFS = ("https://sinrad.isinucleare.it/gateway/geo/geoserver/ows?service=WFS&version=2.0.0&request=GetFeature"
             "&typeNames=sinrad:radon_concentrazioni_medie&outputFormat=application/json"
             "&propertyName=CodIstatComune,Comune,ConcentrazioneMedia")


def radon(stato: dict) -> None:
    """Concentrazione media di radon nelle abitazioni per comune (Bq/m³), dalle misure delle ARPA/APPA
    dal 1989 al 2019 (ISIN - Sistema Informativo Nazionale sulla Radioattività, servizio WFS pubblico).
    È una media comunale: non sostituisce la misura nella singola abitazione."""
    r = get(RADON_WFS, tentativi=3)
    if r is None:
        print("radon: servizio non disponibile")
        return
    impronta = sha(r.content)
    if stato.get("radon", {}).get("sha256") == impronta:
        print("radon: invariato")
        return
    feats = r.json().get("features", [])
    righe = []
    for f in feats:
        p = f.get("properties", {})
        v = p.get("ConcentrazioneMedia")
        cod = str(p.get("CodIstatComune") or "").zfill(6)
        if not cod.strip("0"):
            continue
        classe = "" if v is None else ("bassa (<100)" if v < 100 else "media (100-200)" if v < 200 else
                                       "alta (200-300)" if v < 300 else "molto alta (≥300)")
        righe.append([cod, p.get("Comune", ""), "" if v is None else v, classe])
    righe.sort()
    n = scrivi(DATI / "radon" / "radon_comuni.csv", ["codice_istat", "comune", "concentrazione_media_bq_m3", "classe"], righe)
    stato["radon"] = {"sha256": impronta, "comuni": n, "con_valore": sum(1 for x in righe if x[2] != ""),
                      "aggiornato": str(date.today())}
    print(f"radon: {n} comuni, {stato['radon']['con_valore']} con misura")

PARTI = {"sismica": sismica, "suolo": suolo, "idrogeo": idrogeo, "rifiuti": rifiuti, "radon": radon}


def main() -> int:
    scelte = sys.argv[1:] or list(PARTI)
    stato = json.loads(STATO_PATH.read_text(encoding="utf-8")) if STATO_PATH.exists() else {}
    errori = 0
    for p in scelte:
        print(f"== {p}", flush=True)
        try:
            PARTI[p](stato)
        except Exception as e:
            print(f"ERRORE in {p}: {e}")
            errori += 1
        DATI.mkdir(exist_ok=True)
        STATO_PATH.write_text(json.dumps(stato, indent=1, ensure_ascii=False), encoding="utf-8")
    return 1 if errori == len(scelte) else 0


if __name__ == "__main__":
    sys.exit(main())
