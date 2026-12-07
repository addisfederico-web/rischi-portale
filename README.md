# rischi-portale

Rischi naturali, territorio e ambiente per comune.

## File

| File | Contenuto | Fonte |
|---|---|---|
| `dati/classificazione_sismica.csv` | Zona sismica (1-4) di ogni comune | Dipartimento della Protezione Civile |
| `dati/consumo_suolo/*.csv` | Consumo di suolo per comune (e per provincia/regione), serie storica | ISPRA / SNPA |
| `dati/idrogeo_comuni.csv` | Pericolosità da frana e idraulica: aree (km² e %), popolazione, famiglie, edifici, imprese e beni culturali esposti per classe di pericolosità | ISPRA IdroGEO |
| `dati/rifiuti/rifiuti_<anno>.csv` | Rifiuti urbani per comune dal 2010: produzione totale e pro capite, raccolta per frazione (umido, carta, vetro, plastica...), **percentuale di raccolta differenziata** | ISPRA - Catasto rifiuti |
| `dati/radon/radon_comuni.csv` | Concentrazione media di radon nelle abitazioni per comune (Bq/m³) e classe; misure ARPA/APPA 1989-2019. È una media comunale: per la singola casa serve una misura diretta (livello di riferimento di legge 300 Bq/m³) | ISIN - SINRAD |
| `dati/vincoli/vincoli_comuni.csv` | Vincoli paesaggistici e culturali per comune: **quota del territorio comunale vincolata** in totale (`quota_totale_areale`) e per tipo, e numero di elementi per tipo. Tipi: notevole interesse pubblico (art. 136), coste (142 a), laghi (b), fiumi (c), montagne (d), ghiacciai (e), parchi e riserve (f), boschi (g), usi civici (h), zone umide (i), vulcani (l), zone archeologiche, beni culturali (art. 10), siti UNESCO | MiC - SITAP |
| `dati/vincoli/strati.csv` | Strati scaricati: nome, tipo, numero di elementi | MiC - SITAP |
| `dati/stato.json` | Impronta e data di ogni fonte | |

Principali indicatori IdroGEO: `ar_id_p3/p2/p1` aree a pericolosità idraulica alta/media/bassa (km²), `aridp3_p...` stesse in %, `pop_idr_p3...` popolazione esposta, `ar_fr_p4...p1` / `pop_fr_...` aree e popolazione a pericolosità da frana (P4 molto elevata ... P1 moderata).

## Aggiornamento

Ogni mese il giorno 4: classificazione sismica e consumo di suolo vengono riscritti solo se il file della fonte è cambiato; IdroGEO (una richiesta per comune) viene riscaricato ogni 3 mesi.

Licenze: ISPRA e Protezione Civile CC-BY 4.0.

## Vincoli paesaggistici e culturali

Fonte: SITAP del Ministero della Cultura (servizi WFS pubblici, spazi di lavoro `sitap_ws_clone` e `sitap_wms_bounce`), con gli strati dei piani paesaggistici e dei vincoli pubblicati regione per regione. Gli strati completi (GeoJSON compresso, WGS84) sono nella release [`vincoli-sitap`](../../releases/tag/vincoli-sitap), utili per sapere se un singolo immobile cade in un'area vincolata; nel repository restano i riepiloghi per comune.

Il workflow `vincoli.yml` gira ogni 3 mesi, con un job per regione in parallelo.

Cosa copre: le regioni presenti nel SITAP con i loro strati (alcune con dati aggiornati dai piani paesaggistici regionali, altre con la sola banca dati nazionale storica) e i siti UNESCO. Il SITAP **non è esaustivo**, e il Ministero lo dichiara: per un immobile preciso fanno fede il piano paesaggistico regionale e la verifica presso la Soprintendenza. Le quote sono calcolate sull'unione delle aree vincolate dentro il confine comunale Istat.
