# -*- coding: utf-8 -*-
"""Alias e regole per fondere categorie file Industry con il catalogo WBS Maudal."""

# nome file (lower) → nome categoria Odoo esistente / canonico
CATEGORY_MERGE_ALIASES = {
    'azienda': 'Azienda',
    'stabilimento': 'Stabilimento',
    'area': 'Area',
    'facility': 'Area',  # Facility estesa ≈ Area WBS
    'scaffalatura': 'Scaffalature',
    'scaffalature': 'Scaffalature',
    'ufficio': 'Uffici',
    'uffici': 'Uffici',
    'servizi igienici': 'Servizi Igienici',
    'antincendio': 'Antincendio',
    'impianto antincendio': 'Antincendio',
    'aree verdi': 'Aree Verdi',
    'area verde': 'Aree Verdi',
    'pavimentazione esterna': 'Pavimentazione Esterna',
    'area esterna': 'Pavimentazione Esterna',
    'sala server': 'Sala Server',
    'impianti': 'Impianti',
    'impianto elettrico': 'Impianti',
    'cabina elettrica': 'Cabina Elettrica',
    'linea produzione a 3 strati': 'Linea produzione 3 strati',
    'linea produzione a 9 strati': 'Linea produzione 9 strati',
    'linea produzione monostrato': 'Linea produzione Monostrato',
    'linea produzione 1 strato': 'Linea produzione Monostrato',
    'linea coating': 'Linea produzione Coating',
    'unita_processo a': 'Unita processo',
    'unita_processo b': 'Unita processo',
    'unita_processo c': 'Unita processo',
    'unita_processo d': 'Unita processo',
    'unita_processo e': 'Unita processo',
    'unita_processo f': 'Unita processo',
    'unita_processo g': 'Unita processo',
    'unita_processo h': 'Unita processo',
    'unita_processo i': 'Unita processo',
    'unita processo': 'Unita processo',
    'avvolgitore 1': 'Avvolgitore',
    'avvolgitore 2': 'Avvolgitore',
    'avvolgitore': 'Avvolgitore',
    'svolgitore 1': 'Svolgitore',
    'svolgitore 2': 'Svolgitore',
    'svolgitore 3': 'Svolgitore',
    'svolgitore 4': 'Svolgitore',
    'svolgitore 5': 'Svolgitore',
    'svolgitore 6': 'Svolgitore',
    'svolgitore': 'Svolgitore',
    'carrello elevatore': 'Carrello Elevatore',
    'rampa carico': 'Rampa Carico',
    'trattamento corona': 'Trattamento Corona',
    'spese generali': 'Spese Generali',
    'rete aria': 'Rete Aria',
    'dry cooler': 'Cooler',
    'cooler': 'Cooler',
    'chiller': 'Chiller',
    'impianto chiller': 'Chiller',
    'pressa': 'Pressa',
    'testa': 'Testa',
    'traino': 'Traino',
    'ibc': 'IBC',
    'gabbia_calibrazione': 'Gabbia calibrazione',
    'calandra': 'Calandra',
    'stampante': 'Stampante',
    'dosatori': 'Dosatori',
    'strumentazione': 'Strumentazione',
    'cilindri': 'Cilindri',
    'mandrini': 'Mandrini',
    'struttura': 'Struttura',
    'portone': 'Portone',
}

# Categorie file L2 da trattare come Area (L2 WBS) invece di Asset (L3)
AREA_LIKE_CATEGORIES = {
    'facility',
    'area',
}

# Header riconosciuti (normalizzati lower)
HEADER_ASSET_ID = {
    'id asset', 'id', 'asset id', 'codice', 'code', 'hierarchy_code',
    'codice gerarchico', 'codice asset', 'nr', 'n.', 'numero',
}
HEADER_NAME = {
    'nome', 'name', 'asset', 'nome asset', 'nome attrezzatura',
    'descrizione', 'description', 'desc', 'denominazione',
}
HEADER_LEVEL = {
    'livello', 'level', 'lvl', 'hierarchy_level', 'livello gerarchico',
}
HEADER_PARENT = {
    'id asset padre', 'padre', 'parent', 'parent_id', 'parent code',
    'codice padre', 'id padre', 'parent_code',
}
HEADER_CATEGORY = {
    'categoria', 'category', 'categoria attrezzatura', 'equipment category',
    'cat',
}
