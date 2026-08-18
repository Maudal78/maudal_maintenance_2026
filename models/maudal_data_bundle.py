# -*- coding: utf-8 -*-
"""Export / import bundle of Maudal Suite business data (WBS, OD, budget, settings)."""
from __future__ import annotations

import base64
import io
import json
import logging
import zipfile
from datetime import date, datetime
from pathlib import Path

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.modules.module import get_module_path

_logger = logging.getLogger(__name__)

BUNDLE_VERSION = 1
BUNDLED_RELATIVE = Path('data') / 'full_snapshot' / 'maudal_full_data.zip'
ICP_PREFIX = 'maudal_maintenance_industry.'


def _json_default(obj):
    if isinstance(obj, datetime):
        return fields.Datetime.to_string(obj)
    if isinstance(obj, date):
        return fields.Date.to_string(obj)
    if isinstance(obj, bytes):
        return base64.b64encode(obj).decode('ascii')
    raise TypeError(type(obj))


def import_bundled_snapshot_if_needed(env, force=False):
    """Called from post_init_hook: import shipped ZIP when WBS is nearly empty."""
    return env['maudal.data.bundle.wizard'].sudo().import_bundled_if_needed(force=force)


class MaudalDataBundleWizard(models.TransientModel):
    _name = 'maudal.data.bundle.wizard'
    _description = 'Importa / Esporta dati Suite Maudal'

    @api.model
    def import_bundled_if_needed(self, force=False):
        Equipment = self.env['maintenance.equipment'].sudo()
        count = Equipment.search_count([])
        if not force and count >= 50:
            _logger.info('Skip bundled snapshot import: already %s equipment', count)
            return False
        path = self._bundled_path_static()
        if not path:
            _logger.warning('Bundled snapshot missing')
            return False
        wizard = self.create({
            'mode': 'import_bundled',
            'update_existing': True,
        })
        try:
            wizard._action_import()
            _logger.info('Bundled Maudal snapshot imported.\n%s', wizard.result_log)
            return True
        except Exception:  # noqa: BLE001
            _logger.exception('Bundled snapshot import failed')
            return False

    @api.model
    def _bundled_path_static(self):
        root = get_module_path('maudal_maintenance_industry')
        if not root:
            return None
        path = Path(root) / BUNDLED_RELATIVE
        return path if path.is_file() else None

    state = fields.Selection(
        [('choose', 'Scelta'), ('done', 'Completato')],
        default='choose',
    )
    mode = fields.Selection(
        [
            ('export', 'Esporta ZIP (snapshot attuale)'),
            ('import_upload', 'Importa da ZIP caricato'),
            ('import_bundled', 'Importa snapshot incluso nel modulo'),
        ],
        string='Operazione',
        required=True,
        default='import_bundled',
    )
    import_file = fields.Binary(string='File ZIP')
    import_filename = fields.Char()
    update_existing = fields.Boolean(
        string='Aggiorna record già presenti (match per chiave)',
        default=True,
        help='Se deselezionato, salta i record già esistenti.',
    )
    include_settings = fields.Boolean(string='Impostazioni Maudal (ICP)', default=True)
    include_categories = fields.Boolean(string='Categorie attrezzature', default=True)
    include_equipment = fields.Boolean(string='Gerarchia WBS / asset', default=True)
    include_requests = fields.Boolean(string='Richieste di manutenzione (OD)', default=True)
    include_plans = fields.Boolean(string='Piani di manutenzione', default=True)
    include_budget = fields.Boolean(string='Budget annuale e linee', default=True)
    include_spares = fields.Boolean(string='Ricambi utilizzati (righe OD)', default=True)

    result_log = fields.Text(string='Esito', readonly=True)
    export_file = fields.Binary(readonly=True)
    export_filename = fields.Char(readonly=True)

    # ------------------------------------------------------------------ helpers
    def _bundled_path(self):
        root = get_module_path('maudal_maintenance_industry')
        if not root:
            return None
        path = Path(root) / BUNDLED_RELATIVE
        return path if path.is_file() else None

    def _read_zip_bytes(self):
        self.ensure_one()
        if self.mode == 'import_upload':
            if not self.import_file:
                raise UserError(_('Caricare un file ZIP da importare.'))
            return base64.b64decode(self.import_file)
        if self.mode == 'import_bundled':
            path = self._bundled_path()
            if not path:
                raise UserError(_(
                    'Snapshot non trovato nel modulo '
                    '(data/full_snapshot/maudal_full_data.zip). '
                    'Eseguire prima un export e salvare il ZIP nel modulo, '
                    'oppure caricare un ZIP.'
                ))
            return path.read_bytes()
        raise UserError(_('Modalità non valida per la lettura ZIP.'))

    def _load_payload(self, zip_bytes):
        data = {}
        with zipfile.ZipFile(io.BytesIO(zip_bytes), 'r') as zf:
            names = set(zf.namelist())
            required = {'manifest.json'}
            missing = required - names
            if missing:
                raise UserError(_('ZIP incompleto: manca %s') % ', '.join(sorted(missing)))
            for name in names:
                if not name.endswith('.json'):
                    continue
                key = name.rsplit('/', 1)[-1].replace('.json', '')
                data[key] = json.loads(zf.read(name).decode('utf-8'))
        return data

    def _user_by_login(self, login):
        if not login:
            return self.env['res.users']
        return self.env['res.users'].sudo().search([('login', '=', login)], limit=1)

    def _team_by_name(self, name):
        if not name:
            return self.env['maintenance.team']
        return self.env['maintenance.team'].sudo().search([('name', '=', name)], limit=1)

    def _equipment_by_code(self, unique_code=None, hierarchy_code=None):
        Equipment = self.env['maintenance.equipment'].sudo()
        if unique_code:
            rec = Equipment.search([('unique_code', '=', unique_code)], limit=1)
            if rec:
                return rec
        if hierarchy_code:
            return Equipment.search([('hierarchy_code', '=', hierarchy_code)], limit=1)
        return Equipment

    def _category_by_key(self, name, level=False):
        Category = self.env['maintenance.equipment.category'].sudo()
        domain = [('name', '=', name)]
        if level:
            domain.append(('hierarchy_level', '=', level))
        return Category.search(domain, limit=1)

    # ------------------------------------------------------------------ export
    def action_run(self):
        self.ensure_one()
        if self.mode == 'export':
            return self._action_export()
        return self._action_import()

    def _action_export(self):
        payload = self._build_export_payload()
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
            for key, value in payload.items():
                zf.writestr(
                    f'{key}.json',
                    json.dumps(value, ensure_ascii=False, indent=2, default=_json_default),
                )
        raw = buf.getvalue()
        filename = 'maudal_full_data_%s.zip' % fields.Date.today().strftime('%Y%m%d')
        self.write({
            'state': 'done',
            'export_file': base64.b64encode(raw),
            'export_filename': filename,
            'result_log': _(
                'Export completato.\n'
                'Categorie: %(cat)s\nAsset: %(eq)s\nOD: %(req)s\n'
                'Piani: %(pl)s\nBudget anni: %(by)s\nLinee budget: %(bl)s\n'
                'Ricambi: %(sp)s\nICP: %(icp)s\n'
                'Dimensione ZIP: %(sz)s KB'
            ) % {
                'cat': len(payload.get('categories') or []),
                'eq': len(payload.get('equipment') or []),
                'req': len(payload.get('requests') or []),
                'pl': len(payload.get('plans') or []),
                'by': len(payload.get('budget_years') or []),
                'bl': len(payload.get('budget_lines') or []),
                'sp': len(payload.get('spare_parts') or []),
                'icp': len(payload.get('settings') or {}),
                'sz': round(len(raw) / 1024, 1),
            },
        })
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def _build_export_payload(self):
        env = self.env
        ICP = env['ir.config_parameter'].sudo()
        settings = {}
        if self.include_settings:
            for rec in ICP.search([('key', 'like', ICP_PREFIX + '%')]):
                settings[rec.key] = rec.value

        categories = []
        if self.include_categories:
            for cat in env['maintenance.equipment.category'].sudo().search([]):
                categories.append({
                    'name': cat.name,
                    'hierarchy_level': cat.hierarchy_level or False,
                    'note': cat.note or False,
                    'wbs_icon_name': cat.wbs_icon_name or False,
                    'wbs_card_color': cat.wbs_card_color or False,
                    'wbs_card_palette': cat.wbs_card_palette or False,
                    'color': cat.color,
                })

        equipment = []
        if self.include_equipment:
            eqs = env['maintenance.equipment'].sudo().search([])
            # parents first
            eqs = eqs.sorted(key=lambda e: (
                int(e.hierarchy_level or '0') if (e.hierarchy_level or '0').isdigit() else 99,
                e.parent_path or '',
                e.id,
            ))
            for eq in eqs:
                equipment.append({
                    'name': eq.name,
                    'unique_code': eq.unique_code or False,
                    'hierarchy_code': eq.hierarchy_code or False,
                    'progressive_code': eq.progressive_code or False,
                    'hierarchy_level': eq.hierarchy_level or False,
                    'parent_unique_code': eq.parent_id.unique_code if eq.parent_id else False,
                    'parent_hierarchy_code': eq.parent_id.hierarchy_code if eq.parent_id else False,
                    'category_name': eq.category_id.name if eq.category_id else False,
                    'category_level': eq.category_id.hierarchy_level if eq.category_id else False,
                    'note': eq.note or False,
                    'partner_ref': eq.partner_ref or False,
                    'active': eq.active,
                    'wbs_icon_name': eq.wbs_icon_name or False,
                    'hierarchy_card_color': eq.hierarchy_card_color or False,
                    'product_default_code': eq.product_default_code or False,
                    'technician_login': eq.technician_user_id.login if eq.technician_user_id else False,
                    'owner_login': eq.owner_user_id.login if eq.owner_user_id else False,
                    'team_name': eq.maintenance_team_id.name if eq.maintenance_team_id else False,
                })

        requests = []
        if self.include_requests:
            for req in env['maintenance.request'].sudo().search([]):
                requests.append({
                    'ext_id': req.id,  # only for bundle-internal links
                    'name': req.name,
                    'description': req.description or False,
                    'work_note': req.work_note or False,
                    'work_state': req.work_state or False,
                    'work_type': req.work_type or False,
                    'maintenance_type': req.maintenance_type or False,
                    'priority': req.priority or False,
                    'request_date': req.request_date or False,
                    'schedule_date': req.schedule_date or False,
                    'schedule_end': req.schedule_end or False,
                    'close_date': req.close_date or False,
                    'duration': req.duration,
                    'planned_duration_hours': req.planned_duration_hours,
                    'equipment_unique_code': req.equipment_id.unique_code if req.equipment_id else False,
                    'equipment_hierarchy_code': req.equipment_id.hierarchy_code if req.equipment_id else False,
                    'user_login': req.user_id.login if req.user_id else False,
                    'owner_login': req.owner_user_id.login if req.owner_user_id else False,
                    'team_name': req.maintenance_team_id.name if req.maintenance_team_id else False,
                    'is_planned_maintenance': req.is_planned_maintenance,
                    'budget_estimate_amount': req.budget_estimate_amount,
                    'budget_carry_amount': req.budget_carry_amount,
                    'amount_planned': req.amount_planned,
                    'amount_actual': req.amount_actual,
                    'ai_suggestion_html': req.ai_suggestion_html or False,
                    'ai_suggestion_status': req.ai_suggestion_status or False,
                    'ai_suggestion_log': req.ai_suggestion_log or False,
                    'ai_suggestion_date': req.ai_suggestion_date or False,
                    'ai_suggestion_auto': req.ai_suggestion_auto,
                })

        plans = []
        if self.include_plans:
            for plan in env['maintenance.plan'].sudo().search([]):
                plans.append({
                    'name': plan.name,
                    'active': plan.active,
                    'equipment_unique_code': plan.equipment_id.unique_code if plan.equipment_id else False,
                    'equipment_hierarchy_code': plan.equipment_id.hierarchy_code if plan.equipment_id else False,
                    'work_type': plan.work_type or False,
                    'description': plan.description or False,
                    'user_login': plan.user_id.login if plan.user_id else False,
                    'team_name': plan.maintenance_team_id.name if plan.maintenance_team_id else False,
                    'interval_number': plan.interval_number,
                    'interval_unit': plan.interval_unit,
                    'duration_hours': plan.duration_hours,
                    'generation_mode': plan.generation_mode,
                    'date_start': plan.date_start or False,
                    'date_limit': plan.date_limit or False,
                    'next_schedule_date': plan.next_schedule_date or False,
                    'state': plan.state or False,
                })

        budget_years = []
        budget_lines = []
        if self.include_budget:
            for year in env['maintenance.budget.year'].sudo().search([]):
                budget_years.append({
                    'year': year.year,
                    'state': year.state,
                    'amount_planned_total': year.amount_planned_total,
                    'note': year.note or False,
                    'include_work_corrective': year.include_work_corrective,
                    'include_work_preventive': year.include_work_preventive,
                    'include_work_improvement': year.include_work_improvement,
                    'include_work_new_plant': year.include_work_new_plant,
                    'include_work_security': year.include_work_security,
                    'include_work_legal': year.include_work_legal,
                    'include_work_empty': year.include_work_empty,
                })
            for line in env['maintenance.budget.line'].sudo().search([]):
                budget_lines.append({
                    'year': line.budget_year_id.year if line.budget_year_id else line.year,
                    'name': line.name,
                    'cdc_code': line.cdc_code or False,
                    'wbs_code': line.wbs_code or False,
                    'wbs_path': line.wbs_path or False,
                    'hierarchy_level': line.hierarchy_level or False,
                    'work_type': line.work_type or False,
                    'amount_planned': line.amount_planned,
                    'amount_actual': line.amount_actual,
                    'amount_ke': line.amount_ke,
                    'state': line.state or False,
                    'planned_date': line.planned_date or False,
                    'description': line.description or False,
                    'equipment_unique_code': line.equipment_id.unique_code if line.equipment_id else False,
                    'equipment_hierarchy_code': line.equipment_id.hierarchy_code if line.equipment_id else False,
                    'team_name': line.maintenance_team_id.name if line.maintenance_team_id else False,
                })

        spare_parts = []
        if self.include_spares and 'maintenance.spare.part' in env:
            Spare = env['maintenance.spare.part'].sudo()
            for sp in Spare.search([]):
                spare_parts.append({
                    'request_name': sp.request_id.name if sp.request_id else False,
                    'request_ext_id': sp.request_id.id if sp.request_id else False,
                    'equipment_unique_code': sp.equipment_id.unique_code if getattr(sp, 'equipment_id', False) and sp.equipment_id else False,
                    'product_code': sp.product_id.default_code if sp.product_id else False,
                    'product_name': sp.product_id.display_name if sp.product_id else False,
                    'product_qty': sp.quantity if 'quantity' in Spare._fields else 0,
                    'state': sp.state if 'state' in Spare._fields else False,
                })

        return {
            'manifest': {
                'bundle_version': BUNDLE_VERSION,
                'module_version': env['ir.module.module'].sudo().search(
                    [('name', '=', 'maudal_maintenance_industry')], limit=1
                ).latest_version or '',
                'exported_at': fields.Datetime.now(),
                'company': env.company.name,
                'counts': {
                    'categories': len(categories),
                    'equipment': len(equipment),
                    'requests': len(requests),
                    'plans': len(plans),
                    'budget_years': len(budget_years),
                    'budget_lines': len(budget_lines),
                    'spare_parts': len(spare_parts),
                    'settings': len(settings),
                },
            },
            'settings': settings,
            'categories': categories,
            'equipment': equipment,
            'requests': requests,
            'plans': plans,
            'budget_years': budget_years,
            'budget_lines': budget_lines,
            'spare_parts': spare_parts,
        }

    # ------------------------------------------------------------------ import
    def _action_import(self):
        zip_bytes = self._read_zip_bytes()
        payload = self._load_payload(zip_bytes)
        log = []
        stats = self.env['maudal.data.bundle.wizard']._import_payload(
            self.env, payload,
            update_existing=self.update_existing,
            include_settings=self.include_settings,
            include_categories=self.include_categories,
            include_equipment=self.include_equipment,
            include_requests=self.include_requests,
            include_plans=self.include_plans,
            include_budget=self.include_budget,
            include_spares=self.include_spares,
            log=log,
        )
        self.write({
            'state': 'done',
            'result_log': '\n'.join(log) + '\n\n' + json.dumps(stats, indent=2, ensure_ascii=False),
        })
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }

    @api.model
    def _import_payload(
        self, env, payload, update_existing=True,
        include_settings=True, include_categories=True, include_equipment=True,
        include_requests=True, include_plans=True, include_budget=True,
        include_spares=True, log=None,
    ):
        log = log if log is not None else []
        stats = {
            'settings': 0, 'categories_c': 0, 'categories_u': 0,
            'equipment_c': 0, 'equipment_u': 0, 'equipment_skip': 0,
            'requests_c': 0, 'requests_u': 0, 'requests_skip': 0,
            'plans_c': 0, 'plans_u': 0,
            'budget_years_c': 0, 'budget_years_u': 0,
            'budget_lines_c': 0, 'budget_lines_u': 0,
            'spare_parts_c': 0, 'errors': 0,
        }
        wizard = env['maudal.data.bundle.wizard']

        if include_settings:
            ICP = env['ir.config_parameter'].sudo()
            for key, value in (payload.get('settings') or {}).items():
                if not str(key).startswith(ICP_PREFIX):
                    continue
                ICP.set_param(key, value)
                stats['settings'] += 1
            log.append(_('Impostazioni ICP: %s chiavi') % stats['settings'])

        Category = env['maintenance.equipment.category'].sudo()
        Equipment = env['maintenance.equipment'].sudo()
        cat_map = {}
        if include_categories:
            for row in payload.get('categories') or []:
                name = row.get('name')
                if not name:
                    continue
                level = row.get('hierarchy_level') or False
                rec = Category.search(
                    [('name', '=', name)] + ([('hierarchy_level', '=', level)] if level else []),
                    limit=1,
                )
                vals = {
                    'name': name,
                    'hierarchy_level': level,
                    'note': row.get('note') or False,
                    'wbs_icon_name': row.get('wbs_icon_name') or False,
                    'wbs_card_color': row.get('wbs_card_color') or False,
                    'wbs_card_palette': row.get('wbs_card_palette') or False,
                    'color': row.get('color') or 0,
                }
                vals = {k: v for k, v in vals.items() if k in Category._fields}
                if rec:
                    if update_existing:
                        rec.write(vals)
                        stats['categories_u'] += 1
                else:
                    rec = Category.create(vals)
                    stats['categories_c'] += 1
                cat_map[(name, level)] = rec
            log.append(_('Categorie: create %(c)s, aggiornate %(u)s') % {
                'c': stats['categories_c'], 'u': stats['categories_u'],
            })

        eq_by_unique = {}
        eq_by_hier = {}
        if include_equipment:
            for row in payload.get('equipment') or []:
                try:
                    unique = row.get('unique_code') or False
                    hier = row.get('hierarchy_code') or False
                    rec = Equipment
                    if unique:
                        rec = Equipment.search([('unique_code', '=', unique)], limit=1)
                    if not rec and hier:
                        rec = Equipment.search([('hierarchy_code', '=', hier)], limit=1)

                    parent = Equipment
                    pu = row.get('parent_unique_code')
                    ph = row.get('parent_hierarchy_code')
                    if pu and pu in eq_by_unique:
                        parent = eq_by_unique[pu]
                    elif ph and ph in eq_by_hier:
                        parent = eq_by_hier[ph]
                    elif pu:
                        parent = Equipment.search([('unique_code', '=', pu)], limit=1)
                    elif ph:
                        parent = Equipment.search([('hierarchy_code', '=', ph)], limit=1)

                    cat = env['maintenance.equipment.category']
                    cname = row.get('category_name')
                    clevel = row.get('category_level') or False
                    if cname:
                        cat = cat_map.get((cname, clevel)) or Category.search(
                            [('name', '=', cname)] + ([('hierarchy_level', '=', clevel)] if clevel else []),
                            limit=1,
                        )

                    vals = {
                        'name': row.get('name') or _('Asset'),
                        'unique_code': unique or False,
                        'hierarchy_code': hier or False,
                        'progressive_code': row.get('progressive_code') or False,
                        'hierarchy_level': row.get('hierarchy_level') or False,
                        'parent_id': parent.id if parent else False,
                        'category_id': cat.id if cat else False,
                        'note': row.get('note') or False,
                        'partner_ref': row.get('partner_ref') or False,
                        'active': row.get('active', True),
                        'wbs_icon_name': row.get('wbs_icon_name') or False,
                        'hierarchy_card_color': row.get('hierarchy_card_color') or False,
                        'product_default_code': row.get('product_default_code') or False,
                    }
                    tech = env['res.users'].sudo().search([('login', '=', row.get('technician_login'))], limit=1) if row.get('technician_login') else False
                    owner = env['res.users'].sudo().search([('login', '=', row.get('owner_login'))], limit=1) if row.get('owner_login') else False
                    team = env['maintenance.team'].sudo().search([('name', '=', row.get('team_name'))], limit=1) if row.get('team_name') else False
                    if tech:
                        vals['technician_user_id'] = tech.id
                    if owner:
                        vals['owner_user_id'] = owner.id
                    if team:
                        vals['maintenance_team_id'] = team.id
                    vals = {k: v for k, v in vals.items() if k in Equipment._fields}

                    if rec:
                        if update_existing:
                            rec.write(vals)
                            stats['equipment_u'] += 1
                        else:
                            stats['equipment_skip'] += 1
                    else:
                        rec = Equipment.create(vals)
                        stats['equipment_c'] += 1
                    if unique:
                        eq_by_unique[unique] = rec
                    if hier:
                        eq_by_hier[hier] = rec
                except Exception:  # noqa: BLE001
                    stats['errors'] += 1
                    _logger.exception('Equipment import failed: %s', row.get('name'))
            log.append(_('Asset: create %(c)s, aggiornate %(u)s, saltate %(s)s') % {
                'c': stats['equipment_c'], 'u': stats['equipment_u'], 's': stats['equipment_skip'],
            })

        req_by_ext = {}
        if include_requests:
            Request = env['maintenance.request'].sudo()
            for row in payload.get('requests') or []:
                try:
                    eq = False
                    if row.get('equipment_unique_code'):
                        eq = eq_by_unique.get(row['equipment_unique_code']) or Equipment.search(
                            [('unique_code', '=', row['equipment_unique_code'])], limit=1,
                        )
                    if not eq and row.get('equipment_hierarchy_code'):
                        eq = eq_by_hier.get(row['equipment_hierarchy_code']) or Equipment.search(
                            [('hierarchy_code', '=', row['equipment_hierarchy_code'])], limit=1,
                        )
                    domain = [('name', '=', row.get('name'))]
                    if eq:
                        domain.append(('equipment_id', '=', eq.id))
                    rec = Request.search(domain, limit=1)
                    vals = {
                        'name': row.get('name') or _('Richiesta'),
                        'description': row.get('description') or False,
                        'work_note': row.get('work_note') or False,
                        'work_state': row.get('work_state') or 'new',
                        'work_type': row.get('work_type') or False,
                        'maintenance_type': row.get('maintenance_type') or False,
                        'priority': row.get('priority') or '0',
                        'request_date': row.get('request_date') or False,
                        'schedule_date': row.get('schedule_date') or False,
                        'schedule_end': row.get('schedule_end') or False,
                        'close_date': row.get('close_date') or False,
                        'duration': row.get('duration') or 0,
                        'planned_duration_hours': row.get('planned_duration_hours') or 0,
                        'equipment_id': eq.id if eq else False,
                        'is_planned_maintenance': row.get('is_planned_maintenance') or False,
                        'budget_estimate_amount': row.get('budget_estimate_amount') or 0,
                        'budget_carry_amount': row.get('budget_carry_amount') or 0,
                        'amount_planned': row.get('amount_planned') or 0,
                        'amount_actual': row.get('amount_actual') or 0,
                        'ai_suggestion_html': row.get('ai_suggestion_html') or False,
                        'ai_suggestion_status': row.get('ai_suggestion_status') or False,
                        'ai_suggestion_log': row.get('ai_suggestion_log') or False,
                        'ai_suggestion_date': row.get('ai_suggestion_date') or False,
                        'ai_suggestion_auto': row.get('ai_suggestion_auto') or False,
                    }
                    user = env['res.users'].sudo().search([('login', '=', row.get('user_login'))], limit=1) if row.get('user_login') else False
                    owner = env['res.users'].sudo().search([('login', '=', row.get('owner_login'))], limit=1) if row.get('owner_login') else False
                    team = env['maintenance.team'].sudo().search([('name', '=', row.get('team_name'))], limit=1) if row.get('team_name') else False
                    if user:
                        vals['user_id'] = user.id
                    if owner:
                        vals['owner_user_id'] = owner.id
                    if team:
                        vals['maintenance_team_id'] = team.id
                    vals = {k: v for k, v in vals.items() if k in Request._fields}
                    if rec:
                        if update_existing:
                            rec.write(vals)
                            stats['requests_u'] += 1
                        else:
                            stats['requests_skip'] += 1
                    else:
                        rec = Request.create(vals)
                        stats['requests_c'] += 1
                    if row.get('ext_id'):
                        req_by_ext[row['ext_id']] = rec
                except Exception:  # noqa: BLE001
                    stats['errors'] += 1
                    _logger.exception('Request import failed: %s', row.get('name'))
            log.append(_('OD: create %(c)s, aggiornate %(u)s, saltate %(s)s') % {
                'c': stats['requests_c'], 'u': stats['requests_u'], 's': stats['requests_skip'],
            })

        if include_plans:
            Plan = env['maintenance.plan'].sudo()
            for row in payload.get('plans') or []:
                try:
                    eq = False
                    if row.get('equipment_unique_code'):
                        eq = eq_by_unique.get(row['equipment_unique_code']) or Equipment.search(
                            [('unique_code', '=', row['equipment_unique_code'])], limit=1,
                        )
                    if not eq and row.get('equipment_hierarchy_code'):
                        eq = eq_by_hier.get(row['equipment_hierarchy_code']) or Equipment.search(
                            [('hierarchy_code', '=', row['equipment_hierarchy_code'])], limit=1,
                        )
                    if not eq:
                        stats['errors'] += 1
                        continue
                    rec = Plan.search([('name', '=', row.get('name')), ('equipment_id', '=', eq.id)], limit=1)
                    vals = {
                        'name': row.get('name'),
                        'active': row.get('active', True),
                        'equipment_id': eq.id,
                        'work_type': row.get('work_type') or 'preventive',
                        'description': row.get('description') or False,
                        'interval_number': row.get('interval_number') or 1,
                        'interval_unit': row.get('interval_unit') or 'month',
                        'duration_hours': row.get('duration_hours') or 2,
                        'generation_mode': row.get('generation_mode') or 'on_close',
                        'date_start': row.get('date_start') or False,
                        'date_limit': row.get('date_limit') or False,
                        'next_schedule_date': row.get('next_schedule_date') or False,
                        'state': row.get('state') or False,
                    }
                    user = env['res.users'].sudo().search([('login', '=', row.get('user_login'))], limit=1) if row.get('user_login') else False
                    team = env['maintenance.team'].sudo().search([('name', '=', row.get('team_name'))], limit=1) if row.get('team_name') else False
                    if user:
                        vals['user_id'] = user.id
                    if team:
                        vals['maintenance_team_id'] = team.id
                    vals = {k: v for k, v in vals.items() if k in Plan._fields}
                    if rec:
                        if update_existing:
                            rec.write(vals)
                            stats['plans_u'] += 1
                    else:
                        Plan.create(vals)
                        stats['plans_c'] += 1
                except Exception:  # noqa: BLE001
                    stats['errors'] += 1
                    _logger.exception('Plan import failed: %s', row.get('name'))
            log.append(_('Piani: create %(c)s, aggiornate %(u)s') % {
                'c': stats['plans_c'], 'u': stats['plans_u'],
            })

        year_by = {}
        if include_budget:
            Year = env['maintenance.budget.year'].sudo()
            Line = env['maintenance.budget.line'].sudo()
            for row in payload.get('budget_years') or []:
                year = row.get('year')
                if not year:
                    continue
                rec = Year.search([('year', '=', year), ('company_id', '=', env.company.id)], limit=1)
                vals = {k: row.get(k) for k in (
                    'year', 'state', 'amount_planned_total', 'note',
                    'include_work_corrective', 'include_work_preventive',
                    'include_work_improvement', 'include_work_new_plant',
                    'include_work_security', 'include_work_legal', 'include_work_empty',
                ) if k in Year._fields}
                vals['company_id'] = env.company.id
                if rec:
                    if update_existing:
                        rec.write(vals)
                        stats['budget_years_u'] += 1
                else:
                    rec = Year.create(vals)
                    stats['budget_years_c'] += 1
                year_by[year] = rec

            for row in payload.get('budget_lines') or []:
                try:
                    year = row.get('year')
                    by = year_by.get(year) or Year.search(
                        [('year', '=', year), ('company_id', '=', env.company.id)], limit=1,
                    )
                    if not by:
                        continue
                    eq = False
                    if row.get('equipment_unique_code'):
                        eq = eq_by_unique.get(row['equipment_unique_code']) or Equipment.search(
                            [('unique_code', '=', row['equipment_unique_code'])], limit=1,
                        )
                    if not eq and row.get('equipment_hierarchy_code'):
                        eq = eq_by_hier.get(row['equipment_hierarchy_code']) or Equipment.search(
                            [('hierarchy_code', '=', row['equipment_hierarchy_code'])], limit=1,
                        )
                    domain = [('budget_year_id', '=', by.id), ('name', '=', row.get('name') or '')]
                    if row.get('cdc_code'):
                        domain.append(('cdc_code', '=', row['cdc_code']))
                    elif row.get('wbs_code'):
                        domain.append(('wbs_code', '=', row['wbs_code']))
                    rec = Line.search(domain, limit=1)
                    vals = {
                        'budget_year_id': by.id,
                        'name': row.get('name') or '/',
                        'cdc_code': row.get('cdc_code') or False,
                        'wbs_code': row.get('wbs_code') or False,
                        'wbs_path': row.get('wbs_path') or False,
                        'hierarchy_level': row.get('hierarchy_level') or False,
                        'work_type': row.get('work_type') or False,
                        'amount_planned': row.get('amount_planned') or 0,
                        'amount_actual': row.get('amount_actual') or 0,
                        'amount_ke': row.get('amount_ke') or 0,
                        'state': row.get('state') or False,
                        'planned_date': row.get('planned_date') or False,
                        'description': row.get('description') or False,
                        'equipment_id': eq.id if eq else False,
                    }
                    team = env['maintenance.team'].sudo().search([('name', '=', row.get('team_name'))], limit=1) if row.get('team_name') else False
                    if team:
                        vals['maintenance_team_id'] = team.id
                    vals = {k: v for k, v in vals.items() if k in Line._fields}
                    if rec:
                        if update_existing:
                            rec.write(vals)
                            stats['budget_lines_u'] += 1
                    else:
                        Line.create(vals)
                        stats['budget_lines_c'] += 1
                except Exception:  # noqa: BLE001
                    stats['errors'] += 1
                    _logger.exception('Budget line import failed')
            log.append(_('Budget anni: create %(c)s, aggiornate %(u)s') % {
                'c': stats['budget_years_c'], 'u': stats['budget_years_u'],
            })
            log.append(_('Linee budget: create %(c)s, aggiornate %(u)s') % {
                'c': stats['budget_lines_c'], 'u': stats['budget_lines_u'],
            })

        if include_spares and 'maintenance.spare.part' in env and payload.get('spare_parts'):
            Spare = env['maintenance.spare.part'].sudo()
            Product = env['product.product'].sudo()
            for row in payload.get('spare_parts') or []:
                try:
                    req = False
                    if row.get('request_ext_id') and row['request_ext_id'] in req_by_ext:
                        req = req_by_ext[row['request_ext_id']]
                    elif row.get('request_name'):
                        req = env['maintenance.request'].sudo().search(
                            [('name', '=', row['request_name'])], limit=1,
                        )
                    if not req:
                        continue
                    product = False
                    if row.get('product_code'):
                        product = Product.search([('default_code', '=', row['product_code'])], limit=1)
                    if not product and row.get('product_name'):
                        product = Product.search([('name', 'ilike', row['product_name'])], limit=1)
                    if not product:
                        continue
                    vals = {
                        'request_id': req.id,
                        'product_id': product.id,
                        'quantity': row.get('product_qty') or 1,
                    }
                    if 'equipment_id' in Spare._fields and req.equipment_id:
                        vals['equipment_id'] = req.equipment_id.id
                    if 'state' in Spare._fields and row.get('state'):
                        vals['state'] = row['state']
                    vals = {k: v for k, v in vals.items() if k in Spare._fields}
                    exists = Spare.search([
                        ('request_id', '=', req.id),
                        ('product_id', '=', product.id),
                    ], limit=1)
                    if not exists:
                        Spare.create(vals)
                        stats['spare_parts_c'] += 1
                except Exception:  # noqa: BLE001
                    stats['errors'] += 1
                    _logger.exception('Spare import failed')
            log.append(_('Ricambi: create %s') % stats['spare_parts_c'])

        if stats['errors']:
            log.append(_('Errori (vedi log server): %s') % stats['errors'])

        # Dopo OD: ricostruisci KPI di TUTTE le settimane (non solo quella corrente)
        if include_requests and (stats.get('requests_c') or stats.get('requests_u') or payload.get('requests')):
            try:
                env['maintenance.kpi.week'].sudo().action_rebuild_history()
                kpi_n = env['maintenance.kpi.week'].sudo().search_count([])
                log.append(_('KPI settimane ricostruite: %s') % kpi_n)
                stats['kpi_weeks'] = kpi_n
            except Exception:  # noqa: BLE001
                stats['errors'] += 1
                _logger.exception('KPI history rebuild after import failed')
                log.append(_('Errore ricostruzione KPI (vedi log server)'))

        return stats
