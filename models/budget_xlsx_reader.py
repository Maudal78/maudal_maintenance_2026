# -*- coding: utf-8 -*-
"""Lettura XLSX senza dipendere da openpyxl (zip + XML)."""
import re
import zipfile
import xml.etree.ElementTree as ET
from collections import defaultdict

NS = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
REL_NS = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'


def _col_row(ref):
    m = re.match(r'([A-Z]+)(\d+)', ref)
    if not m:
        return 0, 0
    col = 0
    for ch in m.group(1):
        col = col * 26 + (ord(ch) - 64)
    return col, int(m.group(2))


def read_sheet_cells(xlsx_bytes, sheet_name=None, sheet_index=0):
    """Ritorna dict {(row, col): value} 1-indexed e lista sheet names."""
    with zipfile.ZipFile(xlsx_bytes) as zf:
        shared = []
        if 'xl/sharedStrings.xml' in zf.namelist():
            root = ET.fromstring(zf.read('xl/sharedStrings.xml'))
            for si in root.findall('m:si', NS):
                texts = [
                    t.text or ''
                    for t in si.iter(
                        '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t'
                    )
                ]
                shared.append(''.join(texts))

        wb = ET.fromstring(zf.read('xl/workbook.xml'))
        sheets = [
            (
                sh.attrib['name'],
                sh.attrib['%sid' % REL_NS],
            )
            for sh in wb.findall('m:sheets/m:sheet', NS)
        ]
        rels = ET.fromstring(zf.read('xl/_rels/workbook.xml.rels'))
        rid_to_target = {r.attrib['Id']: r.attrib['Target'] for r in rels}

        if sheet_name:
            match = next((s for s in sheets if s[0] == sheet_name), None)
            if not match:
                # partial match
                match = next(
                    (s for s in sheets if sheet_name.lower() in s[0].lower()),
                    None,
                )
            if not match:
                raise ValueError(
                    'Foglio non trovato: %s (disponibili: %s)'
                    % (sheet_name, ', '.join(n for n, _ in sheets))
                )
            name, rid = match
        else:
            name, rid = sheets[sheet_index]

        target = rid_to_target[rid]
        if not target.startswith('xl/'):
            target = 'xl/' + target
        root = ET.fromstring(zf.read(target))
        cells = {}
        for c in root.findall('.//m:sheetData/m:row/m:c', NS):
            ref = c.attrib.get('r')
            if not ref:
                continue
            t = c.attrib.get('t')
            v = c.find('m:v', NS)
            if v is None or v.text is None:
                continue
            val = v.text
            if t == 's':
                val = shared[int(val)]
            else:
                try:
                    val = float(val) if '.' in val else int(val)
                except (TypeError, ValueError):
                    pass
            col, row = _col_row(ref)
            cells[(row, col)] = val
        return name, cells, [n for n, _ in sheets]


def parse_bozza_budget_rows(xlsx_bytes, sheet_name='Budget2026_Mau_Ver3.0'):
    """
    Parse foglio bozza budget Industry.
    Colonne: #, ##, CDC, Descrizione CDC, Classe, Descrizione Lavoro, Tipo, k€
    """
    _name, cells, _sheets = read_sheet_cells(xlsx_bytes, sheet_name=sheet_name)
    max_row = max((r for r, _c in cells), default=0)
    rows = []
    for r in range(2, max_row + 1):
        cdc = cells.get((r, 3))
        if cdc is None or cdc == '':
            continue
        ke = cells.get((r, 8))
        amount_ke = None
        if ke not in (None, ''):
            try:
                amount_ke = float(ke)
            except (TypeError, ValueError):
                amount_ke = None
        rows.append({
            'row': r,
            'seq': cells.get((r, 1)) or r,
            'group': cells.get((r, 2)),
            'cdc': cdc,
            'cdc_label': cells.get((r, 4)) or '',
            'asset_class': cells.get((r, 5)) or '',
            'work_desc': cells.get((r, 6)) or '',
            'budget_type': (cells.get((r, 7)) or '').strip(),
            'amount_ke': amount_ke,
        })
    return rows


def normalize_cdc_code(cdc):
    """Normalizza CDC numerico/stringa a codice hierarchy_code."""
    if cdc is None:
        return ''
    if isinstance(cdc, float):
        if cdc == int(cdc):
            return str(int(cdc))
        return str(cdc).rstrip('0').rstrip('.')
    text = str(cdc).strip()
    if re.fullmatch(r'\d+\.0+', text):
        return text.split('.')[0]
    if re.fullmatch(r'\d+', text):
        return str(int(text))
    return text
