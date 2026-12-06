# rischi-portale-immobiliare

Rischi naturali, territorio e ambiente per comune.

## File

| File | Contenuto | Fonte |
|---|---|---|
| `dati/classificazione_sismica.csv` | Zona sismica (1-4) di ogni comune | Dipartimento della Protezione Civile |
| `dati/consumo_suolo/*.csv` | Consumo di suolo per comune (e per provincia/regione), serie storica | ISPRA / SNPA |
| `dati/idrogeo_comuni.csv` | Pericolosità da frana e idraulica: aree (km² e %), popolazione, famiglie, edifici, imprese e beni culturali esposti per classe di pericolosità | ISPRA IdroGEO |
| `dati/rifiuti/rifiuti_<anno>.csv` | Rifiuti urbani per comune dal 2010: produzione totale e pro capite, raccolta per frazione (umido, carta, vetro, plastica...), **percentuale di raccolta differenziata** | ISPRA - Catasto rifiuti |
| `dati/radon/radon_comuni.csv` | Concentrazione media di radon nelle abitazioni per comune (Bq/m³) e classe; misure ARPA/APPA 1989-2019. È una media comunale: per la singola casa serve una misura diretta (livello di riferimento di legge 300 Bq/m³) | ISIN - SINRAD |
| `dati/stato.json` | Impronta e data di ogni fonte | |

Principali indicatori IdroGEO: `ar_id_p3/p2/p1` aree a pericolosità idraulica alta/media/bassa (km²), `aridp3_p...` stesse in %, `pop_idr_p3...` popolazione esposta, `ar_fr_p4...p1` / `pop_fr_...` aree e popolazione a pericolosità da frana (P4 molto elevata ... P1 moderata).

## Aggiornamento

Ogni mese il giorno 4: classificazione sismica e consumo di suolo vengono riscritti solo se il file della fonte è cambiato; IdroGEO (una richiesta per comune) viene riscaricato ogni 3 mesi.

Licenze: ISPRA e Protezione Civile CC-BY 4.0.
