# -*- coding: utf-8 -*-
from odoo import models, fields


class StockMove(models.Model):
    _inherit = 'stock.move'

    spare_part_id = fields.Many2one(
        'maintenance.spare.part', string='Ricambio', ondelete='set null', index=True,
    )
    request_id = fields.Many2one(
        'maintenance.request', string='Richiesta di Manutenzione',
        related='spare_part_id.request_id', store=True, index=True,
    )


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    spare_part_ids = fields.One2many(
        'maintenance.spare.part', 'picking_id', string='Ricambi', readonly=True,
    )
