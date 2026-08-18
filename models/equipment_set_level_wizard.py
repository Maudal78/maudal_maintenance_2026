# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError

from .equipment_category import HIERARCHY_LEVELS


class EquipmentSetLevelWizard(models.TransientModel):
    _name = 'equipment.set.level.wizard'
    _description = 'Imposta livello gerarchico sui selezionati'

    equipment_ids = fields.Many2many(
        comodel_name='maintenance.equipment',
        string='Attrezzature selezionate',
        required=True,
    )
    selection_count = fields.Integer(
        string='N. selezionate',
        compute='_compute_selection_count',
    )
    hierarchy_level = fields.Selection(
        selection=HIERARCHY_LEVELS,
        string='Nuovo livello',
        required=True,
        default='3',
    )
    also_ensure_stock = fields.Boolean(
        string='Se L6, crea/collega prodotto Stock',
        default=True,
        help="Per i ricambi (L6) assicura il prodotto stoccabile magazzino.",
    )

    @api.depends('equipment_ids')
    def _compute_selection_count(self):
        for wiz in self:
            wiz.selection_count = len(wiz.equipment_ids)

    @api.model
    def default_get(self, fields_list):
        vals = super().default_get(fields_list)
        active_ids = self.env.context.get('active_ids') or []
        if self.env.context.get('active_model') == 'maintenance.equipment' and active_ids:
            vals['equipment_ids'] = [(6, 0, active_ids)]
            equipments = self.env['maintenance.equipment'].browse(active_ids)
            levels = set(equipments.mapped('hierarchy_level'))
            if len(levels) == 1:
                vals['hierarchy_level'] = levels.pop()
        return vals

    def action_apply(self):
        self.ensure_one()
        if not self.equipment_ids:
            raise UserError(_('Nessuna attrezzatura selezionata.'))
        if not self.hierarchy_level:
            raise UserError(_('Seleziona un livello gerarchico.'))

        self.equipment_ids.write({'hierarchy_level': self.hierarchy_level})
        if self.also_ensure_stock and self.hierarchy_level == '6':
            self.equipment_ids._ensure_ricambio_stock_product()

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Livello aggiornato'),
                'message': _('Impostato livello «%s» su %s attrezzature.') % (
                    dict(HIERARCHY_LEVELS).get(self.hierarchy_level, self.hierarchy_level),
                    len(self.equipment_ids),
                ),
                'type': 'success',
                'sticky': False,
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }
