# -*- coding: utf-8 -*-
from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError


class MaintenanceSparePart(models.Model):
    _name = 'maintenance.spare.part'
    _description = 'Ricambio per Manutenzione'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'create_date desc'
    _rec_name = 'product_id'

    request_id = fields.Many2one(
        'maintenance.request', string='Richiesta di Lavoro',
        required=True, ondelete='cascade', index=True,
    )
    equipment_id = fields.Many2one(
        'maintenance.equipment', string='Attrezzatura',
        related='request_id.equipment_id', store=True, readonly=True, index=True,
    )
    product_id = fields.Many2one(
        'product.product', string='Ricambio',
        domain="['|', ('is_storable', '=', True), ('type', '=', 'product')]",
        required=True, index=True,
    )
    quantity = fields.Float(string='Quantità', required=True, default=1.0, digits=(16, 2))
    product_uom_id = fields.Many2one(
        'uom.uom', string='UdM', related='product_id.uom_id', readonly=True,
    )
    unit_cost = fields.Float(
        string='Costo unitario',
        related='product_id.standard_price', readonly=True,
    )
    total_cost = fields.Float(
        string='Costo totale',
        compute='_compute_total_cost', store=True, digits=(16, 2),
    )
    state = fields.Selection([
        ('draft', 'Bozza'),
        ('confirmed', 'Confermato'),
        ('done', 'Consegnato'),
        ('cancelled', 'Annullato'),
    ], string='Stato', default='draft', required=True, index=True, tracking=True)
    date_planned = fields.Datetime(string='Data Pianificata', default=fields.Datetime.now, tracking=True)
    date_done = fields.Datetime(string='Data Consegna', readonly=True, tracking=True)
    picking_id = fields.Many2one('stock.picking', string='Prelievo', readonly=True)
    move_id = fields.Many2one('stock.move', string='Movimento', readonly=True)
    location_id = fields.Many2one(
        'stock.location', string='Magazzino Prelievo',
        domain="[('usage', '=', 'internal')]",
        required=True, default=lambda self: self._get_default_location(),
    )
    available_qty = fields.Float(
        string='Disponibile', compute='_compute_available_qty', digits=(16, 2),
    )
    notify_on_consume = fields.Boolean(
        string='Notifica email allo scarico',
        default=True,
        help="Se attivo, allo scarico invia mail agli utenti impostati in Configurazione.",
    )
    cost_interface_ref = fields.Char(string='Rif. costi WBS', readonly=True)
    note = fields.Text(string='Note')

    def _get_default_location(self):
        warehouse = self.env['stock.warehouse'].search(
            [('company_id', '=', self.env.company.id)], limit=1,
        )
        return warehouse.lot_stock_id.id if warehouse else False

    @api.depends('quantity', 'product_id.standard_price')
    def _compute_total_cost(self):
        for rec in self:
            rec.total_cost = (rec.quantity or 0.0) * (rec.product_id.standard_price or 0.0)

    @api.depends('product_id', 'location_id')
    def _compute_available_qty(self):
        Quant = self.env['stock.quant']
        for record in self:
            if record.product_id and record.location_id:
                quants = Quant.search([
                    ('product_id', '=', record.product_id.id),
                    ('location_id', '=', record.location_id.id),
                ])
                record.available_qty = sum(
                    (q.quantity - q.reserved_quantity) for q in quants
                )
            else:
                record.available_qty = 0.0

    @api.onchange('location_id')
    def _onchange_location_id(self):
        if not self.location_id:
            return {'domain': {
                'product_id': ['|', ('is_storable', '=', True), ('type', '=', 'product')],
            }}
        quants = self.env['stock.quant'].search([
            ('location_id', '=', self.location_id.id),
            ('quantity', '>', 0),
        ])
        product_ids = quants.mapped('product_id').ids
        self.product_id = False
        if product_ids:
            return {'domain': {
                'product_id': [
                    ('id', 'in', product_ids),
                    '|', ('is_storable', '=', True), ('type', '=', 'product'),
                ],
            }}
        return {
            'warning': {
                'title': _('Nessun prodotto'),
                'message': _('Non ci sono prodotti disponibili in questo magazzino.'),
            },
            'domain': {'product_id': [('id', '=', False)]},
        }

    @api.constrains('quantity')
    def _check_quantity(self):
        for record in self:
            if record.quantity <= 0:
                raise ValidationError(_('La quantità deve essere maggiore di zero!'))

    def action_confirm(self):
        for record in self:
            if not record.location_id or not record.product_id:
                raise UserError(_('Selezionare magazzino e ricambio!'))
            record.state = 'confirmed'
            move_vals = record._prepare_stock_move()
            if move_vals:
                move = self.env['stock.move'].create(move_vals)
                record.move_id = move.id
        return True

    def action_done(self):
        for record in self:
            if not record.move_id:
                record.action_confirm()
            if not record.move_id:
                raise UserError(_('Nessun movimento di stock!'))
            record._compute_available_qty()
            if record.available_qty < record.quantity:
                raise UserError(_(
                    'Quantità insufficiente: disponibili %(avail)s, richiesti %(qty)s',
                    avail=record.available_qty, qty=record.quantity,
                ))
            move = record.move_id
            move._action_confirm()
            move.quantity = record.quantity
            move._action_assign()
            move.quantity = record.quantity
            move._action_done()
            record.state = 'done'
            record.date_done = fields.Datetime.now()
            record._compute_available_qty()
            record._sync_wbs_cost()
            if record.notify_on_consume:
                record._send_consume_notification()
        return True

    def action_cancel(self):
        for record in self:
            if record.move_id and record.move_id.state not in ('done', 'cancel'):
                record.move_id._action_cancel()
            record.state = 'cancelled'
        return True

    def action_draft(self):
        for record in self:
            if record.move_id and record.move_id.state not in ('done',):
                record.move_id.unlink()
                record.picking_id = False
            record.state = 'draft'
        return True

    def _prepare_stock_move(self):
        self.ensure_one()
        dest_location = self.env.ref('stock.location_production', raise_if_not_found=False)
        if not dest_location:
            dest_location = self.env['stock.location'].search(
                [('usage', '=', 'production')], limit=1,
            )
        if not dest_location:
            dest_location = self.env['stock.location'].search(
                [('usage', '=', 'inventory')], limit=1,
            ) or self.location_id

        picking_type = self.env['stock.picking.type'].search([
            ('code', '=', 'internal'),
            ('warehouse_id.lot_stock_id', '=', self.location_id.id),
        ], limit=1)
        if not picking_type:
            picking_type = self.env['stock.picking.type'].search([
                ('code', '=', 'internal'),
                ('warehouse_id.company_id', '=', self.env.company.id),
            ], limit=1)
        if not picking_type:
            picking_type = self.env['stock.picking.type'].search([], limit=1)
        if not picking_type:
            return False

        if not self.picking_id:
            picking = self.env['stock.picking'].create({
                'picking_type_id': picking_type.id,
                'location_id': self.location_id.id,
                'location_dest_id': dest_location.id,
                'origin': '%s - %s' % (self.request_id.name, self.product_id.display_name),
                'move_type': 'direct',
            })
            self.picking_id = picking.id

        return {
            'product_id': self.product_id.id,
            'product_uom_qty': self.quantity,
            'product_uom': self.product_id.uom_id.id,
            'location_id': self.location_id.id,
            'location_dest_id': dest_location.id,
            'picking_id': self.picking_id.id,
            'picking_type_id': picking_type.id,
            'company_id': self.env.company.id,
            'description_picking': self.product_id.display_name,
            'origin': '%s - %s' % (self.request_id.name, self.product_id.display_name),
            'spare_part_id': self.id,
        }

    def _sync_wbs_cost(self):
        self.ensure_one()
        if 'equipment.cost.interface' not in self.env:
            return
        Cost = self.env['equipment.cost.interface']
        amount = self.total_cost
        equipment = self.equipment_id
        node = equipment
        while node and getattr(node, 'hierarchy_level', False) and str(node.hierarchy_level).isdigit() and int(node.hierarchy_level) > 3:
            node = node.parent_id
        target = node or equipment
        vals = {
            'date': fields.Date.context_today(self),
            'equipment_id': target.id if target else False,
            'equipment_code': (
                (getattr(target, 'hierarchy_code', False) or getattr(target, 'unique_code', False))
                if target else False
            ),
            'amount': amount,
            'amount_type': 'actual',
            'source_system': 'odoo',
            'direction': 'out',
            'sync_state': 'synced',
            'synced_at': fields.Datetime.now(),
            'description': _('Ricambio %s x %s (richiesta %s)') % (
                self.product_id.display_name, self.quantity, self.request_id.name,
            ),
            'request_id': self.request_id.id,
            'external_id': 'SPARES-%s' % self.id,
            'company_id': self.env.company.id,
        }
        if self.cost_interface_ref:
            existing = Cost.search([('external_id', '=', self.cost_interface_ref)], limit=1)
            if existing:
                existing.write(vals)
                return
        line = Cost.create(vals)
        self.cost_interface_ref = line.external_id

    def _send_consume_notification(self):
        self.ensure_one()
        ICP = self.env['ir.config_parameter'].sudo()
        if ICP.get_param('maudal_maintenance_industry.notify_spare_consume', 'True') != 'True':
            return
        users = self.env['res.users'].browse(
            self._parse_user_ids(ICP.get_param('maudal_maintenance_industry.spare_notify_user_ids', ''))
        ).exists()
        if not users:
            return
        template = self.env.ref(
            'maudal_maintenance_industry.mail_template_spare_consume',
            raise_if_not_found=False,
        )
        partner_ids = users.mapped('partner_id').ids
        if template:
            template.send_mail(self.id, force_send=False, email_values={
                'recipient_ids': [(6, 0, partner_ids)],
            })
        else:
            self.message_post(
                body=_(
                    'Scaricato ricambio <b>%(prod)s</b> qta %(qty)s '
                    'da %(loc)s su %(eq)s (richiesta %(req)s). Costo %(cost).2f'
                ) % {
                    'prod': self.product_id.display_name,
                    'qty': self.quantity,
                    'loc': self.location_id.display_name,
                    'eq': self.equipment_id.display_name or '-',
                    'req': self.request_id.name,
                    'cost': self.total_cost,
                },
                partner_ids=partner_ids,
                subtype_xmlid='mail.mt_comment',
            )

    @api.model
    def _parse_user_ids(self, raw):
        if not raw:
            return []
        try:
            import json
            data = json.loads(raw)
            if isinstance(data, list):
                return [int(x) for x in data]
        except Exception:  # noqa: BLE001
            pass
        return [int(x) for x in str(raw).split(',') if str(x).strip().isdigit()]
