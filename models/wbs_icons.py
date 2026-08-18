# -*- coding: utf-8 -*-
"""Icone WBS del modulo (cartella icons/)."""
import base64
import os

from odoo.modules.module import get_module_path

ICON_DIR_NAME = 'icons'

# Mappa parole chiave (minuscolo) → file icona senza estensione
ICON_KEYWORDS = [
    ('stabilimento', 'stabilimento'),
    ('azienda', 'azienda'),
    ('capannone', 'capannone'),
    ('area ', 'capannone'),
    ('area produzione', 'capannone'),
    ('area trafile', 'capannone'),
    ('area packaging', 'capannone'),
    ('area produzione', 'capannone'),
    ('trafile', 'capannone'),
    ('packaging', 'confezionamento'),
    ('uffici', 'uffici'),
    ('ufficio', 'uffici'),
    ('igienic', 'servizi_igienici'),
    ('servizi igien', 'servizi_igienici'),
    ('antincendio', 'antincendio'),
    ('incendio', 'antincendio'),
    ('scaffalatur', 'scaffalature'),
    ('aree verdi', 'aree_verdi'),
    ('verde', 'aree_verdi'),
    ('pavimentaz', 'pavimentazione'),
    ('sala server', 'sala_server'),
    ('server', 'sala_server'),
    ('impianti', 'impianti'),
    ('impianto', 'impianti'),
    ('estrus', 'processo'),
    ('prodotto', 'processo'),
    ('cast', 'processo'),
    ('coating', 'processo'),
    ('flat die', 'processo'),
    ('testa piana', 'processo'),
    ('ribobin', 'ribobinatura'),
    ('slitter', 'ribobinatura'),
    ('doctor', 'ribobinatura'),
    ('anime', 'ribobinatura'),
    ('confezion', 'confezionamento'),
    ('sacchett', 'confezionamento'),
    ('shrink', 'confezionamento'),
    ('fardell', 'confezionamento'),
    ('stampa', 'confezionamento'),
    ('avvolgipallet', 'confezionamento'),
    ('avvolgitore pallet', 'confezionamento'),
    ('pressa', 'pressa'),
    ('scarti', 'pressa'),
    ('carrello', 'carrello'),
    ('elevatore', 'carrello'),
    ('flotta', 'logistica'),
    ('camioncino', 'logistica'),
    ('furgone', 'logistica'),
    ('rampa', 'logistica'),
    ('auto ', 'auto'),
    ('auto aziend', 'auto'),
    ('bilancia', 'bilancia'),
    ('laboratorio', 'qualita'),
    ('qualit', 'qualita'),
    ('videoispez', 'qualita'),
    ('vision', 'qualita'),
    ('officina', 'officina'),
    ('tornio', 'officina'),
    ('fresa', 'officina'),
    ('saldatr', 'officina'),
    ('portone', 'portone'),
    ('aria compressa', 'utilities'),
    ('chiller', 'utilities'),
    ('frigo', 'utilities'),
    ('cabina elettr', 'utilities'),
    ('compound', 'processo'),
    ('dosaggio', 'processo'),
    ('organo', 'organo'),
    ('particolare', 'particolare'),
    ('ricambio', 'ricambio'),
]

LEVEL_ICONS = {
    '0': 'azienda',
    '1': 'stabilimento',
    '2': 'capannone',  # Area
    '3': 'processo',
    '4': 'organo',
    '5': 'particolare',
    '6': 'ricambio',
}


def get_icons_dir():
    path = get_module_path('maudal_maintenance_industry')
    if not path:
        return False
    return os.path.join(path, ICON_DIR_NAME)


def load_icon_b64(icon_name):
    """Carica un SVG/PNG dalla cartella icons/ come base64."""
    if not icon_name:
        icon_name = 'default'
    icons_dir = get_icons_dir()
    if not icons_dir:
        return False
    for ext in ('.svg', '.png', '.jpg', '.jpeg', '.webp'):
        fpath = os.path.join(icons_dir, icon_name + ext)
        if os.path.isfile(fpath):
            with open(fpath, 'rb') as f:
                return base64.b64encode(f.read())
    default = os.path.join(icons_dir, 'default.svg')
    if os.path.isfile(default):
        with open(default, 'rb') as f:
            return base64.b64encode(f.read())
    return False


def resolve_icon_name(label, hierarchy_level=None):
    """Sceglie il nome file icona da etichetta / livello."""
    text = (label or '').strip().lower()
    for needle, icon in ICON_KEYWORDS:
        if needle in text:
            return icon
    if hierarchy_level in LEVEL_ICONS:
        return LEVEL_ICONS[hierarchy_level]
    return 'default'
