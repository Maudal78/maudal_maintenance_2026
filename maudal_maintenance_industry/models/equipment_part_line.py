# -*- coding: utf-8 -*-
from odoo import api, fields, models


class EquipmentPartLine(models.Model):
    _name = 'equipment.part.line'
    _description = 'Riga Parte / Ricambio (Scheda Macchina)'
    _order = 'equipment_id, id'

    equipment_id = fields.Many2one(
        comodel_name='maintenance.equipment',
        string='Attrezzatura',
        required=True,
        ondelete='cascade',
        index=True,
    )
    product_id = fields.Many2one(
        comodel_name='product.product',
        string='Prodotto',
        required=True,
        domain="['|', ('is_storable', '=', True), ('type', '=', 'product')]",
        help="Prodotto/ricambio stoccabile (Stock / Warehouse nativi Odoo).",
    )
    free_qty = fields.Float(
        related='product_id.free_qty',
        string='Qta libera',
        readonly=True,
        digits='Product Unit of Measure',
    )
    virtual_available = fields.Float(
        related='product_id.virtual_available',
        string='Prevista',
        readonly=True,
        digits='Product Unit of Measure',
    )
    name = fields.Char(string='Descrizione')
    quantity = fields.Float(string='Quantita\'', default=1.0)
    product_uom_id = fields.Many2one(
        related='product_id.uom_id', string='UoM', readonly=True)
    default_code = fields.Char(
        related='product_id.default_code', string='Riferimento', readonly=True)
    qty_available = fields.Float(
        related='product_id.qty_available', string='Giacenza', readonly=True)
    note = fields.Char(string='Note')

    usage_count = fields.Integer(
        string='Utilizzi',
        compute='_compute_usage_stats',
        help="Quante volte il ricambio e' stato scaricato via richieste di manutenzione.",
    )
    qty_consumed = fields.Float(
        string='Qta\' consumata',
        compute='_compute_usage_stats',
        digits=(16, 2),
    )
    last_usage_date = fields.Datetime(
        string='Ultimo utilizzo',
        compute='_compute_usage_stats',
    )

    @api.onchange('product_id')
    def _onchange_product_id(self):
        for line in self:
            if line.product_id and not line.name:
                line.name = line.product_id.display_name

    @api.depends(
        'product_id',
        'equipment_id',
        'equipment_id.spare_part_ids',
        'equipment_id.spare_part_ids.state',
        'equipment_id.spare_part_ids.quantity',
        'equipment_id.spare_part_ids.date_done',
    )
    def _compute_usage_stats(self):
        Spare = self.env['maintenance.spare.part']
        for line in self:
            if not line.product_id or not line.equipment_id:
                line.usage_count = 0
                line.qty_consumed = 0.0
                line.last_usage_date = False
                continue
            equip_ids = line.equipment_id._get_hierarchy_equipment().ids
            spares = Spare.search([
                ('equipment_id', 'in', equip_ids),
                ('product_id', '=', line.product_id.id),
                ('state', '=', 'done'),
            ])
            line.usage_count = len(spares)
            line.qty_consumed = sum(spares.mapped('quantity'))
            dates = [d for d in spares.mapped('date_done') if d]
            if not dates:
                dates = [d for d in spares.mapped('date_planned') if d]
            line.last_usage_date = max(dates) if dates else False
