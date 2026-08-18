# -*- coding: utf-8 -*-
from odoo import fields, models, _


class EquipmentAssetQuickWizard(models.TransientModel):
    _name = 'equipment.asset.quick.wizard'
    _description = 'Menu rapido asset (planimetria)'

    equipment_id = fields.Many2one(
        comodel_name='maintenance.equipment',
        required=True,
        readonly=True,
    )
    document_count = fields.Integer(
        related='equipment_id.document_count',
        readonly=True,
    )

    def action_open_documentation(self):
        self.ensure_one()
        return self.equipment_id.action_view_documents()

    def action_open_request(self):
        self.ensure_one()
        return self.equipment_id.action_create_maintenance_request()

    def action_open_equipment(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'maintenance.equipment',
            'res_id': self.equipment_id.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'current',
        }
