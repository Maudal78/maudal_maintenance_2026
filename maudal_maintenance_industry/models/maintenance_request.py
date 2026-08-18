# -*- coding: utf-8 -*-
import logging
from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import models, fields, api, _

_logger = logging.getLogger(__name__)


WORK_STATE_SELECTION = [
    ('new', 'Nuova'),
    ('scheduled', 'Programmata'),
    ('done', 'Eseguita'),
    ('closed', 'Chiusa'),
]

WORK_TYPE_SELECTION = [
    ('corrective', 'Correttiva'),
    ('preventive', 'Preventiva'),
    ('improvement', 'Migliorativa'),
    ('new_plant', 'Nuovo Impianto'),
    ('security', 'Sicurezza&Ambiente'),
    ('legal', 'Controllo di Legge'),
]

# colori integer (kanban / fallback)
# rosso=da fare, azzurro=programmata, verde=fatta, grigio=chiusa
WORK_STATE_COLOR = {
    'new': 2,
    'scheduled': 1,
    'done': 10,
    'closed': 8,
}

# hex per calendario Odoo 19 (FullCalendar usa stringhe CSS inline)
WORK_STATE_COLOR_HEX = {
    'new': '#e74c3c',       # rosso — da fare
    'scheduled': '#5dade2', # azzurro — programmata
    'done': '#27ae60',      # verde — fatta
    'closed': '#95a5a6',    # grigio — chiusa
}

WORK_TYPE_COLOR = {
    'corrective': 2,      # rosso
    'preventive': 4,
    'improvement': 6,
    'new_plant': 7,
    'security': 3,        # arancio
    'legal': 5,           # giallo
}

# Colori tipologia (KPI / legenda)
WORK_TYPE_COLOR_HEX = {
    'corrective': '#FF0000',   # rosso vivace — Correttiva
    'preventive': '#27ae60',   # verde — Preventiva
    'improvement': '#9b59b6',  # viola — Migliorativa
    'new_plant': '#1abc9c',    # teal — Nuovo Impianto
    'security': '#E67E22',     # arancio — Sicurezza&Ambiente
    'legal': '#F1C40F',        # giallo — Controllo di Legge
}


class MaintenanceRequest(models.Model):
    _inherit = 'maintenance.request'

    spare_part_ids = fields.One2many(
        'maintenance.spare.part', 'request_id', string='Ricambi Utilizzati', copy=True,
    )
    spare_part_count = fields.Integer(
        string='Numero Ricambi', compute='_compute_spare_part_count', store=True,
    )
    spare_part_cost = fields.Float(
        string='Costo ricambi', compute='_compute_spare_part_cost', store=True, digits=(16, 2),
    )
    picking_ids = fields.Many2many(
        'stock.picking', compute='_compute_picking_ids', string='Prelievi',
    )
    work_state = fields.Selection(
        WORK_STATE_SELECTION, string='Stato lavoro',
        default='new', required=True, tracking=True, index=True,
    )
    work_type = fields.Selection(
        WORK_TYPE_SELECTION, string='Tipo manutenzione',
        default='preventive', required=True, tracking=True, index=True,
    )
    color = fields.Integer(string='Colore calendario', compute='_compute_color', store=True)
    state_color_hex = fields.Char(
        string='Colore stato (hex)',
        compute='_compute_color', store=True,
        help='Usato dal calendario (FullCalendar richiede colore CSS).',
    )
    work_type_color = fields.Integer(
        string='Colore tipologia', compute='_compute_work_type_color', store=True,
    )

    plan_id = fields.Many2one(
        'maintenance.plan', string='Piano manutenzione',
        ondelete='set null', index=True, copy=False,
    )
    is_planned_maintenance = fields.Boolean(
        string='Manutenzione da piano', default=False, index=True, copy=True,
        help='Richiesta generata da un piano programmato (icona chiave/martello).',
    )
    planned_duration_hours = fields.Float(
        string='Durata pianificata (ore)', default=1.0,
        help='Usata per calcolare la fine a calendario (multi-giorno / multi-ora).',
    )
    icon_type = fields.Selection([
        ('none', 'Nessuna'),
        ('plan', 'Piano programmato'),
        ('corrective', 'Correttiva / Guasto'),
    ], string='Icona', compute='_compute_icon_type', store=True)
    icon_html = fields.Html(
        string='Icona', compute='_compute_icon_html', sanitize=False,
    )
    calendar_display = fields.Char(
        string='Titolo calendario', compute='_compute_calendar_display',
    )
    work_note = fields.Text(
        string='Note operative',
        help='Note per assegnazione / stampa lavori (sicurezza, accessi, vincoli).',
    )

    def init(self):
        """Crea la colonna se manca (sync senza -u lascia altrimenti il DB inconsistente)."""
        self.env.cr.execute(
            """
            ALTER TABLE maintenance_request
            ADD COLUMN IF NOT EXISTS work_note text
            """
        )

    def _register_hook(self):
        super()._register_hook()
        # Al riavvio: ripara DB se i file sono stati syncati senza module upgrade
        self.env.cr.execute(
            """
            ALTER TABLE maintenance_request
            ADD COLUMN IF NOT EXISTS work_note text
            """
        )

    @api.depends('spare_part_ids')
    def _compute_spare_part_count(self):
        for request in self:
            request.spare_part_count = len(request.spare_part_ids)

    @api.depends('spare_part_ids.total_cost', 'spare_part_ids.state')
    def _compute_spare_part_cost(self):
        for request in self:
            request.spare_part_cost = sum(
                request.spare_part_ids.filtered(lambda s: s.state == 'done').mapped('total_cost')
            )

    def _compute_picking_ids(self):
        for request in self:
            request.picking_ids = request.spare_part_ids.mapped('picking_id')

    @api.depends('work_state')
    def _compute_color(self):
        for rec in self:
            rec.color = WORK_STATE_COLOR.get(rec.work_state, 0)
            rec.state_color_hex = WORK_STATE_COLOR_HEX.get(rec.work_state, '#5dade2')

    @api.depends('work_type')
    def _compute_work_type_color(self):
        for rec in self:
            rec.work_type_color = WORK_TYPE_COLOR.get(rec.work_type, 0)

    @api.depends('is_planned_maintenance', 'plan_id', 'work_type')
    def _compute_icon_type(self):
        for rec in self:
            if rec.is_planned_maintenance or rec.plan_id:
                rec.icon_type = 'plan'
            elif rec.work_type == 'corrective':
                rec.icon_type = 'corrective'
            else:
                rec.icon_type = 'none'

    @api.depends('icon_type')
    def _compute_icon_html(self):
        for rec in self:
            if rec.icon_type == 'plan':
                rec.icon_html = (
                    '<span class="o_maudal_req_icon o_maudal_icon_plan" title="Piano programmato">'
                    '<i class="fa fa-wrench"></i><i class="fa fa-gavel"></i></span>'
                )
            elif rec.icon_type == 'corrective':
                rec.icon_html = (
                    '<span class="o_maudal_req_icon o_maudal_icon_corrective" title="Correttiva / Guasto">'
                    '<i class="fa fa-exclamation-triangle"></i></span>'
                )
            else:
                rec.icon_html = ''

    @api.depends('name', 'icon_type', 'equipment_id')
    def _compute_calendar_display(self):
        for rec in self:
            prefix = ''
            if rec.icon_type == 'plan':
                prefix = '🔧 '
            elif rec.icon_type == 'corrective':
                prefix = '⚠️ '
            base = rec.name or ''
            if rec.equipment_id:
                base = '%s — %s' % (base, rec.equipment_id.display_name)
            rec.calendar_display = '%s%s' % (prefix, base)

    @api.depends('name', 'icon_type')
    def _compute_display_name(self):
        for rec in self:
            prefix = ''
            if rec.icon_type == 'plan':
                prefix = '🔧 '
            elif rec.icon_type == 'corrective':
                prefix = '⚠️ '
            rec.display_name = '%s%s' % (prefix, rec.name or '')

    @api.depends('schedule_date', 'planned_duration_hours')
    def _compute_schedule_end(self):
        """Override: fine = inizio + durata pianificata (supporto multi-giorno/ore)."""
        for request in self:
            if not request.schedule_date:
                request.schedule_end = False
                continue
            hours = request.planned_duration_hours or 1.0
            request.schedule_end = request.schedule_date + relativedelta(hours=hours)

    @api.onchange('schedule_date', 'schedule_end')
    def _onchange_schedule_range(self):
        if self.schedule_date and self.schedule_end and self.schedule_end > self.schedule_date:
            delta = (self.schedule_end - self.schedule_date).total_seconds() / 3600.0
            if delta > 0:
                self.planned_duration_hours = round(delta, 2)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals.setdefault('work_state', 'new')
            vals.setdefault('work_type', 'preventive')
            if vals.get('plan_id'):
                vals['is_planned_maintenance'] = True
            if vals.get('schedule_date') and vals.get('schedule_end') and not vals.get('planned_duration_hours'):
                start = fields.Datetime.to_datetime(vals['schedule_date'])
                end = fields.Datetime.to_datetime(vals['schedule_end'])
                if end > start:
                    vals['planned_duration_hours'] = round((end - start).total_seconds() / 3600.0, 2)
        records = super().create(vals_list)
        records._sync_stage_from_work_state()
        return records

    def write(self, vals):
        if vals.get('plan_id') and 'is_planned_maintenance' not in vals:
            vals = dict(vals, is_planned_maintenance=True)
        if 'schedule_end' in vals and 'planned_duration_hours' not in vals:
            # aggiorna durata da drag/resize calendario
            for rec in self:
                start = fields.Datetime.to_datetime(vals.get('schedule_date') or rec.schedule_date)
                end = fields.Datetime.to_datetime(vals['schedule_end']) if vals.get('schedule_end') else False
                if start and end and end > start:
                    vals = dict(vals)
                    vals['planned_duration_hours'] = round((end - start).total_seconds() / 3600.0, 2)
                    break
        res = super().write(vals)
        if 'stage_id' in vals and 'work_state' not in vals:
            self._sync_work_state_from_stage()
        if 'work_state' in vals:
            self._sync_stage_from_work_state()
            if vals.get('work_state') == 'closed':
                for rec in self.filtered('plan_id'):
                    rec.plan_id._on_request_closed(rec)
        return res

    def _sync_stage_from_work_state(self):
        Stage = self.env['maintenance.stage'].sudo()
        mapping = {
            'new': 'Nuova',
            'scheduled': 'Programmata',
            'done': 'Eseguita',
            'closed': 'Chiusa',
        }
        for rec in self:
            name = mapping.get(rec.work_state)
            if not name:
                continue
            stage = Stage.search([('name', '=', name)], limit=1)
            if stage and rec.stage_id != stage:
                super(MaintenanceRequest, rec).write({'stage_id': stage.id})

    def _sync_work_state_from_stage(self):
        reverse = {
            'nuova': 'new',
            'programmata': 'scheduled',
            'eseguita': 'done',
            'chiusa': 'closed',
        }
        for rec in self:
            name = (rec.stage_id.name or '').strip().lower()
            ws = reverse.get(name)
            if ws and rec.work_state != ws:
                super(MaintenanceRequest, rec).write({'work_state': ws})

    @api.model
    def _ensure_only_maudal_stages(self):
        """Solo stati Nuova / Programmata / Eseguita / Chiusa; rimuove legacy Odoo."""
        Stage = self.env['maintenance.stage'].sudo()
        Request = self.env['maintenance.request'].sudo()
        wanted = [
            ('Nuova', 1, False, False),
            ('Programmata', 2, False, False),
            ('Eseguita', 3, False, True),
            ('Chiusa', 4, True, True),
        ]
        keep = self.env['maintenance.stage']
        by_ws = {}
        for name, seq, fold, done in wanted:
            stage = Stage.search([('name', '=', name)], limit=1)
            vals = {'name': name, 'sequence': seq, 'fold': fold}
            if 'done' in Stage._fields:
                vals['done'] = done
            if stage:
                stage.write(vals)
            else:
                stage = Stage.create(vals)
            keep |= stage
            key = {
                'Nuova': 'new',
                'Programmata': 'scheduled',
                'Eseguita': 'done',
                'Chiusa': 'closed',
            }[name]
            by_ws[key] = stage

        def _map_old_name(stage_name):
            key = (stage_name or '').strip().lower()
            exact = {
                'nuova richiesta': 'new',
                'new request': 'new',
                'nuova': 'new',
                'in corso': 'scheduled',
                'in progress': 'scheduled',
                'programmata': 'scheduled',
                'riparata': 'done',
                'repaired': 'done',
                'eseguita': 'done',
                'rottamata': 'closed',
                'scrap': 'closed',
                'chiusa': 'closed',
            }
            if key in exact:
                return exact[key]
            if 'nuov' in key:
                return 'new'
            if 'corso' in key or 'progress' in key or 'program' in key:
                return 'scheduled'
            if 'ripar' in key or 'repair' in key or 'eseguit' in key or 'done' in key:
                return 'done'
            if 'rottam' in key or 'scrap' in key or 'chius' in key:
                return 'closed'
            return 'new'

        obsolete = Stage.search([('id', 'not in', keep.ids)])
        for stage in obsolete:
            ws = _map_old_name(stage.name)
            target = by_ws[ws]
            reqs = Request.search([('stage_id', '=', stage.id)])
            if reqs:
                reqs.write({'work_state': ws})
            try:
                stage.unlink()
            except Exception:  # noqa: BLE001
                _logger.warning('Cannot unlink stage %s, renaming', stage.name)
                stage.write({
                    'name': '[OBSOLETO] %s' % stage.name,
                    'fold': True,
                    'sequence': 900,
                })
        # Allinea stage_id a work_state per tutte le richieste
        Request.search([])._sync_stage_from_work_state()
        return True

    def action_view_spare_parts(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Ricambi Utilizzati'),
            'res_model': 'maintenance.spare.part',
            'view_mode': 'list,form',
            'views': [(False, 'list'), (False, 'form')],
            'domain': [('request_id', '=', self.id)],
            'context': {
                'default_request_id': self.id,
                'default_equipment_id': self.equipment_id.id if self.equipment_id else False,
            },
        }

    def action_view_pickings(self):
        self.ensure_one()
        pickings = self.spare_part_ids.mapped('picking_id')
        return {
            'type': 'ir.actions.act_window',
            'name': _('Prelievi'),
            'res_model': 'stock.picking',
            'view_mode': 'list,form',
            'views': [(False, 'list'), (False, 'form')],
            'domain': [('id', 'in', pickings.ids)],
        }

    @api.model
    def action_send_weekly_report(self):
        """Cron: invia report settimanale richieste ad admin + utenti selezionati."""
        ICP = self.env['ir.config_parameter'].sudo()
        user_ids = self.env['maintenance.spare.part']._parse_user_ids(
            ICP.get_param('maudal_maintenance_industry.weekly_report_user_ids', '')
        )
        users = self.env['res.users'].browse(user_ids).exists()
        admin = self.env.ref('base.user_admin', raise_if_not_found=False)
        if admin:
            users |= admin
        if not users:
            return True
        today = fields.Date.context_today(self)
        week_ago = today - timedelta(days=7)
        requests = self.search([
            ('request_date', '>=', week_ago),
            ('request_date', '<=', today),
        ])
        template = self.env.ref(
            'maudal_maintenance_industry.mail_template_weekly_requests',
            raise_if_not_found=False,
        )
        body_lines = [
            '<p>Report richieste lavoro settimana %s → %s</p><ul>' % (week_ago, today)
        ]
        for req in requests:
            body_lines.append(
                '<li><b>%s</b> — %s — %s — %s — %s</li>' % (
                    req.name,
                    dict(WORK_STATE_SELECTION).get(req.work_state, ''),
                    dict(WORK_TYPE_SELECTION).get(req.work_type, ''),
                    req.equipment_id.display_name or '-',
                    req.request_date or '',
                )
            )
        body_lines.append('</ul><p>Totale: %s</p>' % len(requests))
        body = ''.join(body_lines)
        Mail = self.env['mail.mail'].sudo()
        for user in users:
            if not user.partner_id.email and not user.email:
                continue
            Mail.create({
                'subject': _('Report settimanale richieste manutenzione'),
                'body_html': body,
                'email_to': user.email or user.partner_id.email,
                'auto_delete': True,
            }).send()
        if template and requests:
            pass
        return True
