# -*- coding: utf-8 -*-
from odoo import api, fields, models, _


class EquipmentDocument(models.Model):
    _name = 'equipment.document'
    _description = 'Documentazione attrezzatura'
    _order = 'sequence, id'

    equipment_id = fields.Many2one(
        comodel_name='maintenance.equipment',
        string='Attrezzatura',
        required=True,
        ondelete='cascade',
        index=True,
    )
    name = fields.Char(string='Titolo', required=True)
    sequence = fields.Integer(default=10)
    doc_type = fields.Selection(
        selection=[
            ('image', 'Immagine'),
            ('manual', 'Manuale'),
            ('drawing', 'Disegno'),
            ('certificate', 'Certificato'),
            ('other', 'Altro documento'),
        ],
        string='Tipo',
        required=True,
        default='other',
        index=True,
    )
    datas = fields.Binary(string='File', required=True, attachment=True)
    datas_fname = fields.Char(string='Nome file')
    mimetype = fields.Char(string='MIME')
    note = fields.Char(string='Note')
    company_id = fields.Many2one(
        related='equipment_id.company_id',
        store=True,
    )

    @api.onchange('datas_fname')
    def _onchange_fname_type(self):
        if not self.datas_fname:
            return
        name = (self.datas_fname or '').lower()
        if any(name.endswith(ext) for ext in ('.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp')):
            self.doc_type = 'image'
        elif any(name.endswith(ext) for ext in ('.pdf', '.doc', '.docx', '.odt')):
            if 'manual' in name or 'manuale' in name:
                self.doc_type = 'manual'
            else:
                self.doc_type = 'other'
        elif any(name.endswith(ext) for ext in ('.dwg', '.dxf', '.svg', '.step', '.stp')):
            self.doc_type = 'drawing'
