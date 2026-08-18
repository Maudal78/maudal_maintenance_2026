# -*- coding: utf-8 -*-
{
    'name': 'Maudal Maintenance Industry',
    'version': '19.0.2026.1.0',
    'category': 'Manufacturing/Maintenance',
    'summary': 'Suite manutenzione industriale generica: WBS asset, ricambi Stock, '
               'richieste/piani/KPI, budget, QR, planimetrie e stampa assegnazioni.',
    'description': """
Maudal Maintenance Industry
===========================

Modulo professionale per la gestione completa della manutenzione industriale
in qualsiasi stabilimento manifatturiero.

Operatività e richieste
-----------------------
* Stati lavoro: Nuova, Programmata, Eseguita, Chiusa (colori calendario)
* Tipologie: Correttiva, Preventiva, Migliorativa, Nuovo Impianto,
  Sicurezza&Ambiente, Controllo di Legge
* Calendario multi-giorno/ora con legenda stati/tipologie
* Piani di manutenzione ricorrenti (alla chiusura o generazione bulk)
* Stampa assegnazione lavori giorno/settimana (PDF)
* Report settimanale richieste + notifiche mail scarico ricambi
* KPI tipologie/settimana e spese ricambi per macchinario
* Flag «Ricorda nel budget» con stima per anno successivo
* Suggerimenti AI via Ollama locale (opzionale)

Ricambi e magazzini
-------------------
* Ricambi collegati a Stock/Warehouse nativi con scarico in tempo reale
* Magazzini tecnici preconfigurati: Elettrico, Meccanico, Pneumatico,
  Idraulico, Viti processo, Cilindri, Resistenze riscaldamento
* Timeline ricambi sull'asset e sync costi verso interfaccia ERP/WBS

Gerarchia WBS asset
-------------------
* 7 livelli: Azienda → Stabilimento → Area → Asset → Organo → Particolare → Ricambio
* Cataloghi strutture industriali standard (linee produzione, utilities, officina)
* Import CSV/Excel, generazione figli, bulk add, QR univoci
* Documentazione allegati, planimetrie con hotspot
* Etichette QR stampabili

Budget manutenzione
-------------------
* Budget annuale e linee per CDC/WBS
* Import bozza Excel (CDC → asset WBS)
* Proposta automatica anni successivi
* Trasferimento linee budget → richieste di lavoro

Licenza e acquisto
------------------
* Licenza LGPL-3 — modulo distribuito da Maurilio Dalmasso (Maudal)
* Prezzo modulo: **360 EUR** — pagamento PayPal a maurilio.dalmasso@gmail.com
* Per configurazioni, personalizzazioni e supporto:
  maurilio.dalmasso@gmail.com — https://www.maudal.it

Dati dimostrativi
-----------------
Il modulo include esclusivamente dati **DEMO** (utenti, ricambi, richieste campione).
Non contiene dati reali di clienti o stabilimenti.

Compatibilità
-------------
* Odoo 19 Community/Enterprise
* Dipende da: maintenance, stock, product, mail, calendar, web_hierarchy
""",
    'author': 'Maurilio Dalmasso',
    'website': 'https://www.maudal.it',
    'support': 'maurilio.dalmasso@gmail.com',
    'maintainer': 'Maurilio Dalmasso',
    'license': 'LGPL-3',
    'price': 360.0,
    'currency': 'EUR',
    'depends': [
        'maintenance',
        'stock',
        'product',
        'mail',
        'calendar',
        'web_hierarchy',
    ],
    'data': [
        'security/maintenance_security.xml',
        'security/ir.model.access.csv',
        'data/maintenance_stage_data.xml',
        'data/mail_template_data.xml',
        'data/ir_cron_data.xml',
        'data/ir_sequence_data.xml',
        'data/demo_users_data.xml',
        'views/res_config_settings_views.xml',
        'views/maintenance_spare_part_views.xml',
        'views/maintenance_request_views.xml',
        'views/maintenance_plan_views.xml',
        'views/maintenance_equipment_views.xml',
        'views/maintenance_equipment_views_wbs.xml',
        'views/maintenance_kpi_views.xml',
        'views/maintenance_request_print_wizard_views.xml',
        'views/equipment_hierarchy_views.xml',
        'views/equipment_import_wizard_views.xml',
        'views/maudal_data_bundle_views.xml',
        'views/equipment_category_views.xml',
        'views/equipment_category_color_views.xml',
        'views/equipment_generate_children_wizard_views.xml',
        'views/equipment_delete_children_wizard_views.xml',
        'views/equipment_set_level_wizard_views.xml',
        'views/equipment_bulk_add_wizard_views.xml',
        'views/equipment_structure_views.xml',
        'views/maintenance_budget_views.xml',
        'views/equipment_cost_interface_views.xml',
        'views/equipment_document_views.xml',
        'views/equipment_qr_label_wizard_views.xml',
        'views/equipment_floor_plan_views.xml',
        'views/menus.xml',
        'report/weekly_request_report.xml',
        'report/work_assignment_report.xml',
        'report/equipment_report.xml',
        'report/equipment_qr_label_report.xml',
        'data/demo_assets.xml',
        'data/demo_spare_and_requests.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'maudal_maintenance_industry/static/src/maintenance_calendar.scss',
            'maudal_maintenance_industry/static/src/maudal_calendar_view.js',
            'maudal_maintenance_industry/static/src/maudal_calendar_controller.xml',
            'maudal_maintenance_industry/static/src/parts_timeline/parts_timeline.js',
            'maudal_maintenance_industry/static/src/parts_timeline/parts_timeline.xml',
            'maudal_maintenance_industry/static/src/parts_timeline/parts_timeline.scss',
            'maudal_maintenance_industry/static/src/equipment_form_patch.js',
            'maudal_maintenance_industry/static/src/maintenance_green_theme.scss',
            'maudal_maintenance_industry/static/src/floor_plan/floor_plan_viewer.js',
            'maudal_maintenance_industry/static/src/floor_plan/floor_plan_viewer.xml',
        ],
    },
    'images': [
        'static/description/banner.png',
        'static/description/icon.png',
    ],
    'post_init_hook': 'post_init_hook',
    'application': True,
    'installable': True,
}
