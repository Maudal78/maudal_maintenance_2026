# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class EquipmentCostInterface(models.Model):
    """
    Tabella ponte con ERP commerciale.

    - In ingresso: l'ERP scrive date / asset (codice) / importo → conteggiato su WBS
    - In uscita: Odoo scrive forecast/consuntivi da budget e interventi
    - Rollup: amount_self + somma figli gerarchici
    """
    _name = 'equipment.cost.interface'
    _description = 'Interfaccia costi asset ↔ ERP'
    _order = 'date desc, id desc'
    _rec_name = 'display_name'

    display_name = fields.Char(compute='_compute_display_name', store=True)
    company_id = fields.Many2one(
        comodel_name='res.company',
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )
    currency_id = fields.Many2one(
        comodel_name='res.currency',
        related='company_id.currency_id',
        store=True,
    )
    date = fields.Date(
        string='Data',
        required=True,
        index=True,
        default=fields.Date.context_today,
    )
    fiscal_year = fields.Integer(
        string='Anno',
        compute='_compute_fiscal_year',
        store=True,
        index=True,
    )
    equipment_id = fields.Many2one(
        comodel_name='maintenance.equipment',
        string='Attrezzatura',
        index=True,
        ondelete='restrict',
    )
    equipment_code = fields.Char(
        string='Codice asset (ERP)',
        index=True,
        help="unique_code o hierarchy_code usato dall'ERP per matching.",
    )
    hierarchy_level = fields.Selection(
        related='equipment_id.hierarchy_level',
        store=True,
    )
    parent_equipment_id = fields.Many2one(
        related='equipment_id.parent_id',
        store=True,
        string='Padre WBS',
    )
    amount = fields.Monetary(
        string='Importo riga',
        required=True,
        currency_field='currency_id',
        help="Valore inserito su questo nodo (da ERP o da Odoo).",
    )
    amount_children = fields.Monetary(
        string='Importo figli (rollup)',
        compute='_compute_rollup',
        store=True,
        currency_field='currency_id',
        help="Somma degli importi dei discendenti nella stessa tipologia/anno.",
    )
    amount_total = fields.Monetary(
        string='Totale cumulate (nodo+figli)',
        compute='_compute_rollup',
        store=True,
        currency_field='currency_id',
    )
    amount_type = fields.Selection(
        selection=[
            ('budget', 'Budget / Forecast'),
            ('actual', 'Consuntivo'),
            ('commitment', 'Impegno'),
        ],
        string='Tipo',
        required=True,
        default='actual',
        index=True,
    )
    source_system = fields.Selection(
        selection=[
            ('odoo', 'Odoo Manutenzione'),
            ('erp', 'ERP commerciale'),
            ('manual', 'Inserimento manuale'),
        ],
        string='Sistema origine',
        required=True,
        default='manual',
        index=True,
    )
    external_id = fields.Char(
        string='ID esterno ERP',
        index=True,
        help="Chiave univoca nel gestionale commerciale per idempotenza.",
    )
    external_ref = fields.Char(string='Riferimento documento ERP')
    sync_state = fields.Selection(
        selection=[
            ('pending', 'Da sincronizzare'),
            ('synced', 'Sincronizzato'),
            ('error', 'Errore'),
            ('ignored', 'Ignorato'),
        ],
        default='pending',
        index=True,
    )
    sync_message = fields.Char(string='Messaggio sync')
    synced_at = fields.Datetime(string='Ultima sync')
    direction = fields.Selection(
        selection=[
            ('in', 'ERP → Odoo'),
            ('out', 'Odoo → ERP'),
            ('both', 'Bidirezionale'),
        ],
        default='in',
        required=True,
    )
    description = fields.Char(string='Descrizione')
    request_id = fields.Many2one(
        comodel_name='maintenance.request',
        string='Richiesta manutenzione',
        index=True,
        ondelete='set null',
    )
    budget_line_id = fields.Many2one(
        comodel_name='maintenance.budget.line',
        string='Linea budget',
        ondelete='set null',
    )
    budget_year_id = fields.Many2one(
        comodel_name='maintenance.budget.year',
        string='Budget anno',
        index=True,
    )
    active = fields.Boolean(default=True)

    @api.constrains('external_id', 'company_id')
    def _check_external_id_uniq(self):
        for rec in self:
            if not rec.external_id:
                continue
            dup = self.search_count([
                ('external_id', '=', rec.external_id),
                ('company_id', '=', rec.company_id.id),
                ('id', '!=', rec.id),
            ])
            if dup:
                raise ValidationError(_(
                    'ID esterno %(ext)s gia\' presente per questa azienda.',
                    ext=rec.external_id,
                ))

    @api.depends('date')
    def _compute_fiscal_year(self):
        for rec in self:
            rec.fiscal_year = rec.date.year if rec.date else False

    @api.depends('equipment_id', 'date', 'amount', 'amount_type', 'description')
    def _compute_display_name(self):
        for rec in self:
            eq = rec.equipment_id.display_name if rec.equipment_id else (rec.equipment_code or '?')
            rec.display_name = '%s | %s | %s' % (rec.date or '', eq, rec.amount)

    @api.depends(
        'amount',
        'amount_type',
        'fiscal_year',
        'equipment_id',
        'equipment_id.child_ids',
        'equipment_id.child_ids.child_ids',
    )
    def _compute_rollup(self):
        """Cumula spese dei discendenti WBS (stesso tipo e anno)."""
        for rec in self:
            if not rec.equipment_id:
                rec.amount_children = 0.0
                rec.amount_total = rec.amount or 0.0
                continue
            descendants = rec.equipment_id.child_ids
            # tutti i discendenti via parent_path se disponibile
            if hasattr(rec.equipment_id, 'parent_path') and rec.equipment_id.parent_path:
                descendants = self.env['maintenance.equipment'].search([
                    ('id', 'child_of', rec.equipment_id.id),
                    ('id', '!=', rec.equipment_id.id),
                ])
            else:
                descendants = rec._get_descendants(rec.equipment_id)
            domain = [
                ('equipment_id', 'in', descendants.ids),
                ('amount_type', '=', rec.amount_type),
                ('fiscal_year', '=', rec.fiscal_year),
                ('company_id', '=', rec.company_id.id),
                ('active', '=', True),
            ]
            children_amount = sum(
                self.search(domain).mapped('amount')
            ) if descendants else 0.0
            rec.amount_children = children_amount
            rec.amount_total = (rec.amount or 0.0) + children_amount

    def _get_descendants(self, equipment):
        result = equipment.child_ids
        for child in equipment.child_ids:
            result |= self._get_descendants(child)
        return result

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            self._match_equipment(vals)
        records = super().create(vals_list)
        records._after_erp_inbound()
        return records

    def write(self, vals):
        if any(k in vals for k in ('equipment_code', 'equipment_id')):
            # match su ogni record se serve
            pass
        if 'equipment_code' in vals and not vals.get('equipment_id'):
            for rec in self:
                matched = self._find_equipment_by_code(
                    vals['equipment_code'],
                    vals.get('company_id') or rec.company_id.id,
                )
                if matched:
                    vals = dict(vals, equipment_id=matched.id)
                    break
        res = super().write(vals)
        if any(k in vals for k in ('amount', 'date', 'equipment_id', 'amount_type', 'source_system')):
            self.filtered(lambda r: r.source_system == 'erp')._after_erp_inbound()
            # invalida rollup genitori
            self._recompute_parent_rollups()
        return res

    @api.model
    def _match_equipment(self, vals):
        if vals.get('equipment_id') or not vals.get('equipment_code'):
            return
        eq = self._find_equipment_by_code(
            vals['equipment_code'],
            vals.get('company_id') or self.env.company.id,
        )
        if eq:
            vals['equipment_id'] = eq.id

    @api.model
    def _find_equipment_by_code(self, code, company_id):
        if not code:
            return self.env['maintenance.equipment']
        Equipment = self.env['maintenance.equipment']
        eq = Equipment.search([
            '|',
            ('unique_code', '=', code),
            ('hierarchy_code', '=', code),
            ('company_id', 'in', [False, company_id]),
        ], limit=1)
        return eq

    def _after_erp_inbound(self):
        """Se arriva dall'ERP un consuntivo, aggiorna richiesta/asset collegati."""
        for rec in self.filtered(lambda r: r.source_system == 'erp' and r.equipment_id):
            rec.direction = 'in'
            rec.sync_state = 'synced'
            rec.synced_at = fields.Datetime.now()
            if rec.amount_type == 'actual' and rec.request_id:
                if not rec.request_id.amount_actual:
                    rec.request_id.amount_actual = rec.amount

    def _recompute_parent_rollups(self):
        equipments = self.mapped('equipment_id')
        parents = self.env['maintenance.equipment']
        for eq in equipments:
            current = eq.parent_id
            while current:
                parents |= current
                current = current.parent_id
        if not parents:
            return
        related = self.search([
            ('equipment_id', 'in', parents.ids),
            ('fiscal_year', 'in', list(set(self.mapped('fiscal_year')))),
        ])
        related._compute_rollup()

    @api.model
    def create_from_budget_line(self, budget_line, request):
        return self.create({
            'date': budget_line.planned_date or fields.Date.today(),
            'equipment_id': budget_line.equipment_id.id,
            'equipment_code': (
                budget_line.equipment_id.unique_code
                or budget_line.equipment_id.hierarchy_code
            ),
            'amount': budget_line.amount_planned,
            'amount_type': 'budget',
            'source_system': 'odoo',
            'direction': 'out',
            'sync_state': 'pending',
            'description': budget_line.name,
            'request_id': request.id,
            'budget_line_id': budget_line.id,
            'budget_year_id': budget_line.budget_year_id.id,
            'company_id': budget_line.company_id.id,
            'external_ref': 'BUDGET-%s-%s' % (budget_line.year, budget_line.id),
        })

    @api.model
    def upsert_from_request(self, request):
        amount = request.amount_actual or request.amount_planned
        if not amount or not request.equipment_id:
            return self.browse()
        amount_type = 'actual' if request.amount_actual else 'budget'
        existing = self.search([
            ('request_id', '=', request.id),
            ('source_system', '=', 'odoo'),
            ('amount_type', '=', amount_type),
        ], limit=1)
        vals = {
            'date': fields.Date.to_date(request.schedule_date) if request.schedule_date else fields.Date.today(),
            'equipment_id': request.equipment_id.id,
            'equipment_code': (
                request.equipment_id.unique_code or request.equipment_id.hierarchy_code
            ),
            'amount': amount,
            'amount_type': amount_type,
            'source_system': 'odoo',
            'direction': 'out',
            'sync_state': 'pending',
            'description': request.name,
            'request_id': request.id,
            'budget_line_id': request.budget_line_id.id if request.budget_line_id else False,
            'budget_year_id': request.budget_year_id.id if request.budget_year_id else False,
            'company_id': request.equipment_id.company_id.id or self.env.company.id,
            'external_ref': 'MR-%s' % request.id,
        }
        if existing:
            existing.write(vals)
            return existing
        return self.create(vals)

    @api.model
    def import_from_erp_values(self, rows):
        """
        API semplice per integrazione:
        rows = [{'date', 'equipment_code', 'amount', 'amount_type', 'external_id', ...}]
        """
        created = self.browse()
        for row in rows:
            ext = row.get('external_id')
            if ext:
                existing = self.search([
                    ('external_id', '=', ext),
                    ('company_id', '=', row.get('company_id') or self.env.company.id),
                ], limit=1)
                if existing:
                    existing.write({
                        'amount': row['amount'],
                        'date': row.get('date') or existing.date,
                        'sync_state': 'synced',
                        'synced_at': fields.Datetime.now(),
                        'source_system': 'erp',
                        'direction': 'in',
                    })
                    created |= existing
                    continue
            created |= self.create({
                'date': row.get('date') or fields.Date.today(),
                'equipment_code': row.get('equipment_code'),
                'equipment_id': row.get('equipment_id'),
                'amount': row['amount'],
                'amount_type': row.get('amount_type', 'actual'),
                'source_system': 'erp',
                'direction': 'in',
                'external_id': ext,
                'external_ref': row.get('external_ref'),
                'description': row.get('description'),
                'company_id': row.get('company_id') or self.env.company.id,
                'sync_state': 'synced',
                'synced_at': fields.Datetime.now(),
            })
        return created

    def action_mark_synced(self):
        self.write({
            'sync_state': 'synced',
            'synced_at': fields.Datetime.now(),
        })

    def action_recompute_rollups(self):
        self._compute_rollup()
