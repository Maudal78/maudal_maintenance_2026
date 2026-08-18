# -*- coding: utf-8 -*-
import base64
import io
import logging
from collections import defaultdict
from datetime import date
from pathlib import Path

from odoo import api, fields, models, _
from odoo.exceptions import UserError

from .budget_xlsx_reader import normalize_cdc_code, parse_bozza_budget_rows

try:
    from odoo.addons.maudal_maintenance_industry.models.maintenance_request import (
        WORK_TYPE_SELECTION,
    )
except ImportError:  # pragma: no cover
    WORK_TYPE_SELECTION = [
        ('corrective', 'Correttiva'),
        ('preventive', 'Preventiva'),
        ('improvement', 'Migliorativa'),
        ('new_plant', 'Nuovo Impianto'),
        ('security', 'Sicurezza&Ambiente'),
        ('legal', 'Controllo di Legge'),
    ]

_logger = logging.getLogger(__name__)

# Mapping tipi bozza Excel → work_type Odoo / classe budget
BUDGET_TYPE_MAP = {
    'mp': 'preventive',
    'manutenzione programmata': 'preventive',
    'ordinario': 'preventive',
    'correttiva': 'corrective',
    'extra': 'improvement',
    'ni': 'new_plant',
    'nuovo impianto': 'new_plant',
    'sicurezza': 'security',
    'sicurezza&ambiente': 'security',
    'sicurezza e ambiente': 'security',
    'di legge': 'legal',
    'controllo di legge': 'legal',
    'esercizio': 'preventive',
    'migliorativa': 'improvement',
}

BUDGET_TYPE_SELECTION = [
    ('MP', 'MP — Manutenzione programmata'),
    ('NI', 'NI — Nuovo impianto / investimento'),
    ('Extra', 'Extra / straordinario'),
    ('Sicurezza', 'Sicurezza&Ambiente'),
    ('Ordinario', 'Ordinario / Controllo di Legge'),
    ('Correttiva', 'Correttiva'),
    ('other', 'Altro'),
]

SOURCE_SELECTION = [
    ('import', 'Import Excel'),
    ('carry', 'Riporto anno precedente'),
    ('request_analysis', 'Analisi richieste'),
    ('cost_analysis', 'Analisi costi ERP'),
    ('manual', 'Manuale'),
]


class MaintenanceBudgetYear(models.Model):
    _inherit = 'maintenance.budget.year'

    source_year_id = fields.Many2one(
        comodel_name='maintenance.budget.year',
        string='Anno base (riporto)',
        help="Budget precedente usato come base per proposte.",
    )
    proposal_note = fields.Html(string='Note proposta / metodologia')

    def action_open_import_wizard(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Importa bozza budget Excel'),
            'res_model': 'maintenance.budget.import.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_budget_year_id': self.id,
                'default_year': self.year,
            },
        }

    def action_open_propose_wizard(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Proponi budget anno successivo'),
            'res_model': 'maintenance.budget.propose.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_source_year_id': self.id,
                'default_target_year': (self.year or fields.Date.today().year) + 1,
            },
        }

    def action_align_cdc_to_wbs(self):
        """Allinea SOLO gli asset stub da import budget sotto padri WBS corretti.
        Non sposta asset gia' in gerarchia. Sincronizza wbs_code/wbs_path sulle linee.
        Per anni > 2026 azzera i CDC legacy."""
        self.ensure_one()
        Equipment = self.env['maintenance.equipment'].with_context(
            skip_generate_children_wizard=True,
        )
        # rompi eventuali auto-riferimenti sulla radice
        roots = Equipment.search([
            ('hierarchy_code', 'in', ['0', '000']),
        ])
        for root in roots:
            if root.parent_id and root.parent_id.id == root.id:
                root.parent_id = False

        by_code = {}
        for eq in Equipment.search([('hierarchy_code', '!=', False)], order='id asc'):
            code = normalize_cdc_code(eq.hierarchy_code)
            if not code:
                continue
            is_stub = 'Creato da import budget' in str(eq.note or '')
            if code not in by_code:
                by_code[code] = eq
            elif not is_stub and 'Creato da import budget' in str(by_code[code].note or ''):
                by_code[code] = eq

        reparented = 0
        remapped = 0
        stubs = Equipment.search([
            ('note', 'ilike', 'Creato da import budget'),
            ('hierarchy_code', '!=', False),
        ])
        for eq in stubs:
            code = normalize_cdc_code(eq.hierarchy_code)
            if not code:
                continue
            parent_eq = self._find_family_plant_anchor(code, by_code, exclude=eq)
            if not parent_eq:
                parent_eq = self._find_wbs_parent_for_cdc(code, by_code, current_eq=eq)
            if not parent_eq:
                continue
            # sicurezza: mai auto-padre / cicli
            if parent_eq.id == eq.id:
                continue
            # evita cicli: parent non deve essere discendente di eq
            walk = parent_eq
            cyclic = False
            while walk:
                if walk.id == eq.id:
                    cyclic = True
                    break
                walk = walk.parent_id
            if cyclic:
                continue
            # evita padre stub se esiste ancora meglio
            if 'Creato da import budget' in str(parent_eq.note or ''):
                alt = self._find_family_plant_anchor(code, by_code, exclude=eq)
                if alt and alt.id != eq.id:
                    parent_eq = alt
            want_lvl = self._sibling_level_in_family(code, parent_eq, by_code) or self._child_level_under(parent_eq)
            vals = {}
            if eq.parent_id.id != parent_eq.id:
                vals['parent_id'] = parent_eq.id
            if eq.hierarchy_level != want_lvl:
                vals['hierarchy_level'] = want_lvl
            if vals:
                try:
                    eq.write(vals)
                    reparented += 1
                except Exception as err:  # noqa: BLE001
                    _logger.warning('Allinea stub CDC %s fallito: %s', code, err)

        # ricalcola progressive bottom-up via invalidate
        all_eq = Equipment.search([('hierarchy_code', '!=', False)])
        all_eq._compute_progressive_code()

        for line in self.line_ids:
            eq = line.equipment_id
            if not eq:
                continue
            code = normalize_cdc_code(line.cdc_code or eq.hierarchy_code or '')
            if code and code in by_code:
                preferred = by_code[code]
                if preferred and preferred != eq:
                    line.equipment_id = preferred
                    remapped += 1
                    eq = preferred
            vals = {
                'wbs_code': eq.unique_code or False,
                'wbs_path': eq.progressive_code or False,
            }
            if self.year and self.year > 2026:
                vals['cdc_code'] = False
            elif not line.cdc_code and eq.hierarchy_code:
                vals['cdc_code'] = normalize_cdc_code(eq.hierarchy_code)
            line.write(vals)

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Allineamento CDC → WBS'),
                'message': _(
                    'Stub riposizionati: %(r)s. Linee rimappate: %(m)s. '
                    'Codici WBS aggiornati (CDC legacy solo su 2026).'
                ) % {'r': reparented, 'm': remapped},
                'type': 'success',
                'sticky': False,
            },
        }

    @api.model
    def _sibling_level_in_family(self, code, parent_eq, by_code):
        if not code or not str(code).isdigit() or not parent_eq:
            return False
        fam = int(code) // 1000
        levels = []
        for pcode, eq in by_code.items():
            if not str(pcode).isdigit():
                continue
            if int(pcode) // 1000 != fam:
                continue
            if eq.parent_id != parent_eq:
                continue
            if 'Creato da import budget' in str(eq.note or ''):
                continue
            if eq.hierarchy_level:
                levels.append(eq.hierarchy_level)
        return levels[0] if levels else False

    @api.model
    def _find_family_plant_anchor(self, code, by_code, exclude=None):
        """Stabilimento/area dove vivono gia' gli asset della stessa famiglia CDC."""
        if not code or not str(code).isdigit():
            return False
        fam = int(code) // 1000
        for pcode, eq in by_code.items():
            if exclude and eq.id == exclude.id:
                continue
            if not str(pcode).isdigit():
                continue
            if int(pcode) // 1000 != fam:
                continue
            if 'Creato da import budget' in str(eq.note or ''):
                continue
            # preferisci padre L1/L2 dell'asset di famiglia
            cur = eq.parent_id
            while cur and cur.hierarchy_level and cur.hierarchy_level.isdigit() and int(cur.hierarchy_level) > 2:
                cur = cur.parent_id
            if cur and cur.hierarchy_level in ('1', '2'):
                return cur
            if eq.parent_id and eq.parent_id.hierarchy_level in ('1', '2'):
                return eq.parent_id
        return False

    @api.model
    def _child_level_under(self, parent):
        if not parent or not parent.hierarchy_level or not str(parent.hierarchy_level).isdigit():
            return '3'
        return str(min(6, int(parent.hierarchy_level) + 1))

    @api.model
    def _find_wbs_parent_for_cdc(self, code, by_code, current_eq=None):
        """Trova il padre WBS piu' plausibile per un CDC numerico Industry."""
        if not code or not str(code).isdigit():
            return False
        child_num = int(code)
        best = None
        best_score = None
        for pcode, eq in by_code.items():
            if current_eq and eq.id == current_eq.id:
                continue
            if not str(pcode).isdigit():
                continue
            pnum = int(pcode)
            if pnum >= child_num:
                continue
            same_family = (pnum // 1000) == (child_num // 1000) or (
                pnum < 1000 and child_num < 1000
            )
            roundness = 0
            if pnum % 1000 == 0:
                roundness = 3
            elif pnum % 100 == 0:
                roundness = 2
            elif pnum % 10 == 0:
                roundness = 1
            prefix = 0
            sa, sb = str(pnum), str(child_num)
            for ca, cb in zip(sa, sb):
                if ca != cb:
                    break
                prefix += 1
            try:
                plvl = int(eq.hierarchy_level or 0)
            except ValueError:
                plvl = 0
            score = (
                1 if same_family else 0,
                roundness,
                prefix,
                pnum,
                -abs(3 - plvl) if same_family else 0,
            )
            if best_score is None or score > best_score:
                best_score = score
                best = eq
        if best:
            return best
        # Fallback: ancora della famiglia (es. CMG 2xxx → padre dello stabilimento
        # dove vivono gia' 2010/2020 non-stub)
        fam = child_num // 1000
        for pcode, eq in by_code.items():
            if current_eq and eq.id == current_eq.id:
                continue
            if not str(pcode).isdigit():
                continue
            if int(pcode) // 1000 != fam:
                continue
            note = str(eq.note or '')
            if 'Creato da import budget' in note:
                continue
            # usa il padre dell'asset di famiglia (stabilimento/area)
            if eq.parent_id and eq.parent_id.hierarchy_level in ('1', '2'):
                return eq.parent_id
            if eq.parent_id:
                return eq.parent_id
        return False


class MaintenanceBudgetLine(models.Model):
    _inherit = 'maintenance.budget.line'

    cdc_code = fields.Char(
        string='CDC legacy',
        index=True,
        help="Codice CDC della bozza Excel (solo riferimento storico 2026). "
             "Negli anni successivi si usano i codici WBS nuovi.",
    )
    wbs_code = fields.Char(
        string='Codice WBS',
        index=True,
        help="Codice univoco asset WBS (unique_code), usato da 2027 in poi.",
    )
    wbs_path = fields.Char(
        string='Percorso WBS',
        help="Codice progressivo gerarchico padre/figlio (progressive_code).",
    )
    budget_type = fields.Selection(
        selection=BUDGET_TYPE_SELECTION,
        string='Classe spesa',
        index=True,
    )
    work_type = fields.Selection(
        selection=WORK_TYPE_SELECTION,
        string='Tipo manutenzione',
    )
    amount_ke = fields.Float(
        string='Importo k€',
        digits=(16, 3),
        help="Importo in migliaia di euro (come nel file bozza).",
    )
    source_type = fields.Selection(
        selection=SOURCE_SELECTION,
        string='Origine linea',
        default='manual',
        index=True,
    )
    proposal_basis = fields.Text(
        string='Base proposta',
        help="Spiegazione analitica (budget precedente, richieste, costi).",
    )
    origin_line_id = fields.Many2one(
        comodel_name='maintenance.budget.line',
        string='Linea anno precedente',
        copy=False,
    )
    request_count = fields.Integer(
        string='N. richieste analizzate',
        help="Usato nelle linee generate da analisi richieste.",
    )

    @api.onchange('equipment_id')
    def _onchange_equipment_wbs_codes(self):
        for rec in self:
            if rec.equipment_id:
                rec.wbs_code = rec.equipment_id.unique_code or False
                rec.wbs_path = rec.equipment_id.progressive_code or False

    @api.model_create_multi
    def create(self, vals_list):
        Equipment = self.env['maintenance.equipment']
        for vals in vals_list:
            eq_id = vals.get('equipment_id')
            if eq_id and (not vals.get('wbs_code') or not vals.get('wbs_path')):
                eq = Equipment.browse(eq_id)
                vals.setdefault('wbs_code', eq.unique_code or False)
                vals.setdefault('wbs_path', eq.progressive_code or False)
        return super().create(vals_list)

    def write(self, vals):
        res = super().write(vals)
        if 'equipment_id' in vals:
            for rec in self.filtered('equipment_id'):
                updates = {}
                if rec.wbs_code != (rec.equipment_id.unique_code or False):
                    updates['wbs_code'] = rec.equipment_id.unique_code or False
                if rec.wbs_path != (rec.equipment_id.progressive_code or False):
                    updates['wbs_path'] = rec.equipment_id.progressive_code or False
                if updates:
                    super(MaintenanceBudgetLine, rec).write(updates)
        return res

    @api.onchange('amount_ke')
    def _onchange_amount_ke(self):
        for rec in self:
            if rec.amount_ke is not False and rec.amount_ke is not None:
                rec.amount_planned = (rec.amount_ke or 0.0) * 1000.0

    @api.onchange('amount_planned')
    def _onchange_amount_planned_ke(self):
        for rec in self:
            if rec.amount_planned:
                rec.amount_ke = (rec.amount_planned or 0.0) / 1000.0


class MaintenanceBudgetImportWizard(models.TransientModel):
    _name = 'maintenance.budget.import.wizard'
    _description = 'Import bozza budget Excel (CDC → asset WBS)'

    year = fields.Integer(
        string='Anno budget',
        required=True,
        default=2026,
    )
    budget_year_id = fields.Many2one(
        comodel_name='maintenance.budget.year',
        string='Budget esistente',
        help="Se vuoto viene creato/riusato il budget per l'anno indicato.",
    )
    company_id = fields.Many2one(
        comodel_name='res.company',
        required=True,
        default=lambda self: self.env.company,
    )
    data_file = fields.Binary(string='File Excel (.xlsx)', required=False)
    filename = fields.Char()
    use_module_file = fields.Boolean(
        string='Usa file modulo BozzaBDGT2026',
        default=True,
        help="Importa BozzaBDGT2026_Mau_Ver2.0 Rev1.xlsx incluso nel modulo.",
    )
    sheet_name = fields.Char(
        string='Foglio',
        default='Budget2026_Mau_Ver3.0',
    )
    only_with_amount = fields.Boolean(
        string='Solo righe con importo',
        default=True,
        help="Se attivo importa solo le CDC con k€ valorizzato.",
    )
    replace_existing_lines = fields.Boolean(
        string='Sostituisci linee esistenti',
        default=True,
    )
    create_missing_equipment = fields.Boolean(
        string='Crea asset WBS mancanti',
        default=True,
        help="Se il CDC non esiste, crea un'attrezzatura con hierarchy_code = CDC.",
    )
    state = fields.Selection(
        [('draft', 'Draft'), ('done', 'Done')],
        default='draft',
    )
    log_text = fields.Text(string='Esito', readonly=True)
    matched_count = fields.Integer(readonly=True)
    created_eq_count = fields.Integer(readonly=True)
    line_count = fields.Integer(readonly=True)
    total_amount = fields.Float(readonly=True)

    def _get_xlsx_bytes(self):
        self.ensure_one()
        if self.use_module_file and not self.data_file:
            path = Path(__file__).resolve().parent.parent / (
                'BozzaBDGT2026_Mau_Ver2.0 Rev1.xlsx'
            )
            if not path.exists():
                raise UserError(_(
                    'File modulo non trovato: %s. Carica un Excel.',
                    path.name,
                ))
            return path.read_bytes()
        if not self.data_file:
            raise UserError(_('Carica un file Excel oppure attiva "Usa file modulo".'))
        return base64.b64decode(self.data_file)

    def _equipment_index(self):
        Equipment = self.env['maintenance.equipment']
        by_code = {}
        # preferisci asset non-stub
        for eq in Equipment.search(
            [('hierarchy_code', '!=', False)],
            order='id asc',
        ):
            code = normalize_cdc_code(eq.hierarchy_code)
            if not code:
                continue
            is_stub = eq.note and 'Creato da import budget' in (eq.note or '')
            if code not in by_code:
                by_code[code] = eq
            elif is_stub:
                continue
            else:
                # sostituisci stub precedente
                prev = by_code[code]
                if prev.note and 'Creato da import budget' in (prev.note or ''):
                    by_code[code] = eq
        return by_code

    def _fallback_root(self):
        Equipment = self.env['maintenance.equipment']
        root = Equipment.search([
            '|',
            ('hierarchy_code', 'in', ['0', '000', '999']),
            ('name', 'ilike', 'Industry'),
        ], order='hierarchy_level asc, id asc', limit=1)
        return root

    def _find_parent_equipment(self, code, by_code):
        return self.env['maintenance.budget.year']._find_wbs_parent_for_cdc(
            code, by_code, current_eq=None,
        )

    def _ensure_equipment(self, cdc_code, cdc_label, asset_class, by_code):
        Equipment = self.env['maintenance.equipment'].with_context(
            skip_generate_children_wizard=True,
        )
        code = normalize_cdc_code(cdc_code)
        if code in by_code:
            eq = by_code[code]
            # se e' uno stub budget e esiste un gemello "vero", usa quello
            if eq.note and 'Creato da import budget' in (eq.note or ''):
                better = Equipment.search([
                    ('hierarchy_code', '=', code),
                    ('id', '!=', eq.id),
                    '|',
                    ('note', '=', False),
                    ('note', 'not ilike', 'Creato da import budget'),
                ], limit=1)
                if better:
                    by_code[code] = better
                    return better, False
            return eq, False
        # soft match on label / classe
        label = (cdc_label or '').strip()
        short = ''
        if ' - ' in label:
            short = label.split(' - ', 1)[-1].strip()
        eq = self.env['maintenance.equipment']
        if label:
            eq = Equipment.search([
                '|',
                ('name', '=', label),
                ('name', 'ilike', label[:40]),
            ], limit=1)
        if not eq and short:
            eq = Equipment.search([('name', 'ilike', short[:40])], limit=1)
        if eq:
            if not eq.hierarchy_code:
                eq.hierarchy_code = code
            by_code[code] = eq
            return eq, False
        if not self.create_missing_equipment:
            return self.env['maintenance.equipment'], False

        parent = self._find_parent_equipment(code, by_code)
        if not parent:
            parent = self._fallback_root()
        name = label or asset_class or ('CDC %s' % code)
        want_lvl = self.env['maintenance.budget.year']._child_level_under(parent)
        vals = {
            'name': name[:200],
            'hierarchy_code': code,
            'hierarchy_level': want_lvl,
            'note': _('Creato da import budget 2026 (CDC %s).') % code,
        }
        if parent:
            vals['parent_id'] = parent.id
        eq = Equipment.create(vals)
        by_code[code] = eq
        return eq, True

    def _map_budget_type(self, raw):
        text = (raw or '').strip()
        key = text.lower()
        work = BUDGET_TYPE_MAP.get(key, 'preventive')
        # normalize selection key
        known = {k for k, _ in BUDGET_TYPE_SELECTION}
        btype = text if text in known else (
            'MP' if key in ('mp', 'ordinario', 'esercizio') else
            'NI' if key in ('ni', 'nuovo impianto') else
            'Extra' if key == 'extra' else
            'Sicurezza' if key == 'sicurezza' else
            'Correttiva' if key == 'correttiva' else
            'other'
        )
        return btype, work

    def action_import(self):
        self.ensure_one()
        raw = self._get_xlsx_bytes()
        try:
            rows = parse_bozza_budget_rows(
                io.BytesIO(raw), sheet_name=self.sheet_name or None,
            )
        except Exception as err:  # noqa: BLE001
            raise UserError(_('Lettura Excel fallita: %s') % err) from err
        if not rows:
            raise UserError(_('Nessuna riga CDC trovata nel foglio.'))

        BudgetYear = self.env['maintenance.budget.year']
        BudgetLine = self.env['maintenance.budget.line']
        budget = self.budget_year_id
        if not budget:
            budget = BudgetYear.search([
                ('year', '=', self.year),
                ('company_id', '=', self.company_id.id),
            ], limit=1)
        if not budget:
            budget = BudgetYear.create({
                'year': self.year,
                'company_id': self.company_id.id,
                'state': 'draft',
                'note': _(
                    '<p>Importato da BozzaBDGT2026 (file Excel). '
                    'Base per proposte anni successivi.</p>'
                ),
            })
        else:
            if budget.state == 'closed':
                raise UserError(_('Il budget %s e\' chiuso.') % budget.year)

        if self.replace_existing_lines and budget.line_ids:
            budget.line_ids.filtered(lambda l: l.state != 'transferred').unlink()

        by_code = self._equipment_index()
        line_vals = []
        matched = created_eq = skipped = 0
        total = 0.0
        unmatched = []

        for row in rows:
            amount_ke = row.get('amount_ke')
            if self.only_with_amount and (amount_ke is None or amount_ke == 0):
                skipped += 1
                continue
            if amount_ke is None:
                amount_ke = 0.0
            amount = round(amount_ke * 1000.0, 2)
            eq, was_created = self._ensure_equipment(
                row['cdc'], row['cdc_label'], row['asset_class'], by_code,
            )
            if not eq:
                unmatched.append(normalize_cdc_code(row['cdc']))
                continue
            if was_created:
                created_eq += 1
            else:
                matched += 1
            btype, work = self._map_budget_type(row.get('budget_type'))
            work_desc = (row.get('work_desc') or '').strip()
            cdc_label = (row.get('cdc_label') or '').strip()
            name = work_desc or cdc_label or eq.name
            if len(name) > 200:
                name = name[:197] + '...'
            desc_bits = [
                cdc_label,
                row.get('asset_class') or '',
                work_desc,
                _('Tipo: %s') % (row.get('budget_type') or '—'),
                _('CDC: %s') % normalize_cdc_code(row['cdc']),
            ]
            description = '<br/>'.join(html_escape(x) for x in desc_bits if x)
            try:
                sequence = int(float(row.get('seq') or 10))
            except (TypeError, ValueError):
                sequence = 10
            line_vals.append({
                'budget_year_id': budget.id,
                'sequence': sequence,
                'name': name,
                'equipment_id': eq.id,
                'cdc_code': normalize_cdc_code(row['cdc']),
                'wbs_code': eq.unique_code or False,
                'wbs_path': eq.progressive_code or False,
                'budget_type': btype,
                'work_type': work,
                'amount_ke': amount_ke,
                'amount_planned': amount,
                'description': description,
                'source_type': 'import',
                'state': 'draft',
                'proposal_basis': _(
                    'Import BozzaBDGT2026 riga %(row)s — %(ke)s k€ | WBS %(wbs)s'
                ) % {
                    'row': row.get('row'),
                    'ke': amount_ke,
                    'wbs': eq.unique_code or eq.progressive_code or '',
                },
            })
            total += amount

        if line_vals:
            BudgetLine.create(line_vals)
        if not budget.amount_planned_total:
            budget.amount_planned_total = total
        else:
            budget.amount_planned_total = max(budget.amount_planned_total, total)

        # Allinea padri/figli CDC alla gerarchia WBS e sincronizza codici nuovi
        budget.action_align_cdc_to_wbs()

        log = _(
            'Import completato.\n'
            'Budget: %(budget)s\n'
            'Linee create: %(lines)s\n'
            'Asset gia\' presenti: %(matched)s\n'
            'Asset creati: %(created)s\n'
            'Righe saltate (senza importo): %(skipped)s\n'
            'CDC non abbinati: %(unmatched)s\n'
            'Totale: %(total).2f EUR (%(ke).1f k€)'
        ) % {
            'budget': budget.display_name,
            'lines': len(line_vals),
            'matched': matched,
            'created': created_eq,
            'skipped': skipped,
            'unmatched': len(unmatched),
            'total': total,
            'ke': total / 1000.0,
        }
        if unmatched:
            log += '\n' + ', '.join(unmatched[:40])
            if len(unmatched) > 40:
                log += '...'

        self.write({
            'state': 'done',
            'budget_year_id': budget.id,
            'log_text': log,
            'matched_count': matched,
            'created_eq_count': created_eq,
            'line_count': len(line_vals),
            'total_amount': total,
        })
        return {
            'type': 'ir.actions.act_window',
            'name': budget.display_name,
            'res_model': 'maintenance.budget.year',
            'res_id': budget.id,
            'view_mode': 'form',
            'target': 'current',
        }


def html_escape(text):
    return (
        str(text)
        .replace('&', '&amp;')
        .replace('<', '&lt;')
        .replace('>', '&gt;')
    )


class MaintenanceBudgetProposeWizard(models.TransientModel):
    _name = 'maintenance.budget.propose.wizard'
    _description = 'Proposta budget anno successivo da storico'

    source_year_id = fields.Many2one(
        comodel_name='maintenance.budget.year',
        string='Budget base',
        required=True,
        default=lambda self: self.env['maintenance.budget.year'].search(
            [('year', '=', 2026)], limit=1
        ),
        help="Di solito il budget 2026 importato.",
    )
    target_year = fields.Integer(
        string='Anno target',
        required=True,
        default=2027,
    )
    company_id = fields.Many2one(
        related='source_year_id.company_id',
        store=True,
    )
    carry_factor = fields.Float(
        string='Fattore riporto budget (%)',
        default=100.0,
        help="Percentuale del budget anno base da proporre (es. 100 = stesso importo).",
    )
    include_zero_carry = fields.Boolean(
        string='Riporta anche linee a 0 del base',
        default=False,
    )
    analyze_requests = fields.Boolean(
        string='Analizza richieste (passate + in corso)',
        default=True,
    )
    request_lookback_years = fields.Integer(
        string='Anni storico richieste',
        default=2,
        help="Include richieste chiuse degli ultimi N anni + tutte quelle aperte.",
    )
    request_uplift = fields.Float(
        string='Maggiorazione da richieste (%)',
        default=10.0,
        help="Se lo storico spese richieste supera il riporto, usa max(riporto, storico×(1+maggiorazione)).",
    )
    analyze_costs = fields.Boolean(
        string='Analizza interfaccia costi ERP',
        default=True,
    )
    include_assets_with_activity = fields.Boolean(
        string='Proponi asset WBS con attivita\' anche senza budget base',
        default=True,
        help="Aggiunge linee per asset con richieste/costi anche se assenti nel budget base.",
    )
    min_propose_amount = fields.Monetary(
        string='Importo minimo proposta',
        currency_field='currency_id',
        default=0.0,
    )
    currency_id = fields.Many2one(related='source_year_id.currency_id')
    replace_target_lines = fields.Boolean(
        string='Sostituisci linee draft del target',
        default=True,
    )
    state = fields.Selection([('draft', 'Draft'), ('done', 'Done')], default='draft')
    log_text = fields.Text(readonly=True)
    target_budget_id = fields.Many2one(
        comodel_name='maintenance.budget.year',
        readonly=True,
    )

    def _request_domain(self):
        self.ensure_one()
        today = fields.Date.context_today(self)
        start_year = (self.target_year or today.year) - (self.request_lookback_years or 1)
        start = date(start_year, 1, 1)
        # aperte (non chiuse) + chiuse/eseguite nel lookback
        return [
            '|',
            ('work_state', 'not in', ('closed',)),
            '&',
            ('work_state', 'in', ('done', 'closed')),
            '|',
            ('schedule_date', '>=', fields.Datetime.to_datetime(start)),
            ('create_date', '>=', fields.Datetime.to_datetime(start)),
        ]

    def _aggregate_requests(self):
        """Per equipment: amount, count, by work_type, sample names."""
        Request = self.env['maintenance.request']
        domain = self._request_domain() + [('equipment_id', '!=', False)]
        data = defaultdict(lambda: {
            'amount': 0.0,
            'count': 0,
            'by_type': defaultdict(float),
            'open_amount': 0.0,
            'titles': [],
        })
        for req in Request.search(domain):
            eq = req.equipment_id
            # risali a livello budget tipico (asset L3) se organo/particolare
            target_eq = eq
            while (
                target_eq.parent_id
                and target_eq.hierarchy_level
                and target_eq.hierarchy_level.isdigit()
                and int(target_eq.hierarchy_level) > 3
            ):
                target_eq = target_eq.parent_id
            amt = req.amount_actual or req.amount_planned or 0.0
            # stima da ricambi se nessun importo
            if not amt and hasattr(req, 'spare_line_ids'):
                try:
                    amt = sum(
                        (l.qty or 0) * (l.price_unit or 0)
                        for l in req.spare_line_ids
                    )
                except Exception:  # noqa: BLE001
                    amt = 0.0
            bucket = data[target_eq.id]
            bucket['amount'] += amt
            bucket['count'] += 1
            wtype = getattr(req, 'work_type', False) or 'corrective'
            bucket['by_type'][wtype] += amt or 1.0
            if getattr(req, 'work_state', '') not in ('done', 'closed'):
                bucket['open_amount'] += amt
            if len(bucket['titles']) < 3 and req.name:
                bucket['titles'].append(req.name)
        return data

    def _aggregate_costs(self):
        Cost = self.env['equipment.cost.interface']
        today = fields.Date.context_today(self)
        years = list(range(
            (self.target_year or today.year) - (self.request_lookback_years or 1),
            self.target_year or today.year,
        ))
        data = defaultdict(float)
        if 'equipment.cost.interface' not in self.env:
            return data
        domain = [
            ('equipment_id', '!=', False),
            ('amount_type', 'in', ('actual', 'budget')),
        ]
        if years:
            domain.append(('fiscal_year', 'in', years))
        for line in Cost.search(domain):
            data[line.equipment_id.id] += abs(line.amount or 0.0)
        return data

    def _dominant_work_type(self, by_type):
        if not by_type:
            return 'preventive'
        return max(by_type.items(), key=lambda kv: kv[1])[0]

    def action_propose(self):
        self.ensure_one()
        if self.target_year <= self.source_year_id.year:
            raise UserError(_('L\'anno target deve essere successivo al budget base.'))

        BudgetYear = self.env['maintenance.budget.year']
        BudgetLine = self.env['maintenance.budget.line']
        target = BudgetYear.search([
            ('year', '=', self.target_year),
            ('company_id', '=', self.source_year_id.company_id.id),
        ], limit=1)
        if not target:
            target = BudgetYear.create({
                'year': self.target_year,
                'company_id': self.source_year_id.company_id.id,
                'state': 'draft',
                'source_year_id': self.source_year_id.id,
                'note': _(
                    '<p>Proposta automatica basata su budget %(y)s, '
                    'richieste di lavoro e costi asset WBS.</p>'
                ) % {'y': self.source_year_id.year},
            })
        else:
            target.source_year_id = self.source_year_id
            if target.state == 'closed':
                raise UserError(_('Budget target chiuso.'))

        if self.replace_target_lines:
            target.line_ids.filtered(
                lambda l: l.state == 'draft'
                and not l.origin_request_id
                and l.source_type in (
                    'carry', 'request_analysis', 'cost_analysis', 'import',
                )
            ).unlink()

        req_data = self._aggregate_requests() if self.analyze_requests else {}
        cost_data = self._aggregate_costs() if self.analyze_costs else {}
        factor = (self.carry_factor or 100.0) / 100.0
        uplift = 1.0 + ((self.request_uplift or 0.0) / 100.0)

        # 1) linee da budget base (solo quelle in redazione)
        proposed = {}  # equipment_id -> vals accumulator
        for line in self.source_year_id.line_ids.filtered(
            lambda l: l.state != 'cancelled' and l.count_in_budget
        ):
            if not line.equipment_id:
                continue
            if not self.include_zero_carry and not line.amount_planned:
                continue
            carry_amt = (line.amount_planned or 0.0) * factor
            eq_id = line.equipment_id.id
            basis = [
                _('Riporto %(y)s: %(amt).0f EUR (×%(f).0f%%)') % {
                    'y': self.source_year_id.year,
                    'amt': line.amount_planned or 0.0,
                    'f': self.carry_factor or 100,
                }
            ]
            req_amt = 0.0
            req_count = 0
            work_type = line.work_type or 'preventive'
            if eq_id in req_data:
                info = req_data[eq_id]
                req_amt = (info['amount'] or 0.0) * uplift
                req_count = info['count']
                work_type = self._dominant_work_type(info['by_type']) or work_type
                basis.append(_(
                    'Richieste: n=%(n)s storico=%(a).0f open=%(o).0f → proposto %(p).0f'
                ) % {
                    'n': info['count'],
                    'a': info['amount'],
                    'o': info['open_amount'],
                    'p': req_amt,
                })
            cost_amt = (cost_data.get(eq_id) or 0.0) * uplift
            if cost_amt:
                basis.append(_('Costi ERP: %(a).0f → %(p).0f') % {
                    'a': cost_data.get(eq_id) or 0.0, 'p': cost_amt,
                })
            amount = max(carry_amt, req_amt, cost_amt)
            source = 'carry'
            if amount == req_amt and req_amt > carry_amt:
                source = 'request_analysis'
            elif amount == cost_amt and cost_amt > carry_amt and cost_amt > req_amt:
                source = 'cost_analysis'
            if amount < (self.min_propose_amount or 0.0):
                continue
            key = (eq_id, line.budget_type or 'other', (line.name or '')[:80])
            if key in proposed:
                proposed[key]['amount_planned'] += amount
                proposed[key]['proposal_basis'] += '\n' + '\n'.join(basis)
            else:
                proposed[key] = {
                    'budget_year_id': target.id,
                    'name': line.name,
                    'equipment_id': eq_id,
                    # anni successivi: solo codici WBS nuovi, niente CDC legacy
                    'cdc_code': False,
                    'wbs_code': line.equipment_id.unique_code or False,
                    'wbs_path': line.equipment_id.progressive_code or False,
                    'budget_type': line.budget_type,
                    'work_type': work_type,
                    'amount_planned': amount,
                    'amount_ke': amount / 1000.0,
                    'source_type': source,
                    'origin_line_id': line.id,
                    'request_count': req_count,
                    'proposal_basis': '\n'.join(basis),
                    'description': line.description,
                    'maintenance_team_id': line.maintenance_team_id.id,
                    'state': 'draft',
                    'sequence': line.sequence or 10,
                    'count_in_budget': True,
                }

        # 2) asset con attivita' senza linea base
        if self.include_assets_with_activity:
            covered = {v['equipment_id'] for v in proposed.values()}
            Equipment = self.env['maintenance.equipment']
            for eq_id, info in req_data.items():
                if eq_id in covered:
                    continue
                amount = (info['amount'] or 0.0) * uplift
                if not amount and info['count']:
                    # placeholder minimo se ci sono richieste senza importo
                    amount = max(self.min_propose_amount or 0.0, 500.0)
                cost_amt = (cost_data.get(eq_id) or 0.0) * uplift
                amount = max(amount, cost_amt)
                if amount < (self.min_propose_amount or 0.0) and not info['count']:
                    continue
                eq = Equipment.browse(eq_id)
                work_type = self._dominant_work_type(info['by_type'])
                btype = {
                    'preventive': 'MP',
                    'corrective': 'Correttiva',
                    'security': 'Sicurezza',
                    'legal': 'Ordinario',
                    'new_plant': 'NI',
                    'improvement': 'Extra',
                }.get(work_type, 'MP')
                titles = ', '.join(info['titles'][:2]) or eq.name
                proposed[(eq_id, btype, 'activity')] = {
                    'budget_year_id': target.id,
                    'name': _('Proposta da attivita\': %s') % titles[:160],
                    'equipment_id': eq_id,
                    'cdc_code': False,
                    'wbs_code': eq.unique_code or False,
                    'wbs_path': eq.progressive_code or False,
                    'budget_type': btype,
                    'work_type': work_type,
                    'amount_planned': amount,
                    'amount_ke': amount / 1000.0,
                    'source_type': 'request_analysis',
                    'request_count': info['count'],
                    'proposal_basis': _(
                        'Asset con %(n)s richieste (storico+aperte). '
                        'Spesa stimata %(a).0f, open %(o).0f. WBS %(wbs)s'
                    ) % {
                        'n': info['count'],
                        'a': info['amount'],
                        'o': info['open_amount'],
                        'wbs': eq.unique_code or eq.progressive_code or '',
                    },
                    'state': 'draft',
                    'sequence': 900,
                }

        vals_list = list(proposed.values())
        if vals_list:
            BudgetLine.create(vals_list)
        total = sum(v['amount_planned'] for v in vals_list)
        target.amount_planned_total = total
        # Assicura: niente CDC legacy, solo WBS nuovi
        target.action_align_cdc_to_wbs()
        target.proposal_note = _(
            '<p>Generato il %(date)s da budget %(src)s.</p>'
            '<ul>'
            '<li>Fattore riporto: %(carry)s%%</li>'
            '<li>Analisi richieste: %(req)s (lookback %(look)s anni, uplift %(up)s%%)</li>'
            '<li>Analisi costi ERP: %(cost)s</li>'
            '<li>Linee proposte: %(n)s — totale %(tot).2f EUR</li>'
            '</ul>'
        ) % {
            'date': fields.Date.context_today(self),
            'src': self.source_year_id.year,
            'carry': self.carry_factor,
            'req': _('si') if self.analyze_requests else _('no'),
            'look': self.request_lookback_years,
            'up': self.request_uplift,
            'cost': _('si') if self.analyze_costs else _('no'),
            'n': len(vals_list),
            'tot': total,
        }

        log = _(
            'Proposta budget %(year)s creata.\n'
            'Linee: %(n)s\nTotale: %(tot).2f EUR (%(ke).1f k€)'
        ) % {
            'year': self.target_year,
            'n': len(vals_list),
            'tot': total,
            'ke': total / 1000.0,
        }
        self.write({
            'state': 'done',
            'target_budget_id': target.id,
            'log_text': log,
        })
        return {
            'type': 'ir.actions.act_window',
            'name': target.display_name,
            'res_model': 'maintenance.budget.year',
            'res_id': target.id,
            'view_mode': 'form',
            'target': 'current',
        }
