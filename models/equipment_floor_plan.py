# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class EquipmentFloorPlan(models.Model):
    _name = 'equipment.floor.plan'
    _description = 'Planimetria stabilimento / area'
    _order = 'name'

    name = fields.Char(string='Nome planimetria', required=True)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        comodel_name='res.company',
        default=lambda self: self.env.company,
        required=True,
    )
    scope_equipment_id = fields.Many2one(
        comodel_name='maintenance.equipment',
        string='Stabilimento / Area di riferimento',
        help="Attrezzatura WBS (L1 Stabilimento o L2 Area) a cui appartiene la planimetria.",
        domain="[('hierarchy_level', 'in', ('0', '1', '2'))]",
    )
    dwg_file = fields.Binary(
        string='File DWG (allegato, non editabile)',
        attachment=True,
        help="DWG originale per archivio/download. La visualizzazione usa l'immagine sotto.",
    )
    dwg_filename = fields.Char(string='Nome file DWG')
    preview_image = fields.Binary(
        string='Immagine planimetria (PNG/JPG/SVG raster)',
        required=True,
        attachment=True,
        help="Immagine usata per la visualizzazione e i click sugli hotspot.",
    )
    note = fields.Text(string='Note')
    hotspot_ids = fields.One2many(
        comodel_name='equipment.floor.plan.hotspot',
        inverse_name='plan_id',
        string='Collegamenti asset',
    )
    hotspot_count = fields.Integer(compute='_compute_hotspot_count')

    @api.depends('hotspot_ids')
    def _compute_hotspot_count(self):
        for rec in self:
            rec.hotspot_count = len(rec.hotspot_ids)

    def action_open_viewer(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.client',
            'tag': 'maudal_wbs_floor_plan_viewer',
            'name': self.name,
            'params': {
                'plan_id': self.id,
            },
            'target': 'current',
        }

    def get_viewer_data(self):
        self.ensure_one()
        preview = self.preview_image
        if isinstance(preview, bytes):
            preview = preview.decode()
        return {
            'id': self.id,
            'name': self.name,
            'preview_image': preview or '',
            'has_dwg': bool(self.dwg_file),
            'hotspots': [{
                'id': h.id,
                'name': h.name,
                'equipment_id': h.equipment_id.id,
                'equipment_name': h.equipment_id.display_name,
                'pos_x': h.pos_x,
                'pos_y': h.pos_y,
                'width': h.width,
                'height': h.height,
            } for h in self.hotspot_ids.filtered('active')],
        }

    def action_download_dwg(self):
        self.ensure_one()
        if not self.dwg_file:
            raise UserError(_('Nessun file DWG caricato.'))
        return {
            'type': 'ir.actions.act_url',
            'url': '/web/content?model=%s&id=%s&field=dwg_file&filename_field=dwg_filename&download=true' % (
                self._name, self.id,
            ),
            'target': 'self',
        }


class EquipmentFloorPlanHotspot(models.Model):
    _name = 'equipment.floor.plan.hotspot'
    _description = 'Hotspot planimetria → attrezzatura'
    _order = 'sequence, id'

    plan_id = fields.Many2one(
        comodel_name='equipment.floor.plan',
        required=True,
        ondelete='cascade',
        index=True,
    )
    name = fields.Char(string='Etichetta', required=True)
    sequence = fields.Integer(default=10)
    equipment_id = fields.Many2one(
        comodel_name='maintenance.equipment',
        string='Attrezzatura collegata',
        required=True,
        ondelete='restrict',
        index=True,
        help="Asset a cui riferirsi per Documentazione e Richieste lavoro.",
    )
    # Posizione in percentuale sull'immagine (0-100)
    pos_x = fields.Float(string='X %', default=10.0, required=True)
    pos_y = fields.Float(string='Y %', default=10.0, required=True)
    width = fields.Float(string='Larghezza %', default=8.0, required=True)
    height = fields.Float(string='Altezza %', default=8.0, required=True)
    active = fields.Boolean(default=True)

    @api.onchange('equipment_id')
    def _onchange_equipment_id(self):
        if self.equipment_id and not self.name:
            self.name = self.equipment_id.name

    @api.constrains('pos_x', 'pos_y', 'width', 'height')
    def _check_percent(self):
        for rec in self:
            for val, label in (
                (rec.pos_x, 'X'), (rec.pos_y, 'Y'),
                (rec.width, 'Larghezza'), (rec.height, 'Altezza'),
            ):
                if val < 0 or val > 100:
                    raise UserError(_('%s deve essere tra 0 e 100.') % label)
