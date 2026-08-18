# -*- coding: utf-8 -*-
from odoo import api, fields, models

from .stock_product_utils import stockable_product_domain


class MaintenanceSparePartStock(models.Model):
    """Allinea i ricambi manutenzione ai prodotti stoccabili nativi (Odoo 19)."""
    _inherit = 'maintenance.spare.part'

    product_id = fields.Many2one(
        comodel_name='product.product',
        domain="['|', ('is_storable', '=', True), ('type', '=', 'product')]",
    )

    @api.onchange('location_id')
    def _onchange_location_id(self):
        """Filtra prodotti disponibili nell'ubicazione (stock.quant) + stoccabili."""
        if self.location_id:
            quants = self.env['stock.quant'].search([
                ('location_id', '=', self.location_id.id),
                ('quantity', '>', 0),
            ])
            product_ids = quants.mapped('product_id').ids
            base = stockable_product_domain()
            if product_ids:
                self.product_id = False
                return {
                    'domain': {
                        'product_id': [('id', 'in', product_ids)] + base,
                    }
                }
            self.product_id = False
            return {
                'warning': {
                    'title': 'Nessun prodotto',
                    'message': 'Non ci sono prodotti disponibili in questa ubicazione.',
                },
                'domain': {'product_id': [('id', '=', False)]},
            }
        return {'domain': {'product_id': stockable_product_domain()}}
