# -*- coding: utf-8 -*-
import base64
import io
import logging

from odoo import api, fields, models, _
from odoo.exceptions import UserError

from .equipment_category import HIERARCHY_LEVELS
from .wbs_icons import load_icon_b64

_logger = logging.getLogger(__name__)

LABEL_ICON_CHOICES = [
    ('processo', 'Produzione / Macchina'),
    ('organo', 'Organo / Componente'),
    ('officina', 'Manutenzione / Officina'),
    ('qualita', 'Qualita'),
    ('utilities', 'Utilities'),
    ('logistica', 'Logistica'),
    ('azienda', 'Azienda'),
    ('stabilimento', 'Stabilimento'),
    ('capannone', 'Area'),
    ('default', 'Generica'),
]


class EquipmentQrLabelWizard(models.TransientModel):
    _name = 'equipment.qr.label.wizard'
    _description = 'Generazione massiva QR / etichette attrezzature'

    selection_mode = fields.Selection(
        selection=[
            ('level', 'Per livello gerarchico'),
            ('category', 'Per categoria'),
            ('parent', 'Sotto un padre (stabilimento/area/asset)'),
            ('manual', 'Selezione singola / elenco'),
        ],
        string='Criterio selezione',
        required=True,
        default='level',
    )
    hierarchy_level = fields.Selection(
        selection=HIERARCHY_LEVELS,
        string='Livello',
        default='3',
    )
    category_ids = fields.Many2many(
        comodel_name='maintenance.equipment.category',
        string='Categorie',
    )
    parent_id = fields.Many2one(
        comodel_name='maintenance.equipment',
        string='Padre WBS',
    )
    equipment_ids = fields.Many2many(
        comodel_name='maintenance.equipment',
        string='Attrezzature',
    )

    label_width_mm = fields.Float(string='Larghezza (mm)', default=50.0, required=True)
    label_height_mm = fields.Float(string='Altezza (mm)', default=30.0, required=True)
    margin_mm = fields.Float(string='Margini (mm)', default=2.0, required=True)
    print_position = fields.Selection(
        selection=[
            ('center', 'Centrato'),
            ('top_left', 'In alto a sinistra'),
            ('top_right', 'In alto a destra'),
            ('bottom_left', 'In basso a sinistra'),
            ('bottom_right', 'In basso a destra'),
        ],
        string='Posizione stampa sul foglio',
        default='center',
        required=True,
    )
    content_mode = fields.Selection(
        selection=[
            ('qr_only', 'Solo QR code'),
            ('qr_icon', 'QR + icona asset'),
            ('qr_icon_maint', 'QR + icona asset + icona manutenzione'),
        ],
        string='Contenuto etichetta',
        default='qr_icon',
        required=True,
    )
    label_icon = fields.Selection(
        selection=LABEL_ICON_CHOICES,
        string='Icona rappresentativa',
        default='officina',
        required=True,
    )
    use_equipment_wbs_icon = fields.Boolean(
        string='Preferisci icona WBS dell\'attrezzatura se presente',
        default=True,
    )
    include_name = fields.Boolean(string='Stampa nome attrezzatura', default=True)
    include_code = fields.Boolean(string='Stampa codice univoco', default=True)
    include_description = fields.Boolean(string='Stampa descrizione', default=True)
    regenerate_qr = fields.Boolean(
        string='Rigenera QR (SVG + link richiesta lavoro)',
        default=True,
        help="Il QR punta a un URL che apre una nuova richiesta di lavoro "
             "con l'asset già selezionato.",
    )
    preview_count = fields.Integer(string='Attrezzature trovate', compute='_compute_targets')

    @api.depends(
        'selection_mode', 'hierarchy_level', 'category_ids',
        'parent_id', 'equipment_ids',
    )
    def _compute_targets(self):
        for wiz in self:
            wiz.preview_count = len(wiz._get_target_equipments())

    def _get_target_equipments(self):
        self.ensure_one()
        Equipment = self.env['maintenance.equipment']
        if self.selection_mode == 'level':
            return Equipment.search([('hierarchy_level', '=', self.hierarchy_level)])
        if self.selection_mode == 'category':
            if not self.category_ids:
                return Equipment.browse()
            return Equipment.search([('category_id', 'in', self.category_ids.ids)])
        if self.selection_mode == 'parent':
            if not self.parent_id:
                return Equipment.browse()
            return Equipment.search([
                ('id', 'child_of', self.parent_id.id),
                ('id', '!=', self.parent_id.id),
            ])
        return self.equipment_ids

    def action_generate(self):
        self.ensure_one()
        targets = self._get_target_equipments()
        if not targets:
            raise UserError(_('Nessuna attrezzatura selezionata.'))
        if self.label_width_mm <= 0 or self.label_height_mm <= 0:
            raise UserError(_('Dimensioni etichetta non valide.'))

        for eq in targets:
            if not eq.unique_code:
                eq.sudo().write({
                    'unique_code': (
                        self.env['ir.sequence'].next_by_code(
                            'maintenance.equipment.hierarchy'
                        ) or _('AST-%s') % eq.id
                    ),
                })
            if self.regenerate_qr:
                eq.invalidate_recordset([
                    'qr_code', 'qr_code_svg', 'qr_code_svg_data',
                    'qr_code_value', 'qr_display_name',
                ])
                eq._compute_qr_code()
            elif not eq.qr_code_svg:
                eq._compute_qr_code()
            label_b64 = self._render_label_image(eq)
            eq.write({
                'label_qr_image': label_b64,
                'label_width_mm': self.label_width_mm,
                'label_height_mm': self.label_height_mm,
                'label_margin_mm': self.margin_mm,
                'label_print_position': self.print_position,
                'label_content_mode': self.content_mode,
                'label_icon_name': self.label_icon,
            })

        return self.env.ref(
            'maudal_maintenance_industry.action_report_equipment_qr_labels'
        ).report_action(targets)

    def _render_label_image(self, equipment):
        """Compone PNG etichetta (QR + icone opzionali)."""
        self.ensure_one()
        try:
            from PIL import Image, ImageDraw, ImageFont
        except ImportError:
            # Fallback: solo QR gia' presente
            return equipment.qr_code

        # ~10 px per mm a 96dpi-ish for screen; print uses report mm
        scale = 8
        w = max(40, int(self.label_width_mm * scale))
        h = max(40, int(self.label_height_mm * scale))
        margin = max(2, int(self.margin_mm * scale))
        img = Image.new('RGB', (w, h), 'white')
        draw = ImageDraw.Draw(img)

        # QR
        qr_img = None
        if equipment.qr_code:
            try:
                qr_img = Image.open(io.BytesIO(base64.b64decode(equipment.qr_code))).convert('RGB')
            except Exception:  # noqa: BLE001
                qr_img = None
        if not qr_img:
            try:
                raw = self.env['ir.actions.report'].barcode(
                    'QR',
                    equipment.qr_code_value
                    or equipment._get_maintenance_request_qr_url()
                    or equipment.unique_code
                    or equipment.name
                    or 'AST',
                    width=256, height=256, humanreadable=0,
                )
                qr_img = Image.open(io.BytesIO(raw)).convert('RGB')
            except Exception as err:  # noqa: BLE001
                _logger.warning('QR label fallback failed: %s', err)
                return equipment.qr_code

        content = self.content_mode
        icon_slot = 0
        if content in ('qr_icon', 'qr_icon_maint'):
            icon_slot = 1
        if content == 'qr_icon_maint':
            icon_slot = 2

        text_h = 0
        if self.include_name or self.include_code or self.include_description:
            text_h = int(h * 0.28)

        usable_h = h - 2 * margin - text_h
        usable_w = w - 2 * margin
        qr_size = min(usable_h, int(usable_w * (0.7 if icon_slot else 1.0)))
        qr_img = qr_img.resize((qr_size, qr_size))

        x_qr = margin
        y_qr = margin
        if self.print_position == 'center':
            x_qr = margin + (usable_w - qr_size - (icon_slot * int(qr_size * 0.45))) // 2
            y_qr = margin + max(0, (usable_h - qr_size) // 2)
        elif self.print_position == 'top_right':
            x_qr = w - margin - qr_size
        elif self.print_position == 'bottom_left':
            y_qr = h - margin - text_h - qr_size
        elif self.print_position == 'bottom_right':
            x_qr = w - margin - qr_size
            y_qr = h - margin - text_h - qr_size

        img.paste(qr_img, (x_qr, y_qr))

        def _open_icon_image(data):
            raw = base64.b64decode(data)
            # SVG → PNG se possibile (icone WBS sono SVG)
            if raw[:200].lstrip().startswith(b'<') or b'<svg' in raw[:400].lower():
                try:
                    import cairosvg
                    raw = cairosvg.svg2png(bytestring=raw, output_width=128, output_height=128)
                except Exception:  # noqa: BLE001
                    # Fallback: badge colorato
                    badge = Image.new('RGBA', (64, 64), (30, 132, 73, 255))
                    return badge
            return Image.open(io.BytesIO(raw)).convert('RGBA')

        def _paste_icon(name, xy, size):
            data = None
            if self.use_equipment_wbs_icon and equipment.wbs_icon and name == 'asset':
                data = equipment.wbs_icon
            else:
                data = load_icon_b64(name if name != 'asset' else self.label_icon)
            if not data:
                return
            try:
                icon = _open_icon_image(data)
                icon = icon.resize((size, size))
                img.paste(icon, xy, icon if icon.mode == 'RGBA' else None)
            except Exception as err:  # noqa: BLE001
                _logger.debug('Icon paste skip: %s', err)

        icon_size = max(16, int(qr_size * 0.4))
        if icon_slot >= 1:
            _paste_icon('asset', (x_qr + qr_size + 4, y_qr), icon_size)
        if icon_slot >= 2:
            _paste_icon('officina', (x_qr + qr_size + 4, y_qr + icon_size + 4), icon_size)

        try:
            font = ImageFont.load_default()
        except Exception:  # noqa: BLE001
            font = None
        ty = h - margin - text_h + 2
        if self.include_code:
            code = equipment.unique_code or equipment.hierarchy_code or ''
            if code:
                draw.text((margin, ty), code[:42], fill='#0b3d2e', font=font)
                ty += 12
        if self.include_name and equipment.name:
            draw.text((margin, ty), (equipment.name or '')[:42], fill='black', font=font)
            ty += 12
        if self.include_description:
            desc = equipment._qr_plain_description()
            if desc:
                draw.text((margin, ty), desc[:48], fill='#444444', font=font)

        buf = io.BytesIO()
        img.save(buf, format='PNG')
        return base64.b64encode(buf.getvalue())
