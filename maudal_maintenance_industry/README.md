# Maudal Maintenance Industry

**Nome tecnico:** `maudal_maintenance_industry`  
**Versione:** 19.0.2026.1.0  
**Odoo:** 19  
**Licenza:** LGPL-3  

Suite completa di manutenzione industriale generica per stabilimenti manifatturieri.

## Autore e contatti

| Campo | Valore |
|-------|--------|
| **Creatore** | Maurilio Dalmasso |
| **E-mail** | [maurilio.dalmasso@gmail.com](mailto:maurilio.dalmasso@gmail.com) |
| **Sito** | [www.maudal.it](https://www.maudal.it) |

Per **configurazioni, personalizzazioni e supporto** contattare l'autore ai recapiti sopra.

## Prezzo

**360 EUR** — versamento PayPal a **maurilio.dalmasso@gmail.com**

## Cosa include

| Area | Capacità |
|------|----------|
| Operatività | Richieste, stati/tipologie, calendario, piani, stampa assegnazioni, KPI |
| Stock | Ricambi, scarico real-time, magazzini tecnici, notifiche mail |
| WBS Asset | Gerarchia 7 livelli, import CSV/Excel, QR, documenti, planimetrie |
| Budget | Budget annuale, import Excel CDC→WBS, proposta anni successivi |

## Dati dimostrativi

Il modulo contiene **solo dati DEMO**:

- Utenti demo (`@demo.maudal.local`)
- Prodotti ricambio campione (`MAUDAL-SP-*`)
- Richieste di lavoro generate al post-init (`DEMO-MAUDAL-*`)

Non sono inclusi snapshot di produzione né dati reali di clienti.

## Dipendenze

`maintenance`, `stock`, `product`, `mail`, `calendar`, `web_hierarchy`

## Installazione

```bash
# Copiare la cartella in addons Odoo 19
cp -r maudal_maintenance_industry /opt/odoo19/addons/

# Aggiornare lista app e installare
sudo -u odoo19 /opt/odoo19/venv/bin/python3 /opt/odoo19/odoo-bin \
  -c /etc/odoo19.conf -d NOME_DB -i maudal_maintenance_industry --stop-after-init
```

## Documentazione

- Scheda Odoo Apps: `static/description/index.html`
- Manuale: `doc/MANUALE_INDUSTRY.md`
- Campione import demo: `data/import_samples/asset_demo_industry.csv`

## Pubblicazione Odoo Apps

Il modulo è predisposto per la pubblicazione nel catalogo **App di terze parti** Odoo:

- Metadati autore e supporto nel manifest
- Descrizione HTML in `static/description/index.html`
- Licenza LGPL-3
- Prezzo indicativo: 360 EUR

L'invio al portale Apps va completato dall'autore con account Odoo.com.
