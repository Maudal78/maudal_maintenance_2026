# -*- coding: utf-8 -*-
import base64
import csv
import io
import logging
import re
from collections import defaultdict

from odoo import fields, models, _
from odoo.exceptions import UserError

from .equipment_import_aliases import (
    AREA_LIKE_CATEGORIES,
    CATEGORY_MERGE_ALIASES,
    HEADER_ASSET_ID,
    HEADER_CATEGORY,
    HEADER_LEVEL,
    HEADER_NAME,
    HEADER_PARENT,
)

_logger = logging.getLogger(__name__)

LEVEL_ALIASES = {
    '0': '0', '1': '1', '2': '2', '3': '3', '4': '4', '5': '5', '6': '6',
    'azienda': '0', 'company': '0', 'l0': '0', 'livello 0': '0',
    'stabilimento': '1', 'stabile': '1', 'plant': '1', 'l1': '1', 'livello 1': '1',
    'area': '2', 'capannone': '2', 'building': '2', 'l2': '2', 'livello 2': '2',
    'asset': '3', 'macchina': '3', 'macchinario': '3', 'equipment': '3',
    'l3': '3', 'livello 3': '3',
    'organo': '4', 'organo/componente': '4', 'l4': '4', 'livello 4': '4',
    'particolare': '5', 'l5': '5', 'livello 5': '5',
    'ricambio': '6', 'ricambio/parte': '6', 'parte': '6', 'spare': '6',
    'part': '6', 'l6': '6', 'livello 6': '6',
}


class EquipmentImportWizard(models.TransientModel):
    _name = 'equipment.import.wizard'
    _description = 'Importazione Gerarchia Asset'

    data_file = fields.Binary(string='File', required=True)
    filename = fields.Char(string='Nome file')
    delimiter = fields.Selection(
        selection=[
            (',', 'Virgola (,)'),
            (';', 'Punto e virgola (;)'),
            ('\t', 'Tab'),
            ('|', 'Pipe (|)'),
        ],
        string='Separatore CSV',
        default=';',
        required=True,
    )
    has_header = fields.Boolean(string='Prima riga = intestazioni', default=True)
    update_existing = fields.Boolean(
        string='Aggiorna esistenti',
        default=True,
        help="Se il codice gerarchico esiste gia', aggiorna nome, livello, padre e categoria.",
    )
    use_existing_parents = fields.Boolean(
        string='Usa padri gia\' in anagrafica',
        default=True,
        help="Cerca il padre anche tra gli asset gia' presenti (Codice Gerarchico).",
    )
    strict_parent_level = fields.Boolean(
        string='Padre = solo livello precedente (inferenza)',
        default=False,
        help="Usato solo se manca la colonna padre esplicita.",
    )
    level_map_mode = fields.Selection(
        selection=[
            ('as_is', 'Livelli come nel file (0-6 WBS)'),
            ('industry_extended', 'Industry → WBS (0/1 invariati; L2→Asset/Area; L3→Organo/Asset)'),
        ],
        string='Mappa livelli',
        default='industry_extended',
        required=True,
        help="File esteso: L0 Azienda, L1 Stabilimento, L2 linee/facility, L3 organi/mezzi.",
    )
    merge_categories = fields.Boolean(
        string='Fondi categorie con catalogo WBS',
        default=True,
        help="Unisce i nomi categoria del file con quelli gia' presenti (alias + match).",
    )
    clean_name_prefix = fields.Boolean(
        string='Togli prefisso «codice - » dal nome',
        default=True,
    )
    state = fields.Selection(
        selection=[('draft', 'Bozza'), ('done', 'Completato')],
        default='draft',
    )
    log_text = fields.Text(string='Esito', readonly=True)
    created_count = fields.Integer(string='Creati', readonly=True)
    updated_count = fields.Integer(string='Aggiornati', readonly=True)
    skipped_count = fields.Integer(string='Saltati', readonly=True)
    line_ids = fields.One2many(
        comodel_name='equipment.import.wizard.line',
        inverse_name='wizard_id',
        string='Anteprima / Log righe',
    )

    # ------------------------------------------------------------------
    # Parsing
    # ------------------------------------------------------------------
    def _decode_file(self):
        self.ensure_one()
        if not self.data_file:
            raise UserError(_("Carica un file CSV o Excel (.xlsx)."))
        raw = base64.b64decode(self.data_file)
        name = (self.filename or '').lower()
        if name.endswith(('.xlsx', '.xlsm')):
            return self._parse_xlsx(raw)
        return self._parse_csv(raw)

    def _parse_csv(self, raw):
        text = None
        for encoding in ('utf-8-sig', 'utf-8', 'latin-1', 'cp1252'):
            try:
                text = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            raise UserError(_("Impossibile decodificare il file CSV."))

        delimiter = self.delimiter or ';'
        sample = text[:2048]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=';,|\t')
            if self.has_header:
                delimiter = dialect.delimiter
        except csv.Error:
            pass

        reader = csv.reader(io.StringIO(text), delimiter=delimiter)
        rows = [list(r) for r in reader if any(str(c).strip() for c in r)]
        return rows

    def _parse_xlsx(self, raw):
        try:
            from openpyxl import load_workbook
        except ImportError:
            return self._parse_xlsx_stdlib(raw)
        wb = load_workbook(filename=io.BytesIO(raw), read_only=True, data_only=True)
        # Non usare solo wb.active: in Industry l'attivo e' spesso un foglio
        # struttura, mentre i dati sono su Sheet1.
        best_rows = None
        best_score = -1
        for ws in wb.worksheets:
            rows = []
            for row in ws.iter_rows(values_only=True):
                values = [('' if c is None else str(c)).strip() for c in row]
                if any(values):
                    rows.append(values)
            score = self._score_asset_sheet(rows)
            if score > best_score:
                best_score = score
                best_rows = rows
        wb.close()
        if not best_rows:
            raise UserError(_("Nessun foglio dati valido nel file Excel."))
        return best_rows

    def _score_asset_sheet(self, rows):
        """Punteggio per scegliere il foglio con ID Asset / Padre / Livello."""
        if not rows:
            return -1
        header = ' '.join(self._normalize_header(h) for h in rows[0])
        score = 0
        for token in (
            'id asset', 'nome attrezzatura', 'categoria', 'padre', 'livello',
            'hierarchy', 'codice',
        ):
            if token in header:
                score += 10
        # Preferisci fogli con molte righe numeriche in prima colonna
        numeric = 0
        for row in rows[1:40]:
            if row and re.fullmatch(r'\d+(\.0+)?', str(row[0] or '').strip()):
                numeric += 1
        score += numeric
        return score

    def _parse_xlsx_stdlib(self, raw):
        """Fallback senza openpyxl (zip + XML): sceglie il foglio migliore."""
        import zipfile
        import xml.etree.ElementTree as ET
        NS = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
        NS_R = {'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'}

        def load_sheet_rows(zf, sheet_path, ss):
            root = ET.fromstring(zf.read(sheet_path))
            rows = []
            for row in root.findall('m:sheetData/m:row', NS):
                cells = {}
                for c in row.findall('m:c', NS):
                    ref = c.get('r') or 'A1'
                    col = re.match(r'([A-Z]+)', ref).group(1)
                    idx = 0
                    for ch in col:
                        idx = idx * 26 + (ord(ch) - 64)
                    idx -= 1
                    v = c.find('m:v', NS)
                    val = v.text if v is not None else ''
                    if c.get('t') == 's' and val != '':
                        val = ss[int(val)]
                    cells[idx] = '' if val is None else str(val).strip()
                if cells:
                    rows.append([cells.get(i, '') for i in range(max(cells) + 1)])
            return rows

        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            ss = []
            if 'xl/sharedStrings.xml' in zf.namelist():
                root = ET.fromstring(zf.read('xl/sharedStrings.xml'))
                for si in root.findall('m:si', NS):
                    texts = [t.text or '' for t in si.findall('.//m:t', NS)]
                    ss.append(''.join(texts))
            # Mappa workbook → path fogli
            sheet_paths = []
            if 'xl/workbook.xml' in zf.namelist() and 'xl/_rels/workbook.xml.rels' in zf.namelist():
                wb = ET.fromstring(zf.read('xl/workbook.xml'))
                rels = ET.fromstring(zf.read('xl/_rels/workbook.xml.rels'))
                rid_to_target = {}
                for rel in rels:
                    rid = rel.attrib.get('Id')
                    target = rel.attrib.get('Target')
                    if rid and target:
                        if not target.startswith('xl/'):
                            target = 'xl/' + target.lstrip('/')
                        rid_to_target[rid] = target
                for sh in wb.findall('m:sheets/m:sheet', NS):
                    rid = sh.attrib.get(
                        '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id'
                    )
                    if rid and rid in rid_to_target:
                        sheet_paths.append(rid_to_target[rid])
            if not sheet_paths:
                sheet_paths = sorted(
                    n for n in zf.namelist()
                    if n.startswith('xl/worksheets/sheet') and n.endswith('.xml')
                )
            best_rows = None
            best_score = -1
            for sp in sheet_paths:
                if sp not in zf.namelist():
                    continue
                rows = load_sheet_rows(zf, sp, ss)
                score = self._score_asset_sheet(rows)
                if score > best_score:
                    best_score = score
                    best_rows = rows
        if not best_rows:
            raise UserError(_("Nessun foglio dati valido nel file Excel."))
        return best_rows

    def _normalize_header(self, value):
        return re.sub(r'\s+', ' ', (value or '').strip().lower())

    def _normalize_code(self, value):
        text = str(value or '').strip()
        if not text or text.upper() in ('NULL', 'NONE', 'FALSE', '-'):
            return ''
        if re.fullmatch(r'\d+\.0+', text):
            text = text.split('.', 1)[0]
        return text

    def _clean_display_name(self, name, code):
        name = (name or '').strip() or code
        if not self.clean_name_prefix or not code:
            return name
        # "2010 - CMG - Linea..." → "CMG - Linea..."
        prefix = re.compile(r'^%s\s*[-–—:]\s*' % re.escape(str(code)), re.I)
        cleaned = prefix.sub('', name).strip()
        return cleaned or name

    def _map_columns(self, rows):
        if not rows:
            raise UserError(_("Il file e' vuoto."))

        start = 0
        idx_code, idx_name, idx_level = 0, 1, 2
        idx_parent = idx_category = None
        if self.has_header:
            headers = [self._normalize_header(h) for h in rows[0]]
            start = 1
            found = {
                'code': None, 'name': None, 'level': None,
                'parent': None, 'category': None,
            }
            for i, h in enumerate(headers):
                if h in HEADER_ASSET_ID and found['code'] is None:
                    found['code'] = i
                elif h in HEADER_NAME and found['name'] is None:
                    found['name'] = i
                elif h in HEADER_LEVEL and found['level'] is None:
                    found['level'] = i
                elif h in HEADER_PARENT and found['parent'] is None:
                    found['parent'] = i
                elif h in HEADER_CATEGORY and found['category'] is None:
                    found['category'] = i
            idx_code = found['code'] if found['code'] is not None else 0
            idx_name = found['name'] if found['name'] is not None else 1
            idx_level = found['level'] if found['level'] is not None else 2
            idx_parent = found['parent']
            idx_category = found['category']
            # Industry positional fallback: ID, Nome, Categoria, Padre, Livello
            if found['category'] is None and len(headers) >= 5:
                if 'categoria' in headers[2] or headers[2] == 'categoria attrezzatura':
                    idx_category = 2
                if found['parent'] is None and (
                    'padre' in headers[3] or headers[3] == 'id asset padre'
                ):
                    idx_parent = 3
                if found['level'] is None:
                    idx_level = 4

        parsed = []
        for offset, row in enumerate(rows[start:], start=start + 1):
            def cell(i):
                if i is None:
                    return ''
                return (row[i] if i < len(row) else '') or ''

            code = self._normalize_code(cell(idx_code))
            name = str(cell(idx_name)).strip()
            level_raw = str(cell(idx_level)).strip()
            parent_raw = self._normalize_code(cell(idx_parent)) if idx_parent is not None else ''
            category_raw = str(cell(idx_category)).strip() if idx_category is not None else ''
            if not code and not name and not level_raw:
                continue
            parsed.append({
                'row_number': offset,
                'code': code,
                'name': name or code,
                'level_raw': level_raw,
                'parent_raw': parent_raw,
                'category_raw': category_raw,
            })
        if not parsed:
            raise UserError(_("Nessuna riga dati trovata nel file."))
        return parsed

    def _normalize_level(self, value):
        key = self._normalize_header(str(value))
        if re.fullmatch(r'\d+\.0+', key):
            key = key.split('.', 1)[0]
        if key in LEVEL_ALIASES:
            return LEVEL_ALIASES[key]
        match = re.search(r'([0-6])', key)
        if match:
            return match.group(1)
        return False

    def _code_sort_key(self, code):
        text = str(code or '').strip()
        digits = re.sub(r'[^\d]', '', text)
        if digits:
            try:
                return (0, int(digits), text)
            except ValueError:
                pass
        return (1, 0, text.lower())

    def _code_as_int(self, code):
        digits = re.sub(r'[^\d]', '', str(code or ''))
        if not digits:
            return None
        try:
            return int(digits)
        except ValueError:
            return None

    def _common_prefix_len(self, a, b):
        n = 0
        for ca, cb in zip(str(a), str(b)):
            if ca != cb:
                break
            n += 1
        return n

    # ------------------------------------------------------------------
    # Level remap Industry → WBS 7 livelli
    # ------------------------------------------------------------------
    def _remap_levels_industry_extended(self, prepared):
        """
        File esteso:
          0 Azienda, 1 Stabilimento, 2 linee/facility/presse, 3 organi/mezzi
        WBS Maudal:
          0 Azienda, 1 Stabilimento, 2 Area, 3 Asset, 4 Organo, ...
        """
        by_code = {r['code']: r for r in prepared if r.get('code')}
        for row in prepared:
            fl = int(row.get('file_level') or row.get('level') or 0)
            cat_key = self._normalize_header(row.get('category_raw') or '')
            parent = by_code.get(row.get('parent_raw') or '')
            parent_file_level = int(parent['file_level']) if parent else None

            if fl <= 1:
                row['level'] = str(fl)
            elif fl == 2:
                if cat_key in AREA_LIKE_CATEGORIES:
                    row['level'] = '2'  # Area
                else:
                    row['level'] = '3'  # Asset / linea / pressa
            else:  # fl >= 3
                # Sotto Area → Asset L3; sotto Asset/Linea → Organo L4
                if parent and parent.get('level') == '2':
                    row['level'] = '3'
                elif parent_file_level == 2 and self._normalize_header(
                    parent.get('category_raw') or ''
                ) in AREA_LIKE_CATEGORIES:
                    row['level'] = '3'
                else:
                    row['level'] = '4'
        # Second pass: after parents got remapped, fix children of Area
        for row in prepared:
            parent = by_code.get(row.get('parent_raw') or '')
            if not parent:
                continue
            fl = int(row.get('file_level') or 0)
            if fl >= 3 and parent.get('level') == '2':
                row['level'] = '3'
            elif fl >= 3 and parent.get('level') == '3':
                row['level'] = '4'
            elif fl == 2 and parent.get('level') == '1':
                cat_key = self._normalize_header(row.get('category_raw') or '')
                row['level'] = '2' if cat_key in AREA_LIKE_CATEGORIES else '3'

    # ------------------------------------------------------------------
    # Categories
    # ------------------------------------------------------------------
    def _resolve_category_name(self, raw_name):
        raw = (raw_name or '').strip()
        if not raw:
            return False
        if not self.merge_categories:
            return raw
        key = self._normalize_header(raw)
        if key in CATEGORY_MERGE_ALIASES:
            return CATEGORY_MERGE_ALIASES[key]
        return raw

    def _get_or_create_category(self, raw_name, hierarchy_level, cache):
        name = self._resolve_category_name(raw_name)
        if not name:
            return False
        key = self._normalize_header(name)
        if key in cache:
            cat = cache[key]
            # allinea livello se categoria strutturale vuota / generica
            if hierarchy_level and cat.hierarchy_level != hierarchy_level:
                # non sovrascrivere Azienda/Stabilimento/Area se gia' corretti
                if cat.name not in ('Azienda', 'Stabilimento', 'Area') or not cat.hierarchy_level:
                    cat.hierarchy_level = hierarchy_level
            return cat

        Category = self.env['maintenance.equipment.category']
        cat = Category.search([('name', '=ilike', name)], limit=1)
        if not cat:
            # match senza spazi/punteggiatura
            compact = re.sub(r'[\s\-_/]+', '', key)
            for existing in Category.search([]):
                if re.sub(r'[\s\-_/]+', '', self._normalize_header(existing.name)) == compact:
                    cat = existing
                    break
        if not cat:
            cat = Category.create({
                'name': name,
                'hierarchy_level': hierarchy_level or '3',
            })
            if hasattr(cat, 'action_assign_wbs_icon'):
                cat.action_assign_wbs_icon()
        elif hierarchy_level and not cat.hierarchy_level:
            cat.hierarchy_level = hierarchy_level
        cache[key] = cat
        cache[self._normalize_header(cat.name)] = cat
        return cat

    # ------------------------------------------------------------------
    # Parent resolution
    # ------------------------------------------------------------------
    def _find_parent_code(self, row, candidates_by_level, strict=True):
        level = int(row['level'])
        if level <= 0:
            return False

        child_code = row['code']
        child_num = self._code_as_int(child_code)
        allowed_levels = [level - 1] if strict else list(range(0, level))

        best = None
        best_score = None
        for lvl in allowed_levels:
            for cand in candidates_by_level.get(str(lvl), []):
                if cand['code'] == child_code:
                    continue
                cand_num = cand.get('num')
                if child_num is not None and cand_num is not None:
                    if cand_num > child_num:
                        continue
                    level_gap = level - int(cand['level'])
                    prefix = self._common_prefix_len(str(cand_num), str(child_num))
                    score = (-level_gap, cand_num, prefix, len(str(cand['code'])))
                else:
                    prefix = self._common_prefix_len(cand['code'], child_code)
                    if prefix < 1:
                        continue
                    if prefix < max(2, len(cand['code']) // 2):
                        continue
                    level_gap = level - int(cand['level'])
                    score = (-level_gap, prefix, len(cand['code']), cand['code'])

                if best_score is None or score > best_score:
                    best_score = score
                    best = cand['code']
        return best

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def action_download_template(self):
        self.ensure_one()
        content = (
            "ID Asset;Nome attrezzatura;Categoria attrezzatura;ID Asset Padre;Livello\n"
            "0;Industry Srl;Azienda;NULL;0\n"
            "10;Stabilimento Nord;Stabilimento;0;1\n"
            "2010;Linea produzione 3 Strati;Linea produzione a 3 Strati;10;2\n"
            "2020;Unita processo A;Unita processo A;2010;3\n"
        )
        data = base64.b64encode(content.encode('utf-8'))
        attachment = self.env['ir.attachment'].create({
            'name': 'template_import_gerarchia_asset.csv',
            'type': 'binary',
            'datas': data,
            'mimetype': 'text/csv',
            'res_model': self._name,
            'res_id': self.id,
        })
        return {
            'type': 'ir.actions.act_url',
            'url': '/web/content/%s?download=true' % attachment.id,
            'target': 'self',
        }

    def action_preview(self):
        self.ensure_one()
        rows = self._prepare_rows()
        self.line_ids.unlink()
        Line = self.env['equipment.import.wizard.line']
        vals_list = []
        for row in rows:
            vals_list.append({
                'wizard_id': self.id,
                'row_number': row['row_number'],
                'hierarchy_code': row['code'],
                'name': row['name'],
                'hierarchy_level': row['level'],
                'parent_code': row.get('parent_code') or '',
                'category_name': row.get('category_name') or '',
                'status': row.get('status') or 'ok',
                'message': row.get('message') or '',
            })
        Line.create(vals_list)
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'new',
        }

    def _prepare_rows(self):
        raw_rows = self._decode_file()
        parsed = self._map_columns(raw_rows)

        prepared = []
        for item in parsed:
            file_level = self._normalize_level(item['level_raw'])
            status = 'ok'
            message = ''
            if not item['code']:
                status = 'error'
                message = _('Codice mancante')
            elif file_level is False:
                status = 'error'
                message = _('Livello non valido: %s') % item['level_raw']
            name = self._clean_display_name(item['name'], item['code'])
            prepared.append({
                **item,
                'name': name,
                'file_level': file_level or '2',
                'level': file_level or '2',
                'num': self._code_as_int(item['code']),
                'status': status,
                'message': message,
                'parent_code': item.get('parent_raw') or '',
                'category_name': '',
            })

        if self.level_map_mode == 'industry_extended':
            self._remap_levels_industry_extended(prepared)

        # Sort: by WBS level then code
        prepared.sort(
            key=lambda r: (int(r['level']) if r['level'] else 99, self._code_sort_key(r['code']))
        )

        candidates_by_level = defaultdict(list)
        if self.use_existing_parents:
            existing = self.env['maintenance.equipment'].search([
                ('hierarchy_code', '!=', False),
            ])
            for eq in existing:
                candidates_by_level[eq.hierarchy_level].append({
                    'code': eq.hierarchy_code,
                    'level': eq.hierarchy_level,
                    'num': self._code_as_int(eq.hierarchy_code),
                })

        codes_in_file = {r['code'] for r in prepared if r.get('code')}
        seen_codes = set()
        for row in prepared:
            if row['status'] == 'error':
                continue
            if row['code'] in seen_codes:
                row['status'] = 'error'
                row['message'] = _('Codice duplicato nel file')
                continue
            seen_codes.add(row['code'])

            # Padre esplicito ha priorita'
            explicit = row.get('parent_raw') or ''
            if explicit:
                if explicit in codes_in_file or (
                    self.use_existing_parents and self.env['maintenance.equipment'].search_count([
                        ('hierarchy_code', '=', explicit),
                    ])
                ):
                    row['parent_code'] = explicit
                else:
                    row['parent_code'] = explicit
                    row['status'] = 'warning'
                    row['message'] = _(
                        'Padre %s non trovato nel file (verra\' cercato in anagrafica)'
                    ) % explicit
            else:
                parent_code = self._find_parent_code(
                    row, candidates_by_level, strict=self.strict_parent_level)
                row['parent_code'] = parent_code or ''
                if int(row['level']) > 0 and not parent_code:
                    row['message'] = _('Nessun padre trovato (verra\' creato come radice)')
                    row['status'] = 'warning'

            cat_name = self._resolve_category_name(row.get('category_raw'))
            row['category_name'] = cat_name or ''

            candidates_by_level[row['level']].append({
                'code': row['code'],
                'level': row['level'],
                'num': row['num'],
            })
        return prepared

    def action_import(self):
        self.ensure_one()
        rows = self._prepare_rows()
        Equipment = self.env['maintenance.equipment'].with_context(
            skip_generate_children_wizard=True,
        )

        code_to_rec = {
            eq.hierarchy_code: eq
            for eq in Equipment.search([('hierarchy_code', '!=', False)])
        }
        category_cache = {}
        created = updated = skipped = 0
        logs = []
        self.line_ids.unlink()
        line_vals = []

        for row in rows:
            line = {
                'wizard_id': self.id,
                'row_number': row['row_number'],
                'hierarchy_code': row['code'],
                'name': row['name'],
                'hierarchy_level': row.get('level') or False,
                'parent_code': row.get('parent_code') or '',
                'category_name': row.get('category_name') or '',
                'status': row.get('status') or 'ok',
                'message': row.get('message') or '',
            }
            if row.get('status') == 'error':
                skipped += 1
                logs.append(_('Riga %s: saltata (%s)') % (row['row_number'], row.get('message')))
                line_vals.append(line)
                continue

            category = self._get_or_create_category(
                row.get('category_raw'), row['level'], category_cache,
            )
            vals = {
                'name': row['name'],
                'hierarchy_level': row['level'],
                'hierarchy_code': row['code'],
            }
            if category:
                vals['category_id'] = category.id

            try:
                existing = code_to_rec.get(row['code'])
                if existing:
                    if not self.update_existing:
                        skipped += 1
                        line['status'] = 'skipped'
                        line['message'] = _('Gia\' presente, non aggiornato')
                    else:
                        existing.write(vals)
                        updated += 1
                        line['status'] = 'updated'
                        line['message'] = _('Aggiornato')
                    code_to_rec[row['code']] = existing
                else:
                    rec = Equipment.create(vals)
                    created += 1
                    code_to_rec[row['code']] = rec
                    line['status'] = 'created'
                    line['message'] = _('Creato')
                    logs.append(_('Riga %s: creato %s (L%s)') % (
                        row['row_number'], row['code'], row['level']))
            except Exception as err:  # noqa: BLE001
                skipped += 1
                line['status'] = 'error'
                line['message'] = str(err)
                logs.append(_('Riga %s: errore %s') % (row['row_number'], err))
                _logger.exception("Import equipment row %s failed", row['row_number'])
            line_vals.append(line)

        # Second pass: parents (ordine per livello gia' rispettato in create)
        for row in rows:
            if row.get('status') == 'error':
                continue
            rec = code_to_rec.get(row['code'])
            if not rec:
                continue
            parent_code = row.get('parent_code')
            parent = code_to_rec.get(parent_code) if parent_code else False
            parent_id = parent.id if parent else False
            if rec.parent_id.id != parent_id:
                try:
                    rec.write({'parent_id': parent_id})
                except Exception as err:  # noqa: BLE001
                    logs.append(_(
                        'Codice %s: impossibile assegnare padre %s (%s)'
                    ) % (row['code'], parent_code, err))

        self.env['equipment.import.wizard.line'].create(line_vals)
        summary = _(
            "Import CSV/Excel/WBS completato.\n"
            "Creati: %(created)s\n"
            "Aggiornati: %(updated)s\n"
            "Saltati: %(skipped)s\n"
            "Mappa livelli: %(mode)s\n\n"
            "%(log)s"
        ) % {
            'created': created,
            'updated': updated,
            'skipped': skipped,
            'mode': dict(self._fields['level_map_mode'].selection).get(self.level_map_mode),
            'log': '\n'.join(logs[-200:]),
        }
        self.write({
            'state': 'done',
            'log_text': summary,
            'created_count': created,
            'updated_count': updated,
            'skipped_count': skipped,
        })
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'new',
        }

    def action_open_hierarchy(self):
        action = self.env['ir.actions.act_window']._for_xml_id(
            'maudal_maintenance_industry.action_equipment_hierarchy')
        return action


class EquipmentImportWizardLine(models.TransientModel):
    _name = 'equipment.import.wizard.line'
    _description = 'Riga anteprima import gerarchia'
    _order = 'row_number, id'

    wizard_id = fields.Many2one(
        comodel_name='equipment.import.wizard',
        required=True,
        ondelete='cascade',
    )
    row_number = fields.Integer(string='Riga')
    hierarchy_code = fields.Char(string='Codice')
    name = fields.Char(string='Nome')
    hierarchy_level = fields.Selection(
        selection=[
            ('0', 'L0 Azienda'),
            ('1', 'L1 Stabilimento'),
            ('2', 'L2 Area'),
            ('3', 'L3 Asset'),
            ('4', 'L4 Organo'),
            ('5', 'L5 Particolare'),
            ('6', 'L6 Ricambio / Parte'),
        ],
        string='Livello',
    )
    parent_code = fields.Char(string='Codice padre')
    category_name = fields.Char(string='Categoria')
    status = fields.Selection(
        selection=[
            ('ok', 'OK'),
            ('warning', 'Avviso'),
            ('error', 'Errore'),
            ('created', 'Creato'),
            ('updated', 'Aggiornato'),
            ('skipped', 'Saltato'),
        ],
        string='Stato',
    )
    message = fields.Char(string='Messaggio')
