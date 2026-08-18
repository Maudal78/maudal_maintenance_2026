# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class EquipmentDeleteChildrenWizard(models.TransientModel):
    _name = 'equipment.delete.children.wizard'
    _description = 'Elimina tutti i figli e sotto-figli attrezzatura'

    equipment_id = fields.Many2one(
        comodel_name='maintenance.equipment',
        string='Attrezzatura / Macchinario',
        required=True,
        readonly=True,
        ondelete='cascade',
    )
    equipment_name = fields.Char(
        related='equipment_id.name',
        string='Nome attrezzatura',
        readonly=True,
    )
    descendant_count = fields.Integer(
        string='Figli e sotto-figli',
        compute='_compute_descendant_count',
    )
    operator_name = fields.Char(
        string='Nome di chi esegue',
        required=True,
        help="Nome e cognome della persona che autorizza/esegue l'eliminazione.",
    )
    execution_date = fields.Date(
        string='Data esecuzione',
        required=True,
        default=fields.Date.context_today,
    )
    confirm_equipment_name = fields.Char(
        string='Riscrivi il nome dell\'attrezzatura per confermare',
        help="Per sicurezza digita esattamente il nome del macchinario.",
    )

    @api.depends('equipment_id')
    def _compute_descendant_count(self):
        Equipment = self.env['maintenance.equipment']
        for wiz in self:
            if not wiz.equipment_id:
                wiz.descendant_count = 0
                continue
            wiz.descendant_count = Equipment.search_count([
                ('id', 'child_of', wiz.equipment_id.id),
                ('id', '!=', wiz.equipment_id.id),
            ])

    def action_confirm_delete(self):
        self.ensure_one()
        eq = self.equipment_id
        if not eq:
            raise UserError(_('Attrezzatura non trovata.'))
        if not (self.operator_name or '').strip():
            raise UserError(_('Inserisci il nome di chi esegue l\'eliminazione.'))
        if not self.execution_date:
            raise UserError(_('Inserisci la data di esecuzione.'))
        expected = (eq.name or '').strip()
        typed = (self.confirm_equipment_name or '').strip()
        if typed != expected:
            raise UserError(_(
                'Per confermare digita esattamente il nome dell\'attrezzatura: «%s».'
            ) % expected)

        descendants = self.env['maintenance.equipment'].search([
            ('id', 'child_of', eq.id),
            ('id', '!=', eq.id),
        ])
        count = len(descendants)
        if not count:
            raise UserError(_('Nessun figlio da eliminare.'))

        # Elimina dal basso verso l'alto (parent_id ondelete=restrict)
        ordered = descendants.sorted(
            key=lambda r: (r.parent_path or '').count('/') + len(r.parent_path or ''),
            reverse=True,
        )
        ordered.unlink()

        body = _(
            'Eliminati <b>%(count)s</b> figli/sotto-figli WBS.<br/>'
            'Eseguito da: <b>%(who)s</b><br/>'
            'Data: <b>%(when)s</b>'
        ) % {
            'count': count,
            'who': self.operator_name.strip(),
            'when': self.execution_date,
        }
        if hasattr(eq, 'message_post'):
            eq.message_post(body=body)
        eq.default_structure_generated = False

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Figli eliminati'),
                'message': _('Rimossi %s elementi sotto «%s».') % (count, eq.name),
                'type': 'warning',
                'sticky': False,
                'next': {
                    'type': 'ir.actions.act_window',
                    'res_model': 'maintenance.equipment',
                    'res_id': eq.id,
                    'views': [(False, 'form')],
                    'target': 'current',
                },
            },
        }
