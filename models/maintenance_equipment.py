# -*- coding: utf-8 -*-
from odoo import models, fields, api, _


class MaintenanceEquipment(models.Model):
    _inherit = 'maintenance.equipment'

    spare_part_ids = fields.One2many(
        'maintenance.spare.part', 'equipment_id', string='Storico Ricambi', readonly=True,
    )
    spare_part_count = fields.Integer(
        string='Numero Ricambi Utilizzati', compute='_compute_spare_part_count', store=True,
    )
    total_spare_cost = fields.Float(
        string='Costo Totale Ricambi', compute='_compute_total_spare_cost', store=True,
    )

    @api.depends('spare_part_ids')
    def _compute_spare_part_count(self):
        for equipment in self:
            equipment.spare_part_count = len(equipment.spare_part_ids)

    @api.depends('spare_part_ids.quantity', 'spare_part_ids.product_id.standard_price', 'spare_part_ids.state')
    def _compute_total_spare_cost(self):
        for equipment in self:
            total = 0.0
            for spare in equipment.spare_part_ids.filtered(lambda s: s.state == 'done'):
                total += spare.quantity * (spare.product_id.standard_price or 0.0)
            equipment.total_spare_cost = total

    def action_view_spare_parts_history(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Storico Ricambi'),
            'res_model': 'maintenance.spare.part',
            'view_mode': 'list,form',
            'views': [(False, 'list'), (False, 'form')],
            'domain': [('equipment_id', '=', self.id)],
            'context': {'default_equipment_id': self.id},
        }
