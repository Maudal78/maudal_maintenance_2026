# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class MaintenanceBudgetYear(models.Model):
    _name = 'maintenance.budget.year'
    _description = 'Budget manutenzione annuale'
    _order = 'year desc'
    _inherit = ['mail.thread', 'mail.activity.mixin']

    name = fields.Char(compute='_compute_name', store=True)
    year = fields.Integer(
        string='Anno di competenza',
        required=True,
        default=lambda self: fields.Date.today().year + 1,
        tracking=True,
        index=True,
    )
    company_id = fields.Many2one(
        comodel_name='res.company',
        required=True,
        default=lambda self: self.env.company,
    )
    currency_id = fields.Many2one(
        comodel_name='res.currency',
        related='company_id.currency_id',
        store=True,
    )
    state = fields.Selection(
        selection=[
            ('draft', 'Bozza / Forecast'),
            ('approved', 'Approvato'),
            ('open', 'Esercizio aperto'),
            ('closed', 'Chiuso'),
        ],
        default='draft',
        tracking=True,
        required=True,
    )
    amount_planned_total = fields.Monetary(
        string='Budget totale previsto',
        currency_field='currency_id',
        tracking=True,
        help="Plafond complessivo approvato per l'anno.",
    )
    amount_lines = fields.Monetary(
        string='Somma linee in redazione',
        compute='_compute_amounts',
        currency_field='currency_id',
        store=True,
    )
    amount_lines_all = fields.Monetary(
        string='Somma tutte le linee',
        compute='_compute_amounts',
        currency_field='currency_id',
        store=True,
        help="Totale senza filtri di inclusione.",
    )
    amount_excluded = fields.Monetary(
        string='Escluso dai filtri',
        compute='_compute_amounts',
        currency_field='currency_id',
        store=True,
    )
    amount_transferred = fields.Monetary(
        string='Trasferito a lavori',
        compute='_compute_amounts',
        currency_field='currency_id',
        store=True,
    )
    amount_actual = fields.Monetary(
        string='Consuntivo interventi',
        compute='_compute_amounts',
        currency_field='currency_id',
        store=True,
    )
    amount_remaining = fields.Monetary(
        string='Residuo budget',
        compute='_compute_amounts',
        currency_field='currency_id',
        store=True,
    )
    amount_ke_included = fields.Float(
        string='Totale k€ in redazione',
        compute='_compute_amounts',
        digits=(16, 3),
        store=True,
    )
    line_ids = fields.One2many(
        comodel_name='maintenance.budget.line',
        inverse_name='budget_year_id',
        string='Lavori / progetti previsti',
    )
    line_count = fields.Integer(compute='_compute_amounts', store=True)
    line_count_included = fields.Integer(
        string='Linee incluse',
        compute='_compute_amounts',
        store=True,
    )
    note = fields.Html(string='Note')

    # --- Filtri redazione (checkbox) ---
    filter_text = fields.Char(
        string='Cerca nelle linee',
        help="Filtra in tempo reale per nome, WBS, CDC o attrezzatura.",
    )
    filter_hide_excluded = fields.Boolean(
        string='Nascondi linee escluse',
        default=False,
        help="Se attivo mostra solo le linee conteggiate in redazione.",
    )

    include_class_mp = fields.Boolean(string='MP', default=True)
    include_class_ni = fields.Boolean(string='NI', default=True)
    include_class_extra = fields.Boolean(string='Extra', default=True)
    include_class_sicurezza = fields.Boolean(string='Sicurezza&Ambiente (classe)', default=True)
    include_class_ordinario = fields.Boolean(string='Ordinario / Controllo di Legge', default=True)
    include_class_correttiva = fields.Boolean(string='Correttiva (classe)', default=True)
    include_class_other = fields.Boolean(string='Altro / vuoto', default=True)

    include_work_corrective = fields.Boolean(string='Correttiva', default=True)
    include_work_preventive = fields.Boolean(string='Preventiva', default=True)
    include_work_improvement = fields.Boolean(string='Migliorativa', default=True)
    include_work_new_plant = fields.Boolean(string='Nuovo Impianto', default=True)
    include_work_security = fields.Boolean(string='Sicurezza&Ambiente', default=True)
    include_work_legal = fields.Boolean(string='Controllo di Legge', default=True)
    include_work_empty = fields.Boolean(string='Senza tipologia', default=True)

    _sql_constraints = [
        (
            'year_company_uniq',
            'unique(year, company_id)',
            'Esiste gia\' un budget per questo anno e azienda.',
        ),
    ]

    @api.depends('year', 'company_id')
    def _compute_name(self):
        for rec in self:
            rec.name = _('Budget manutenzione %s') % (rec.year or '')

    @api.depends(
        'amount_planned_total',
        'line_ids.amount_planned',
        'line_ids.amount_ke',
        'line_ids.state',
        'line_ids.amount_actual',
        'line_ids.count_in_budget',
        'line_ids.request_id.equipment_id',
    )
    def _compute_amounts(self):
        for rec in self:
            all_lines = rec.line_ids.filtered(lambda l: l.state != 'cancelled')
            included = all_lines.filtered(lambda l: l.count_in_budget)
            rec.line_count = len(all_lines)
            rec.line_count_included = len(included)
            rec.amount_lines_all = sum(all_lines.mapped('amount_planned'))
            rec.amount_lines = sum(included.mapped('amount_planned'))
            rec.amount_excluded = rec.amount_lines_all - rec.amount_lines
            rec.amount_ke_included = sum(included.mapped('amount_ke')) or (
                rec.amount_lines / 1000.0 if rec.amount_lines else 0.0
            )
            transferred = included.filtered(lambda l: l.state == 'transferred')
            rec.amount_transferred = sum(transferred.mapped('amount_planned'))
            rec.amount_actual = sum(included.mapped('amount_actual'))
            base = rec.amount_planned_total or rec.amount_lines
            rec.amount_remaining = base - rec.amount_transferred

    def _inclusion_class_map(self):
        self.ensure_one()
        return {
            'MP': self.include_class_mp,
            'NI': self.include_class_ni,
            'Extra': self.include_class_extra,
            'Sicurezza': self.include_class_sicurezza,
            'Ordinario': self.include_class_ordinario,
            'Correttiva': self.include_class_correttiva,
            'other': self.include_class_other,
            False: self.include_class_other,
            '': self.include_class_other,
        }

    def _inclusion_work_map(self):
        self.ensure_one()
        return {
            'preventive': self.include_work_preventive,
            'corrective': self.include_work_corrective,
            'improvement': self.include_work_improvement,
            'new_plant': self.include_work_new_plant,
            'security': self.include_work_security,
            'legal': self.include_work_legal,
            False: self.include_work_empty,
            '': self.include_work_empty,
        }

    def _line_matches_inclusion(self, line):
        self.ensure_one()
        class_ok = self._inclusion_class_map().get(
            line.budget_type if line.budget_type else False,
            self.include_class_other,
        )
        work_ok = self._inclusion_work_map().get(
            line.work_type if line.work_type else False,
            self.include_work_empty,
        )
        return bool(class_ok and work_ok)

    def _line_matches_text(self, line):
        self.ensure_one()
        text = (self.filter_text or '').strip().lower()
        if not text:
            return True
        hay = ' '.join([
            line.name or '',
            line.wbs_code or '',
            line.wbs_path or '',
            line.cdc_code or '',
            line.equipment_id.display_name or '',
            line.budget_type or '',
            line.work_type or '',
        ]).lower()
        return text in hay

    def write(self, vals):
        res = super().write(vals)
        filter_keys = {
            'include_class_mp', 'include_class_ni', 'include_class_extra',
            'include_class_sicurezza', 'include_class_ordinario',
            'include_class_correttiva', 'include_class_other',
            'include_work_preventive', 'include_work_corrective',
            'include_work_legal', 'include_work_security',
            'include_work_improvement', 'include_work_new_plant',
            'include_work_empty', 'filter_text', 'filter_hide_excluded',
        }
        if filter_keys.intersection(vals):
            self.action_apply_inclusion_filters()
        return res

    def action_apply_inclusion_filters(self):
        """Applica le checkbox alle linee e ricalcola i totali."""
        for rec in self:
            for line in rec.line_ids:
                included = rec._line_matches_inclusion(line)
                visible = True
                if rec.filter_hide_excluded and not included:
                    visible = False
                if rec.filter_text and not rec._line_matches_text(line):
                    visible = False
                line.write({
                    'count_in_budget': included,
                    'ui_visible': visible,
                })
        return True

    @api.onchange(
        'include_class_mp', 'include_class_ni', 'include_class_extra',
        'include_class_sicurezza', 'include_class_ordinario',
        'include_class_correttiva', 'include_class_other',
        'include_work_preventive', 'include_work_corrective',
        'include_work_legal', 'include_work_security',
        'include_work_improvement', 'include_work_new_plant',
        'include_work_empty',
        'filter_text', 'filter_hide_excluded',
    )
    def _onchange_inclusion_filters(self):
        """Aggiorna in tempo reale inclusione linee e cifre in form."""
        for rec in self:
            for line in rec.line_ids:
                included = rec._line_matches_inclusion(line)
                line.count_in_budget = included
                visible = True
                if rec.filter_hide_excluded and not included:
                    visible = False
                if rec.filter_text and not rec._line_matches_text(line):
                    visible = False
                line.ui_visible = visible

    def action_select_all_classes(self):
        self.write({
            'include_class_mp': True,
            'include_class_ni': True,
            'include_class_extra': True,
            'include_class_sicurezza': True,
            'include_class_ordinario': True,
            'include_class_correttiva': True,
            'include_class_other': True,
        })
        return self.action_apply_inclusion_filters()

    def action_clear_all_classes(self):
        self.write({
            'include_class_mp': False,
            'include_class_ni': False,
            'include_class_extra': False,
            'include_class_sicurezza': False,
            'include_class_ordinario': False,
            'include_class_correttiva': False,
            'include_class_other': False,
        })
        return self.action_apply_inclusion_filters()

    def action_select_all_work_types(self):
        self.write({
            'include_work_corrective': True,
            'include_work_preventive': True,
            'include_work_improvement': True,
            'include_work_new_plant': True,
            'include_work_security': True,
            'include_work_legal': True,
            'include_work_empty': True,
        })
        return self.action_apply_inclusion_filters()

    def action_clear_all_work_types(self):
        self.write({
            'include_work_corrective': False,
            'include_work_preventive': False,
            'include_work_improvement': False,
            'include_work_new_plant': False,
            'include_work_security': False,
            'include_work_legal': False,
            'include_work_empty': False,
        })
        return self.action_apply_inclusion_filters()

    def action_sync_plafond_from_included(self):
        """Imposta il plafond = somma linee attualmente incluse."""
        for rec in self:
            rec.amount_planned_total = rec.amount_lines
        return True

    def action_approve(self):
        for rec in self:
            included = rec.line_ids.filtered(
                lambda l: l.count_in_budget and l.state != 'cancelled'
            )
            if not rec.amount_planned_total and not included:
                raise UserError(_('Imposta un budget totale o almeno una linea inclusa.'))
            if not rec.amount_planned_total:
                rec.amount_planned_total = sum(included.mapped('amount_planned'))
            rec.state = 'approved'
            included.filtered(lambda l: l.state == 'draft').write({'state': 'approved'})

    def action_open_year(self):
        for rec in self:
            rec.state = 'open'

    def action_close(self):
        self.write({'state': 'closed'})

    def action_transfer_selected(self):
        """Apre wizard: trasferisce linee approvate in richieste manutenzione dell'anno."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Attiva lavori da budget'),
            'res_model': 'maintenance.budget.transfer.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_budget_year_id': self.id},
        }

    def action_view_lines(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.name,
            'res_model': 'maintenance.budget.line',
            'view_mode': 'list,form,pivot,graph',
            'domain': [('budget_year_id', '=', self.id)],
            'context': {'default_budget_year_id': self.id},
        }


class MaintenanceBudgetLine(models.Model):
    _name = 'maintenance.budget.line'
    _description = 'Linea budget / forecast manutenzione'
    _order = 'budget_year_id desc, sequence, id'
    _inherit = ['mail.thread']

    name = fields.Char(string='Descrizione lavoro / progetto', required=True, tracking=True)
    sequence = fields.Integer(default=10)
    budget_year_id = fields.Many2one(
        comodel_name='maintenance.budget.year',
        string='Budget anno',
        required=True,
        ondelete='cascade',
        index=True,
    )
    year = fields.Integer(related='budget_year_id.year', store=True, index=True)
    company_id = fields.Many2one(related='budget_year_id.company_id', store=True)
    currency_id = fields.Many2one(related='budget_year_id.currency_id')
    equipment_id = fields.Many2one(
        comodel_name='maintenance.equipment',
        string='Asset / attrezzatura',
        required=True,
        tracking=True,
        index=True,
    )
    hierarchy_level = fields.Selection(
        related='equipment_id.hierarchy_level',
        store=True,
    )
    maintenance_team_id = fields.Many2one(
        comodel_name='maintenance.team',
        string='Team',
    )
    amount_planned = fields.Monetary(
        string='Importo previsto',
        required=True,
        currency_field='currency_id',
        tracking=True,
    )
    amount_actual = fields.Monetary(
        string='Importo consuntivo',
        currency_field='currency_id',
        compute='_compute_amount_actual',
        store=True,
    )
    variance = fields.Monetary(
        string='Scostamento',
        currency_field='currency_id',
        compute='_compute_amount_actual',
        store=True,
    )
    description = fields.Html(string='Dettaglio')
    planned_date = fields.Date(
        string='Data prevista intervento',
        help="Indicativa nell'anno di competenza.",
    )
    state = fields.Selection(
        selection=[
            ('draft', 'Bozza'),
            ('approved', 'Approvata'),
            ('transferred', 'Trasferita in richiesta'),
            ('cancelled', 'Annullata'),
        ],
        default='draft',
        tracking=True,
        required=True,
        index=True,
    )
    request_id = fields.Many2one(
        comodel_name='maintenance.request',
        string='Richiesta manutenzione',
        copy=False,
        readonly=True,
    )
    cost_interface_id = fields.Many2one(
        comodel_name='equipment.cost.interface',
        string='Riga interfaccia ERP',
        copy=False,
        readonly=True,
    )
    count_in_budget = fields.Boolean(
        string='In redazione',
        default=True,
        index=True,
        help="Se spuntato la linea entra nei totali del budget. "
             "Governato dalle checkbox Classe/Tipo manutenzione sulla scheda anno.",
    )
    ui_visible = fields.Boolean(
        string='Visibile (filtro UI)',
        default=True,
        help="Usato dal filtro di ricerca in scheda budget.",
    )
    origin_request_id = fields.Many2one(
        comodel_name='maintenance.request',
        string='Richiesta origine (ricorda budget)',
        copy=False,
        index=True,
        help="Richiesta corrente che ha generato questa voce per l'anno successivo.",
    )

    @api.depends('request_id', 'request_id.amount_actual', 'request_id.amount_planned', 'amount_planned')
    def _compute_amount_actual(self):
        for rec in self:
            if rec.request_id:
                actual = rec.request_id.amount_actual or rec.request_id.amount_planned or 0.0
            else:
                actual = 0.0
            rec.amount_actual = actual
            rec.variance = (rec.amount_planned or 0.0) - actual

    def action_approve(self):
        self.filtered(lambda l: l.state == 'draft').write({'state': 'approved'})

    def action_cancel(self):
        for rec in self:
            if rec.state == 'transferred' and rec.request_id:
                raise UserError(_(
                    'La linea %(name)s e\' gia\' trasferita. Annulla prima la richiesta.',
                    name=rec.name,
                ))
            rec.state = 'cancelled'

    def action_transfer_to_request(self):
        """Crea maintenance.request e scala il budget."""
        Request = self.env['maintenance.request']
        CostIface = self.env['equipment.cost.interface']
        for rec in self:
            if rec.state == 'transferred':
                continue
            if not rec.count_in_budget:
                raise UserError(_(
                    'La linea %(name)s e\' esclusa dalla redazione budget.',
                    name=rec.name,
                ))
            if rec.state == 'cancelled':
                raise UserError(_('Impossibile trasferire una linea annullata.'))
            budget = rec.budget_year_id
            if budget.state not in ('approved', 'open'):
                raise UserError(_(
                    'Il budget %(year)s deve essere approvato o aperto.',
                    year=budget.year,
                ))
            plafond = budget.amount_planned_total or sum(
                budget.line_ids.filtered(
                    lambda l: l.state != 'cancelled' and l.count_in_budget
                ).mapped('amount_planned')
            )
            already = sum(
                budget.line_ids.filtered(
                    lambda l: l.state == 'transferred' and l.count_in_budget
                ).mapped('amount_planned')
            )
            if plafond and (already + rec.amount_planned) > (plafond + 0.01):
                raise UserError(_(
                    'Importo %(amt)s supera il residuo budget (%(rem)s).',
                    amt=rec.amount_planned,
                    rem=plafond - already,
                ))
            schedule = rec.planned_date
            request_vals = {
                'name': rec.name,
                'equipment_id': rec.equipment_id.id,
                'description': rec.description or rec.name,
                'maintenance_team_id': (
                    rec.maintenance_team_id.id
                    or rec.equipment_id.maintenance_team_id.id
                    or False
                ),
                'amount_planned': rec.amount_planned,
                'budget_line_id': rec.id,
                'budget_year_id': budget.id,
            }
            if schedule:
                request_vals['schedule_date'] = schedule
            request = Request.create(request_vals)
            iface = CostIface.create_from_budget_line(rec, request)
            rec.write({
                'state': 'transferred',
                'request_id': request.id,
                'cost_interface_id': iface.id if iface else False,
            })
            if budget.state == 'approved':
                budget.state = 'open'
        return True


class MaintenanceBudgetTransferWizard(models.TransientModel):
    _name = 'maintenance.budget.transfer.wizard'
    _description = 'Trasferisci linee budget in richieste'

    budget_year_id = fields.Many2one(
        comodel_name='maintenance.budget.year',
        required=True,
    )
    line_ids = fields.Many2many(
        comodel_name='maintenance.budget.line',
        string='Linee da attivare',
        domain="[('budget_year_id', '=', budget_year_id), ('state', 'in', ('draft', 'approved')), ('count_in_budget', '=', True)]",
    )

    @api.onchange('budget_year_id')
    def _onchange_budget_year_id(self):
        if self.budget_year_id:
            self.line_ids = self.budget_year_id.line_ids.filtered(
                lambda l: l.state in ('draft', 'approved') and l.count_in_budget
            )

    def action_confirm(self):
        self.ensure_one()
        if not self.line_ids:
            raise UserError(_('Seleziona almeno una linea.'))
        self.line_ids.action_approve()
        self.line_ids.action_transfer_to_request()
        return {'type': 'ir.actions.act_window_close'}


class MaintenanceRequestBudget(models.Model):
    _inherit = 'maintenance.request'

    amount_planned = fields.Monetary(
        string='Importo previsto',
        currency_field='currency_id',
        tracking=True,
    )
    amount_actual = fields.Monetary(
        string='Importo consuntivo',
        currency_field='currency_id',
        tracking=True,
        help="Costo reale a chiusura intervento (manodopera, ricambi, esterni).",
    )
    currency_id = fields.Many2one(
        comodel_name='res.currency',
        default=lambda self: self.env.company.currency_id,
    )
    labor_cost = fields.Monetary(
        string='Costo manodopera',
        currency_field='currency_id',
        tracking=True,
        help="Costo manodopera dell'intervento (ore × tariffa o importo manuale).",
    )
    budget_line_id = fields.Many2one(
        comodel_name='maintenance.budget.line',
        string='Linea budget origine',
        copy=False,
        readonly=True,
    )
    budget_year_id = fields.Many2one(
        comodel_name='maintenance.budget.year',
        string='Anno budget',
        copy=False,
        index=True,
    )
    cost_interface_ids = fields.One2many(
        comodel_name='equipment.cost.interface',
        inverse_name='request_id',
        string='Movimenti costo ERP',
    )

    remember_for_budget = fields.Boolean(
        string='Ricorda nel budget',
        default=False,
        tracking=True,
        index=True,
        copy=False,
        help="Se attivo, la richiesta genera/aggiorna automaticamente una voce "
             "nel budget dell'anno successivo (ricambi + manodopera, oppure stima).",
    )
    budget_estimate_amount = fields.Monetary(
        string='Stima a budget (anno successivo)',
        currency_field='currency_id',
        tracking=True,
        copy=False,
        help="Importo da proporre nel budget anno successivo. "
             "Se vuoto, si usano ricambi + manodopera / consuntivo.",
    )
    budget_next_year_id = fields.Many2one(
        comodel_name='maintenance.budget.year',
        string='Budget anno successivo',
        copy=False,
        readonly=True,
    )
    budget_next_line_id = fields.Many2one(
        comodel_name='maintenance.budget.line',
        string='Voce budget anno successivo',
        copy=False,
        readonly=True,
    )
    budget_carry_amount = fields.Monetary(
        string='Importo portato a budget',
        currency_field='currency_id',
        compute='_compute_budget_carry_amount',
    )

    @api.depends(
        'spare_part_cost', 'labor_cost',
        'amount_actual', 'amount_planned', 'budget_estimate_amount',
    )
    def _compute_budget_carry_amount(self):
        for rec in self:
            if rec.budget_estimate_amount:
                rec.budget_carry_amount = rec.budget_estimate_amount
            else:
                rec.budget_carry_amount = rec._get_budget_carry_amount_from_costs()

    def _get_budget_carry_amount_from_costs(self):
        self.ensure_one()
        spare = 0.0
        if 'spare_part_cost' in self._fields:
            spare = self.spare_part_cost or 0.0
        labor = self.labor_cost or 0.0
        total = spare + labor
        if total > 0:
            return total
        if self.amount_actual:
            return self.amount_actual
        if self.amount_planned:
            return self.amount_planned
        return 0.0

    @api.onchange('planned_duration_hours')
    def _onchange_suggest_labor_cost(self):
        for rec in self:
            if rec.labor_cost:
                continue
            hours = rec.planned_duration_hours or 0.0
            if hours <= 0:
                continue
            rate = float(self.env['ir.config_parameter'].sudo().get_param(
                'maudal_maintenance_industry.labor_hourly_rate', '45.0'
            ) or 45.0)
            rec.labor_cost = round(hours * rate, 2)

    def write(self, vals):
        if self.env.context.get('skip_budget_flag_sync'):
            res = super().write(vals)
            if any(k in vals for k in ('amount_actual', 'amount_planned', 'equipment_id', 'stage_id')):
                self._sync_cost_interface_from_request()
            return res
        flag_on = vals.get('remember_for_budget') is True
        flag_off = vals.get('remember_for_budget') is False
        res = super().write(vals)
        sync_keys = (
            'amount_actual', 'amount_planned', 'equipment_id', 'stage_id',
            'labor_cost', 'budget_estimate_amount',
            'name', 'work_type',
        )
        if any(k in vals for k in ('amount_actual', 'amount_planned', 'equipment_id', 'stage_id')):
            self._sync_cost_interface_from_request()
        if flag_off:
            self._remove_next_year_budget_line()
        elif flag_on or (
            any(k in vals for k in sync_keys) and any(self.mapped('remember_for_budget'))
        ):
            ready = self.filtered(
                lambda r: r.remember_for_budget and (
                    r.budget_estimate_amount or r._get_budget_carry_amount_from_costs()
                )
            )
            ready._sync_next_year_budget_line()
        return res

    @api.onchange('remember_for_budget')
    def _onchange_remember_for_budget(self):
        for rec in self:
            if not rec.remember_for_budget:
                continue
            amount = rec._get_budget_carry_amount_from_costs()
            if amount > 0 and not rec.budget_estimate_amount:
                rec.budget_estimate_amount = amount
            elif amount <= 0 and not rec.budget_estimate_amount:
                return {
                    'warning': {
                        'title': _('Stima a budget richiesta'),
                        'message': _(
                            'Non risultano importi di ricambi o manodopera. '
                            'Compila il campo «Stima a budget» oppure usa '
                            '«Inserisci / aggiorna stima».'
                        ),
                    }
                }

    @api.constrains('remember_for_budget', 'budget_estimate_amount', 'labor_cost')
    def _check_remember_budget_has_amount(self):
        for rec in self:
            if not rec.remember_for_budget:
                continue
            if rec.budget_estimate_amount or rec._get_budget_carry_amount_from_costs():
                continue
            raise ValidationError(_(
                'Richiesta «%(name)s»: per «Ricorda nel budget» serve un importo '
                '(ricambi + manodopera) oppure una stima esplicita.',
                name=rec.display_name,
            ))

    def action_toggle_remember_for_budget(self):
        """Pulsante: attiva flag e sincronizza o apre wizard stima."""
        self.ensure_one()
        if self.remember_for_budget:
            self.remember_for_budget = False
            return True
        amount = self._get_budget_carry_amount_from_costs()
        if amount > 0:
            self.write({
                'remember_for_budget': True,
                'budget_estimate_amount': self.budget_estimate_amount or amount,
            })
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('Ricorda nel budget'),
                    'message': _(
                        'Voce creata/aggiornata nel budget %(year)s per %(amt).2f EUR '
                        '(ricambi + manodopera / consuntivo).'
                    ) % {
                        'year': self.budget_next_year_id.year if self.budget_next_year_id else '',
                        'amt': self.budget_carry_amount,
                    },
                    'type': 'success',
                    'sticky': False,
                },
            }
        # nessuna cifra: chiedi stima
        wiz = self.env['maintenance.request.budget.estimate.wizard'].create({
            'request_id': self.id,
            'amount': self.budget_estimate_amount or 0.0,
        })
        return {
            'type': 'ir.actions.act_window',
            'name': _('Stima a budget anno successivo'),
            'res_model': 'maintenance.request.budget.estimate.wizard',
            'res_id': wiz.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def action_open_budget_estimate_wizard(self):
        self.ensure_one()
        wiz = self.env['maintenance.request.budget.estimate.wizard'].create({
            'request_id': self.id,
            'amount': self.budget_estimate_amount or self._get_budget_carry_amount_from_costs() or 0.0,
            'suggested_spare': getattr(self, 'spare_part_cost', 0.0) or 0.0,
            'suggested_labor': self.labor_cost or 0.0,
        })
        return {
            'type': 'ir.actions.act_window',
            'name': _('Stima a budget anno successivo'),
            'res_model': 'maintenance.request.budget.estimate.wizard',
            'res_id': wiz.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def _target_budget_year(self):
        """Anno budget successivo rispetto alla data richiesta / anno corrente."""
        self.ensure_one()
        today = fields.Date.context_today(self)
        base = today
        if self.schedule_date:
            base = fields.Date.to_date(self.schedule_date)
        elif self.create_date:
            base = fields.Date.to_date(self.create_date)
        target_year = base.year + 1
        BudgetYear = self.env['maintenance.budget.year']
        company = self.env.company
        budget = BudgetYear.search([
            ('year', '=', target_year),
            ('company_id', '=', company.id),
        ], limit=1)
        if not budget:
            budget = BudgetYear.create({
                'year': target_year,
                'company_id': company.id,
                'state': 'draft',
                'note': _(
                    '<p>Creato automaticamente da richieste con flag '
                    '<em>Ricorda nel budget</em>.</p>'
                ),
            })
        return budget

    def _map_work_to_budget_type(self):
        self.ensure_one()
        return {
            'preventive': 'MP',
            'corrective': 'Correttiva',
            'preventive': 'MP',
            'improvement': 'Extra',
            'new_plant': 'NI',
            'security': 'Sicurezza',
            'legal': 'Ordinario',
        }.get(self.work_type or '', 'other')

    def _sync_next_year_budget_line(self):
        BudgetLine = self.env['maintenance.budget.line']
        for req in self:
            if not req.remember_for_budget:
                continue
            if not req.equipment_id:
                continue
            amount = req.budget_estimate_amount or req._get_budget_carry_amount_from_costs()
            if amount <= 0:
                continue
            budget = req._target_budget_year()
            btype = req._map_work_to_budget_type()
            name = _('Da richiesta: %s') % (req.name or req.display_name)
            vals = {
                'budget_year_id': budget.id,
                'name': name[:200],
                'equipment_id': req.equipment_id.id,
                'amount_planned': amount,
                'amount_ke': amount / 1000.0,
                'budget_type': btype,
                'work_type': req.work_type or False,
                'source_type': 'request_analysis',
                'count_in_budget': True,
                'cdc_code': False,
                'wbs_code': req.equipment_id.unique_code or False,
                'wbs_path': req.equipment_id.progressive_code or False,
                'origin_request_id': req.id,
                'proposal_basis': _(
                    'Flag «Ricorda nel budget» su richiesta %(req)s.\n'
                    'Ricambi: %(spare).2f | Manodopera: %(labor).2f | '
                    'Stima/consuntivo usato: %(amt).2f'
                ) % {
                    'req': req.display_name,
                    'spare': getattr(req, 'spare_part_cost', 0.0) or 0.0,
                    'labor': req.labor_cost or 0.0,
                    'amt': amount,
                },
                'description': req.description or req.name,
                'state': 'draft',
            }
            line = req.budget_next_line_id
            if line and line.exists() and line.state != 'cancelled':
                # non sovrascrivere linee gia' trasferite
                if line.state == 'transferred':
                    continue
                line.write({
                    k: v for k, v in vals.items()
                    if k not in ('budget_year_id', 'origin_request_id')
                })
            else:
                line = BudgetLine.create(vals)
            req.with_context(skip_budget_flag_sync=True).write({
                'budget_next_year_id': budget.id,
                'budget_next_line_id': line.id,
                'budget_estimate_amount': amount,
            })
            if not budget.amount_planned_total:
                budget.amount_planned_total = budget.amount_lines

    def _remove_next_year_budget_line(self):
        for req in self:
            line = req.budget_next_line_id
            if line and line.exists() and line.state in ('draft', 'approved'):
                line.write({'state': 'cancelled'})
            req.with_context(skip_budget_flag_sync=True).write({
                'budget_next_line_id': False,
                'budget_next_year_id': False,
            })

    def _sync_cost_interface_from_request(self):
        CostIface = self.env['equipment.cost.interface']
        for req in self:
            amount = req.amount_actual or req.amount_planned
            if not amount or not req.equipment_id:
                continue
            CostIface.upsert_from_request(req)


class MaintenanceSparePartBudgetHook(models.Model):
    _inherit = 'maintenance.spare.part'

    def write(self, vals):
        res = super().write(vals)
        if any(k in vals for k in ('state', 'quantity', 'product_id', 'unit_cost')):
            reqs = self.mapped('request_id').filtered('remember_for_budget')
            # aggiorna stima automatica da costi se non forzata solo-stima
            for req in reqs:
                costs = req._get_budget_carry_amount_from_costs()
                if costs > 0:
                    req.with_context(skip_budget_flag_sync=True).budget_estimate_amount = costs
            reqs._sync_next_year_budget_line()
        return res

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        reqs = records.mapped('request_id').filtered('remember_for_budget')
        reqs._sync_next_year_budget_line()
        return records


class MaintenanceRequestBudgetEstimateWizard(models.TransientModel):
    _name = 'maintenance.request.budget.estimate.wizard'
    _description = 'Stima importo per budget anno successivo'

    request_id = fields.Many2one(
        comodel_name='maintenance.request',
        required=True,
        readonly=True,
    )
    currency_id = fields.Many2one(related='request_id.currency_id')
    suggested_spare = fields.Monetary(
        string='Ricambi rilevati',
        currency_field='currency_id',
        readonly=True,
    )
    suggested_labor = fields.Monetary(
        string='Manodopera rilevata',
        currency_field='currency_id',
        readonly=True,
    )
    amount = fields.Monetary(
        string='Stima a budget (EUR)',
        currency_field='currency_id',
        required=True,
        help="Inserisci la stima da proporre nel budget dell'anno successivo.",
    )
    note = fields.Text(string='Nota')

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        req = self.env['maintenance.request'].browse(
            self.env.context.get('default_request_id') or res.get('request_id')
        )
        if req:
            res.setdefault('suggested_spare', getattr(req, 'spare_part_cost', 0.0) or 0.0)
            res.setdefault('suggested_labor', req.labor_cost or 0.0)
            if not res.get('amount'):
                res['amount'] = (
                    req.budget_estimate_amount
                    or req._get_budget_carry_amount_from_costs()
                    or 0.0
                )
        return res

    def action_confirm(self):
        self.ensure_one()
        if not self.amount or self.amount <= 0:
            raise UserError(_('Inserisci una stima maggiore di zero.'))
        req = self.request_id
        vals = {
            'remember_for_budget': True,
            'budget_estimate_amount': self.amount,
        }
        if self.note:
            basis = (req.description or '') + (
                '<p><strong>Stima budget:</strong> %s</p>' % self.note
            )
            vals['description'] = basis
        req.write(vals)
        req._sync_next_year_budget_line()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Stima salvata'),
                'message': _(
                    'Flag attivo. Voce nel budget %(year)s: %(amt).2f EUR.'
                ) % {
                    'year': req.budget_next_year_id.year if req.budget_next_year_id else '',
                    'amt': self.amount,
                },
                'type': 'success',
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }
