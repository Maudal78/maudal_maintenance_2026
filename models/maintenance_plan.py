# -*- coding: utf-8 -*-
from dateutil.relativedelta import relativedelta

from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError

from .maintenance_request import WORK_TYPE_SELECTION


class MaintenancePlan(models.Model):
    _name = 'maintenance.plan'
    _description = 'Piano di manutenzione programmata'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date_start desc, id desc'

    name = fields.Char(string='Nome piano', required=True, tracking=True)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        'res.company', default=lambda self: self.env.company, required=True,
    )
    equipment_id = fields.Many2one(
        'maintenance.equipment', string='Asset', required=True,
        tracking=True, index=True,
    )
    work_type = fields.Selection(
        WORK_TYPE_SELECTION, string='Tipo manutenzione',
        default='preventive', required=True, tracking=True,
    )
    description = fields.Html(string='Descrizione intervento')
    user_id = fields.Many2one('res.users', string='Tecnico assegnato', tracking=True)
    maintenance_team_id = fields.Many2one('maintenance.team', string='Team')

    interval_number = fields.Integer(
        string='Frequenza', default=1, required=True, tracking=True,
        help='Ogni N unità temporali.',
    )
    interval_unit = fields.Selection([
        ('day', 'Giorni'),
        ('week', 'Settimane'),
        ('month', 'Mesi'),
        ('year', 'Anni'),
    ], string='Unità', default='month', required=True, tracking=True)

    duration_hours = fields.Float(
        string='Durata intervento (ore)', default=2.0, required=True,
        help='Durata di ciascuna richiesta a calendario (giorni/ore).',
    )

    generation_mode = fields.Selection([
        ('on_close', 'Crea la successiva alla chiusura della precedente'),
        ('bulk', 'Crea subito tutte le richieste e inseriscile a calendario'),
    ], string='Modalità generazione', default='on_close', required=True, tracking=True)

    date_start = fields.Datetime(
        string='Inizio prima manutenzione', required=True, tracking=True,
        default=fields.Datetime.now,
    )
    occurrences = fields.Integer(
        string='N. occorrenze', default=12,
        help='In modalità bulk: quante richieste creare (se non usi “Fino al”).',
    )
    date_limit = fields.Date(
        string='Fino al',
        help='In modalità bulk: genera richieste fino a questa data (prioritaria su N. occorrenze).',
    )

    state = fields.Selection([
        ('draft', 'Bozza'),
        ('running', 'Attivo'),
        ('done', 'Completato'),
        ('cancelled', 'Annullato'),
    ], default='draft', tracking=True, index=True)

    next_schedule_date = fields.Datetime(string='Prossima schedulazione', readonly=True)
    request_ids = fields.One2many('maintenance.request', 'plan_id', string='Richieste generate')
    request_count = fields.Integer(compute='_compute_request_count')
    open_request_count = fields.Integer(compute='_compute_request_count')

    @api.depends('request_ids', 'request_ids.work_state')
    def _compute_request_count(self):
        for plan in self:
            plan.request_count = len(plan.request_ids)
            plan.open_request_count = len(plan.request_ids.filtered(
                lambda r: r.work_state not in ('closed',)
            ))

    @api.constrains('interval_number', 'duration_hours', 'occurrences')
    def _check_positive(self):
        for plan in self:
            if plan.interval_number < 1:
                raise ValidationError(_('La frequenza deve essere almeno 1.'))
            if plan.duration_hours <= 0:
                raise ValidationError(_('La durata deve essere maggiore di zero.'))
            if plan.generation_mode == 'bulk' and not plan.date_limit and plan.occurrences < 1:
                raise ValidationError(_('Indicare N. occorrenze oppure una data “Fino al”.'))

    def action_activate(self):
        for plan in self:
            if plan.state == 'running':
                continue
            if plan.generation_mode == 'bulk':
                plan._generate_bulk_requests()
            else:
                plan._generate_next_request(plan.date_start)
            plan.write({
                'state': 'running',
                'next_schedule_date': plan._compute_following_date(plan.date_start),
            })
        return True

    def action_cancel(self):
        self.write({'state': 'cancelled', 'active': False})
        return True

    def action_reset_draft(self):
        self.write({'state': 'draft', 'active': True})
        return True

    def action_view_requests(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Richieste del piano'),
            'res_model': 'maintenance.request',
            'view_mode': 'calendar,list,form',
            'domain': [('plan_id', '=', self.id)],
            'context': {
                'default_plan_id': self.id,
                'default_equipment_id': self.equipment_id.id,
                'default_work_type': self.work_type,
                'default_is_planned_maintenance': True,
            },
        }

    def _delta_kwargs(self):
        self.ensure_one()
        return {f'{self.interval_unit}s': self.interval_number}

    def _compute_following_date(self, from_dt):
        self.ensure_one()
        if not from_dt:
            return False
        return fields.Datetime.to_datetime(from_dt) + relativedelta(**self._delta_kwargs())

    def _iter_schedule_dates(self):
        """Genera le date per modalità bulk."""
        self.ensure_one()
        start = fields.Datetime.to_datetime(self.date_start)
        limit_date = self.date_limit
        max_n = self.occurrences if not limit_date else 500
        current = start
        count = 0
        while count < max_n:
            if limit_date and current.date() > limit_date:
                break
            yield current
            count += 1
            current = current + relativedelta(**self._delta_kwargs())
            if limit_date is None and count >= (self.occurrences or 1):
                break

    def _prepare_request_vals(self, schedule_date):
        self.ensure_one()
        schedule_date = fields.Datetime.to_datetime(schedule_date)
        schedule_end = schedule_date + relativedelta(hours=self.duration_hours or 1.0)
        team = self.maintenance_team_id
        if not team:
            team = self.env['maintenance.team'].search([], limit=1)
        vals = {
            'name': _('%(plan)s — %(date)s') % {
                'plan': self.name,
                'date': fields.Datetime.to_string(schedule_date)[:16],
            },
            'equipment_id': self.equipment_id.id,
            'plan_id': self.id,
            'is_planned_maintenance': True,
            'work_type': self.work_type or 'preventive',
            'work_state': 'scheduled',
            'maintenance_type': 'corrective' if self.work_type == 'corrective' else 'preventive',
            'schedule_date': schedule_date,
            'planned_duration_hours': self.duration_hours or 1.0,
            'schedule_end': schedule_end,
            'description': self.description or False,
            'user_id': self.user_id.id if self.user_id else False,
            'recurring_maintenance': False,
        }
        if team:
            vals['maintenance_team_id'] = team.id
        return vals

    def _generate_next_request(self, schedule_date=None):
        self.ensure_one()
        schedule_date = schedule_date or self.next_schedule_date or self.date_start
        if not schedule_date:
            raise UserError(_('Manca la data di schedulazione.'))
        if self.date_limit and fields.Datetime.to_datetime(schedule_date).date() > self.date_limit:
            self.state = 'done'
            return self.env['maintenance.request']
        # evita duplicati stessa data
        existing = self.request_ids.filtered(
            lambda r: r.schedule_date and abs(
                (fields.Datetime.to_datetime(r.schedule_date) - fields.Datetime.to_datetime(schedule_date)).total_seconds()
            ) < 60
        )
        if existing:
            return existing[:1]
        return self.env['maintenance.request'].create(self._prepare_request_vals(schedule_date))

    def _generate_bulk_requests(self):
        self.ensure_one()
        Request = self.env['maintenance.request']
        created = Request
        for schedule_date in self._iter_schedule_dates():
            created |= Request.create(self._prepare_request_vals(schedule_date))
        if not created:
            raise UserError(_('Nessuna richiesta generata: controlla date e occorrenze.'))
        return created

    def action_generate_next_now(self):
        """Forza creazione della prossima (modalità on_close)."""
        for plan in self.filtered(lambda p: p.state == 'running' and p.generation_mode == 'on_close'):
            req = plan._generate_next_request(plan.next_schedule_date or plan.date_start)
            if req:
                plan.next_schedule_date = plan._compute_following_date(req.schedule_date)
        return True

    def _on_request_closed(self, request):
        """Chiamato quando una richiesta del piano viene chiusa."""
        self.ensure_one()
        if self.state != 'running' or self.generation_mode != 'on_close':
            return
        base = request.schedule_date or fields.Datetime.now()
        following = self._compute_following_date(base)
        self.next_schedule_date = following
        self._generate_next_request(following)
