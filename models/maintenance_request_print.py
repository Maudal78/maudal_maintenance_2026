# -*- coding: utf-8 -*-
import re
from datetime import timedelta

from odoo import api, fields, models, _
from odoo.exceptions import UserError
from odoo.tools.misc import format_date, format_datetime

from .maintenance_request import WORK_STATE_SELECTION, WORK_TYPE_SELECTION


def _plain_text(html_or_text):
    if not html_or_text:
        return ''
    text = re.sub(r'<br\s*/?>', '\n', str(html_or_text), flags=re.I)
    text = re.sub(r'</p\s*>', '\n', text, flags=re.I)
    text = re.sub(r'<[^>]+>', ' ', text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text


class MaintenanceRequestPrintWizard(models.TransientModel):
    _name = 'maintenance.request.print.wizard'
    _description = 'Stampa assegnazione richieste (giorno / settimana)'

    period_mode = fields.Selection(
        selection=[
            ('day', 'Giorno'),
            ('week', 'Settimana'),
        ],
        string='Periodo',
        required=True,
        default='day',
    )
    date_ref = fields.Date(
        string='Data di riferimento',
        required=True,
        default=fields.Date.context_today,
        help="Per il giorno: data da stampare. Per la settimana: un giorno qualsiasi "
             "della settimana (lunedi-domenica).",
    )
    date_from = fields.Date(string='Dal', compute='_compute_period', store=True)
    date_to = fields.Date(string='Al', compute='_compute_period', store=True)
    period_label = fields.Char(compute='_compute_period', store=True)

    user_id = fields.Many2one(
        comodel_name='res.users',
        string='Tecnico',
        help="Filtra per tecnico assegnato (vuoto = tutti).",
    )
    maintenance_team_id = fields.Many2one(
        comodel_name='maintenance.team',
        string='Team',
    )
    work_type = fields.Selection(
        selection=WORK_TYPE_SELECTION,
        string='Tipo manutenzione',
    )
    work_state = fields.Selection(
        selection=WORK_STATE_SELECTION,
        string='Stato',
    )
    include_closed = fields.Boolean(
        string='Includi chiuse',
        default=False,
    )
    include_unscheduled = fields.Boolean(
        string='Includi senza data (solo bozze del periodo)',
        default=False,
        help="Se attivo, include anche richieste senza schedule_date create nel periodo.",
    )
    request_count = fields.Integer(
        string='N. richieste',
        compute='_compute_request_count',
    )

    @api.depends('period_mode', 'date_ref')
    def _compute_period(self):
        for wiz in self:
            ref = wiz.date_ref or fields.Date.context_today(wiz)
            if wiz.period_mode == 'week':
                # lunedì = 0
                start = ref - timedelta(days=ref.weekday())
                end = start + timedelta(days=6)
                wiz.date_from = start
                wiz.date_to = end
                wiz.period_label = _('Settimana %s - %s') % (
                    format_date(wiz.env, start),
                    format_date(wiz.env, end),
                )
            else:
                wiz.date_from = ref
                wiz.date_to = ref
                wiz.period_label = _('Giorno %s') % format_date(
                    wiz.env, ref, date_format='EEEE dd/MM/yyyy',
                )

    @api.depends(
        'period_mode', 'date_ref', 'date_from', 'date_to',
        'user_id', 'maintenance_team_id', 'work_type', 'work_state',
        'include_closed', 'include_unscheduled',
    )
    def _compute_request_count(self):
        for wiz in self:
            wiz.request_count = len(wiz._get_requests())

    def _get_requests(self):
        self.ensure_one()
        if not self.date_from or not self.date_to:
            return self.env['maintenance.request']
        Request = self.env['maintenance.request']
        start_dt = fields.Datetime.to_datetime(self.date_from)
        end_dt = fields.Datetime.to_datetime(self.date_to) + timedelta(days=1, seconds=-1)
        domain = [
            '|',
            '&',
            ('schedule_date', '>=', start_dt),
            ('schedule_date', '<=', end_dt),
            '&',
            ('schedule_date', '=', False),
            '&',
            ('create_date', '>=', start_dt),
            ('create_date', '<=', end_dt),
        ]
        if not self.include_unscheduled:
            domain = [
                ('schedule_date', '>=', start_dt),
                ('schedule_date', '<=', end_dt),
            ]
        if not self.include_closed:
            domain.append(('work_state', '!=', 'closed'))
        if self.user_id:
            domain.append(('user_id', '=', self.user_id.id))
        if self.maintenance_team_id:
            domain.append(('maintenance_team_id', '=', self.maintenance_team_id.id))
        if self.work_type:
            domain.append(('work_type', '=', self.work_type))
        if self.work_state:
            domain.append(('work_state', '=', self.work_state))
        return Request.search(domain, order='schedule_date asc, id asc')

    def _spare_lines_for_request(self, request):
        spares = request.spare_part_ids.filtered(lambda s: s.state != 'cancelled')
        state_labels = {
            'draft': _('previsto'),
            'confirmed': _('confermato'),
            'done': _('consegnato'),
        }
        rows = []
        for spare in spares:
            rows.append({
                'product': spare.product_id.display_name,
                'qty': spare.quantity,
                'uom': spare.product_uom_id.name or '',
                'state': state_labels.get(
                    spare.state,
                    dict(spare._fields['state'].selection).get(spare.state, spare.state),
                ),
                'note': spare.note or '',
            })
        return rows

    def get_report_payload(self):
        """Dati strutturati per QWeb: giorni → richieste sequenziali."""
        self.ensure_one()
        requests = self._get_requests()
        state_sel = dict(WORK_STATE_SELECTION)
        type_sel = dict(WORK_TYPE_SELECTION)
        days = []
        day = self.date_from
        while day <= self.date_to:
            day_start = fields.Datetime.to_datetime(day)
            day_end = day_start + timedelta(days=1, seconds=-1)
            day_reqs = requests.filtered(
                lambda r, ds=day_start, de=day_end: (
                    (r.schedule_date and ds <= fields.Datetime.to_datetime(r.schedule_date) <= de)
                    or (
                        not r.schedule_date
                        and r.create_date
                        and ds <= fields.Datetime.to_datetime(r.create_date) <= de
                    )
                )
            )
            lines = []
            for req in day_reqs.sorted(
                key=lambda r: fields.Datetime.to_datetime(r.schedule_date or r.create_date)
            ):
                when = fields.Datetime.to_datetime(req.schedule_date or req.create_date)
                end = fields.Datetime.to_datetime(req.schedule_end) if req.schedule_end else False
                time_label = when.strftime('%H:%M') if when else '-'
                if end:
                    time_label = '%s - %s' % (when.strftime('%H:%M'), end.strftime('%H:%M'))
                equipment = req.equipment_id
                machine = equipment.display_name if equipment else _('(nessun macchinario)')
                code = ''
                if equipment:
                    code = (
                        getattr(equipment, 'unique_code', False)
                        or getattr(equipment, 'hierarchy_code', False)
                        or ''
                    )
                lines.append({
                    'id': req.id,
                    'name': req.name or '',
                    'time': time_label,
                    'machine': machine,
                    'machine_code': code,
                    'description': _plain_text(req.description) or req.name or '',
                    'notes': (req.work_note or '').strip(),
                    'technician': req.user_id.name if req.user_id else _('Non assegnato'),
                    'team': req.maintenance_team_id.name if req.maintenance_team_id else '',
                    'state': state_sel.get(req.work_state, req.work_state or ''),
                    'state_key': req.work_state or '',
                    'work_type': type_sel.get(req.work_type, req.work_type or ''),
                    'work_type_key': req.work_type or '',
                    'spares': self._spare_lines_for_request(req),
                })
            days.append({
                'date': day,
                'label': format_date(self.env, day, date_format='EEEE dd/MM/yyyy'),
                'lines': lines,
                'count': len(lines),
            })
            day += timedelta(days=1)
        return {
            'period_label': self.period_label,
            'period_mode': self.period_mode,
            'company': self.env.company.name,
            'printed_at': format_datetime(self.env, fields.Datetime.now()),
            'filters': {
                'technician': self.user_id.name if self.user_id else _('Tutti'),
                'team': self.maintenance_team_id.name if self.maintenance_team_id else _('Tutti'),
                'work_type': dict(WORK_TYPE_SELECTION).get(self.work_type, _('Tutti')),
                'work_state': dict(WORK_STATE_SELECTION).get(self.work_state, _('Tutti')),
            },
            'days': days,
            'total': sum(d['count'] for d in days),
        }

    def action_print(self):
        self.ensure_one()
        if not self._get_requests() and not self.env.context.get('force_empty_print'):
            raise UserError(_(
                'Nessuna richiesta nel periodo selezionato. '
                'Modifica i filtri oppure attiva "Includi senza data".'
            ))
        return self.env.ref(
            'maudal_maintenance_industry.action_report_work_assignment'
        ).report_action(self)
