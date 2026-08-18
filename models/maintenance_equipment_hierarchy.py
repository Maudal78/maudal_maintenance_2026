# -*- coding: utf-8 -*-
import base64
import html
import io
import logging
import math
import re

from odoo import api, fields, models, _
from odoo.exceptions import ValidationError

from .equipment_category import HIERARCHY_LEVELS, MAX_HIERARCHY_LEVEL

_logger = logging.getLogger(__name__)


class MaintenanceEquipment(models.Model):
    _inherit = 'maintenance.equipment'
    _parent_store = True
    _parent_name = 'parent_id'

    hierarchy_level = fields.Selection(
        selection=HIERARCHY_LEVELS,
        string='Livello Gerarchico',
        default='3',
        required=True,
        index=True,
        tracking=True,
        help="Azienda → Stabilimento → Area → Asset → Organo → Particolare → Ricambio. "
             "Le Aree possono anche essere direttamente sotto Azienda.",
    )

    parent_id = fields.Many2one(
        comodel_name='maintenance.equipment',
        string='Padre',
        index=True,
        ondelete='restrict',
        tracking=True,
        help="Padre WBS: Azienda, Stabilimento o Area (le Aree possono stare sotto Azienda o Stabilimento).",
    )
    wbs_icon = fields.Binary(
        string='Icona WBS',
        attachment=True,
    )
    wbs_icon_name = fields.Char(string='Nome file icona')
    hierarchy_card_color = fields.Char(
        string='Colore scheda gerarchia',
        compute='_compute_hierarchy_card_color',
    )
    parent_path = fields.Char(index=True, unaccent=False)
    child_ids = fields.One2many(
        comodel_name='maintenance.equipment',
        inverse_name='parent_id',
        string='Figli',
    )
    child_count = fields.Integer(
        string='N. Figli', compute='_compute_child_count')

    complete_name = fields.Char(
        string='Nome Completo',
        compute='_compute_complete_name',
        recursive=True,
        store=True,
        help="Percorso gerarchico completo dell'elemento.",
    )

    hierarchy_code = fields.Char(
        string='Codice Gerarchico',
        copy=False,
        index=True,
        tracking=True,
        help="Codice di business usato per la gerarchia (es. 2000, 2010, 2020). "
             "Serve all'import e per ricostruire padri/figli.",
    )
    unique_code = fields.Char(
        string='Codice Univoco',
        copy=False,
        readonly=True,
        index=True,
        help="Codice univoco generato automaticamente.",
    )
    progressive_code = fields.Char(
        string='Numero Progressivo',
        compute='_compute_progressive_code',
        recursive=True,
        store=True,
        index=True,
        help="Identificativo gerarchico che unisce livello, catena dei padri e ID "
             "univoco per individuare l'asset e la sua posizione.",
    )

    qr_code_value = fields.Char(
        string='URL QR / Valore', compute='_compute_qr_code', store=True)
    qr_code = fields.Binary(
        string='QR Code PNG', compute='_compute_qr_code', store=True, attachment=True)
    qr_code_svg = fields.Text(
        string='QR Code SVG',
        compute='_compute_qr_code',
        store=True,
        help="SVG con QR (link a nuova richiesta lavoro), nome univoco e descrizione asset.",
    )
    qr_code_svg_data = fields.Char(
        string='QR SVG data URI',
        compute='_compute_qr_code',
        store=True,
    )
    qr_display_name = fields.Char(
        string='Etichetta QR (nome univoco)',
        compute='_compute_qr_code',
        store=True,
    )
    # Etichetta stampabile (generata dal wizard massivo)
    label_qr_image = fields.Binary(string='Etichetta QR', attachment=True)
    label_width_mm = fields.Float(string='Largh. etichetta mm')
    label_height_mm = fields.Float(string='Alt. etichetta mm')
    label_margin_mm = fields.Float(string='Margini etichetta mm')
    label_print_position = fields.Char(string='Posizione stampa etichetta')
    label_content_mode = fields.Char(string='Modo contenuto etichetta')
    label_icon_name = fields.Char(string='Icona etichetta')

    document_ids = fields.One2many(
        comodel_name='equipment.document',
        inverse_name='equipment_id',
        string='Documentazione',
    )
    document_count = fields.Integer(
        string='N. documenti',
        compute='_compute_document_count',
    )

    # Livello 6 Ricambio → prodotto nativo Stock / Warehouse
    product_id = fields.Many2one(
        comodel_name='product.product',
        string='Prodotto Stock (Ricambio)',
        domain="['|', ('is_storable', '=', True), ('type', '=', 'product')]",
        help="Variante prodotto Odoo gestita a magazzino (Track Inventory / is_storable). "
             "Obbligatorio per livello 6 - Ricambio / Parte.",
        index=True,
    )
    product_default_code = fields.Char(
        related='product_id.default_code',
        string='Rif. prodotto',
        readonly=True,
    )
    product_uom_id = fields.Many2one(
        related='product_id.uom_id',
        string='UdM',
        readonly=True,
    )
    qty_available = fields.Float(
        related='product_id.qty_available',
        string='Giacenza (On Hand)',
        readonly=True,
        digits='Product Unit of Measure',
    )
    virtual_available = fields.Float(
        related='product_id.virtual_available',
        string='Prevista (Forecast)',
        readonly=True,
        digits='Product Unit of Measure',
    )
    free_qty = fields.Float(
        related='product_id.free_qty',
        string='Libera',
        readonly=True,
        digits='Product Unit of Measure',
    )
    standard_price = fields.Float(
        related='product_id.standard_price',
        string='Costo',
        readonly=True,
    )
    warehouse_id = fields.Many2one(
        comodel_name='stock.warehouse',
        string='Magazzino',
        check_company=True,
        help="Magazzino di riferimento per questo ricambio (ubicazione stock).",
    )
    location_id = fields.Many2one(
        comodel_name='stock.location',
        string='Ubicazione stock',
        domain="[('usage', '=', 'internal')]",
        check_company=True,
        help="Ubicazione interna da cui prelevare il ricambio (nativo stock.location).",
    )
    qty_in_location = fields.Float(
        string='Giacenza in ubicazione',
        compute='_compute_qty_in_location',
        digits='Product Unit of Measure',
    )

    # Scheda macchina: parti / ricambi presenti a magazzino
    part_line_ids = fields.One2many(
        comodel_name='equipment.part.line',
        inverse_name='equipment_id',
        string='Parti / Ricambi',
    )
    part_count = fields.Integer(
        string='N. Parti', compute='_compute_part_count')

    # Integrazione con maintenance_stock_maudal_v4 (scheda + scarichi)
    hierarchy_spare_part_count = fields.Integer(
        string='Ricambi usati (albero)',
        compute='_compute_hierarchy_spare_stats',
    )
    hierarchy_spare_qty = fields.Float(
        string='Qta\' ricambi usati (albero)',
        compute='_compute_hierarchy_spare_stats',
        digits=(16, 2),
    )

    default_structure_generated = fields.Boolean(
        string='Struttura default generata',
        copy=False,
        help="True se i figli di default della categoria sono gia' stati creati.",
    )
    default_structure_skipped = fields.Boolean(
        string='Generazione default saltata',
        copy=False,
    )
    default_child_template_count = fields.Integer(
        related='category_id.default_child_count',
        string='Figli previsti dalla categoria',
    )

    _sql_constraints = [
        ('unique_code_uniq', 'unique(unique_code)',
         'Il codice univoco deve essere unico!'),
        ('hierarchy_code_uniq', 'unique(hierarchy_code)',
         'Il codice gerarchico deve essere unico!'),
    ]

    # ------------------------------------------------------------------
    # Compute
    # ------------------------------------------------------------------
    @api.depends('name', 'parent_id.complete_name')
    def _compute_complete_name(self):
        for rec in self:
            if rec.parent_id and rec.parent_id.complete_name:
                rec.complete_name = '%s / %s' % (
                    rec.parent_id.complete_name, rec.name or '')
            else:
                rec.complete_name = rec.name or ''

    @api.depends('child_ids')
    def _compute_child_count(self):
        for rec in self:
            rec.child_count = len(rec.child_ids)

    @api.depends(
        'category_id', 'category_id.wbs_card_color', 'hierarchy_level',
    )
    def _compute_hierarchy_card_color(self):
        from .wbs_card_palette import DEFAULT_LEVEL_CARD_COLORS
        for rec in self:
            color = (rec.category_id.wbs_card_color or '').strip() if rec.category_id else ''
            if not color:
                color = DEFAULT_LEVEL_CARD_COLORS.get(
                    rec.hierarchy_level or '3', '#27ae60',
                )
            rec.hierarchy_card_color = color

    @api.depends('part_line_ids')
    def _compute_part_count(self):
        for rec in self:
            rec.part_count = len(rec.part_line_ids)

    @api.depends('document_ids')
    def _compute_document_count(self):
        for rec in self:
            rec.document_count = len(rec.document_ids)

    def action_view_documents(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Documentazione'),
            'res_model': 'equipment.document',
            'view_mode': 'list,form',
            'views': [(False, 'list'), (False, 'form')],
            'domain': [('equipment_id', '=', self.id)],
            'context': {'default_equipment_id': self.id},
        }

    def action_create_maintenance_request(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Richiesta lavoro'),
            'res_model': 'maintenance.request',
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'current',
            'context': {
                'default_equipment_id': self.id,
                'default_name': _('Intervento su %s') % (
                    self.unique_code or self.name or ''
                ),
                'default_maintenance_type': 'corrective',
                'default_work_type': 'corrective',
                'default_work_state': 'new',
                'default_description': self.note or False,
            },
        }

    def action_open_asset_quick_menu(self):
        """Menu rapido da planimetria: Documentazione / Richiesta lavoro."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.display_name,
            'res_model': 'equipment.asset.quick.wizard',
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'new',
            'context': {'default_equipment_id': self.id},
        }

    @api.depends('product_id', 'location_id')
    def _compute_qty_in_location(self):
        Quant = self.env['stock.quant']
        for rec in self:
            if not rec.product_id or not rec.location_id:
                rec.qty_in_location = 0.0
                continue
            quants = Quant.search([
                ('product_id', '=', rec.product_id.id),
                ('location_id', '=', rec.location_id.id),
            ])
            rec.qty_in_location = sum(
                (q.quantity - q.reserved_quantity) for q in quants
            )

    @api.model
    def _stockable_product_domain(self):
        from .stock_product_utils import stockable_product_domain
        return stockable_product_domain()

    @api.onchange('warehouse_id')
    def _onchange_warehouse_id_stock(self):
        if self.warehouse_id and self.warehouse_id.lot_stock_id:
            self.location_id = self.warehouse_id.lot_stock_id

    @api.onchange('hierarchy_level')
    def _onchange_hierarchy_level_stock(self):
        if self.hierarchy_level != '6':
            return
        if not self.warehouse_id:
            wh = self.env['stock.warehouse'].search(
                [('company_id', '=', self.company_id.id or self.env.company.id)],
                limit=1,
            )
            if wh:
                self.warehouse_id = wh
                self.location_id = wh.lot_stock_id

    def _ensure_ricambio_stock_product(self):
        """Per L6: crea/collega un prodotto stoccabile nativo Stock se manca."""
        from .stock_product_utils import prepare_storable_product_vals
        Product = self.env['product.product']
        for rec in self.filtered(lambda r: r.hierarchy_level == '6'):
            if rec.product_id:
                # Assicura che sia tracciato a magazzino
                tmpl = rec.product_id.product_tmpl_id
                vals = {}
                if 'is_storable' in tmpl._fields and not tmpl.is_storable:
                    vals['is_storable'] = True
                    if 'type' in tmpl._fields and tmpl.type != 'consu':
                        vals['type'] = 'consu'
                elif 'type' in tmpl._fields and tmpl.type not in ('product', 'consu'):
                    vals['type'] = 'product'
                if vals:
                    tmpl.write(vals)
                continue
            code = rec.unique_code or rec.hierarchy_code or False
            existing = False
            if code:
                existing = Product.search([('default_code', '=', code)], limit=1)
            if existing:
                rec.product_id = existing.id
                continue
            rec.product_id = Product.create(
                prepare_storable_product_vals(
                    self.env,
                    rec.name or _('Ricambio'),
                    default_code=code,
                    company_id=rec.company_id.id if rec.company_id else False,
                )
            ).id
            if not rec.warehouse_id:
                wh = self.env['stock.warehouse'].search(
                    [('company_id', '=', rec.company_id.id or self.env.company.id)],
                    limit=1,
                )
                if wh:
                    rec.warehouse_id = wh.id
                    rec.location_id = wh.lot_stock_id.id

    def action_open_stock_product(self):
        self.ensure_one()
        if not self.product_id:
            self._ensure_ricambio_stock_product()
        if not self.product_id:
            return False
        return {
            'type': 'ir.actions.act_window',
            'name': _('Prodotto stock'),
            'res_model': 'product.product',
            'res_id': self.product_id.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'current',
        }

    def action_view_stock_quants(self):
        self.ensure_one()
        if not self.product_id:
            self._ensure_ricambio_stock_product()
        if not self.product_id:
            return False
        try:
            action = self.env['ir.actions.act_window']._for_xml_id(
                'stock.product_open_quants'
            )
        except ValueError:
            action = {
                'type': 'ir.actions.act_window',
                'name': _('Giacenze'),
                'res_model': 'stock.quant',
                'view_mode': 'list,form',
                'views': [(False, 'list'), (False, 'form')],
            }
        action['domain'] = [('product_id', '=', self.product_id.id)]
        action['context'] = {
            'default_product_id': self.product_id.id,
            'search_default_internal_loc': 1,
        }
        return action

    def action_view_stock_moves(self):
        self.ensure_one()
        if not self.product_id:
            return False
        return {
            'type': 'ir.actions.act_window',
            'name': _('Movimenti stock'),
            'res_model': 'stock.move.line',
            'view_mode': 'list,form',
            'views': [(False, 'list'), (False, 'form')],
            'domain': [('product_id', '=', self.product_id.id)],
            'context': {'default_product_id': self.product_id.id},
        }

    def _get_hierarchy_equipment(self):
        """Restituisce se stesso + discendenti (parent_store / child_of)."""
        self.ensure_one()
        return self.search([('id', 'child_of', self.id)])

    @api.depends(
        'spare_part_ids',
        'spare_part_ids.state',
        'spare_part_ids.quantity',
        'child_ids',
        'child_ids.spare_part_ids',
    )
    def _compute_hierarchy_spare_stats(self):
        Spare = self.env['maintenance.spare.part']
        for rec in self:
            equip_ids = rec._get_hierarchy_equipment().ids
            spares = Spare.search([
                ('equipment_id', 'in', equip_ids),
                ('state', '=', 'done'),
            ])
            rec.hierarchy_spare_part_count = len(spares)
            rec.hierarchy_spare_qty = sum(spares.mapped('quantity'))

    @api.depends('hierarchy_level', 'unique_code', 'parent_id.progressive_code')
    def _compute_progressive_code(self):
        for rec in self:
            leaf = rec.unique_code or (str(rec.id) if isinstance(rec.id, int) else 'TMP')
            node = 'L%s.%s' % (rec.hierarchy_level or '0', leaf)
            if rec.parent_id and rec.parent_id.progressive_code:
                rec.progressive_code = '%s/%s' % (
                    rec.parent_id.progressive_code, node)
            else:
                rec.progressive_code = node

    @api.depends('unique_code', 'progressive_code', 'name', 'note', 'hierarchy_code')
    def _compute_qr_code(self):
        for rec in self:
            label = rec._get_qr_unique_label()
            rec.qr_display_name = label
            url = rec._get_maintenance_request_qr_url()
            rec.qr_code_value = url or ''
            if url:
                try:
                    barcode = self.env['ir.actions.report'].barcode(
                        'QR', url, width=256, height=256, humanreadable=0)
                    rec.qr_code = base64.b64encode(barcode)
                except Exception as err:  # noqa: BLE001
                    _logger.warning(
                        "Generazione QR PNG fallita per equipment %s: %s",
                        rec.id, err)
                    rec.qr_code = False
                try:
                    svg = rec._generate_qr_svg_document(url, label)
                    rec.qr_code_svg = svg
                    rec.qr_code_svg_data = 'data:image/svg+xml;base64,%s' % (
                        base64.b64encode(svg.encode('utf-8')).decode('ascii')
                    )
                except Exception as err:  # noqa: BLE001
                    _logger.warning(
                        "Generazione QR SVG fallita per equipment %s: %s",
                        rec.id, err)
                    rec.qr_code_svg = False
                    rec.qr_code_svg_data = False
            else:
                rec.qr_code = False
                rec.qr_code_svg = False
                rec.qr_code_svg_data = False

    def _get_qr_unique_label(self):
        """Nome univoco asset + descrizione breve per etichetta QR."""
        self.ensure_one()
        code = self.unique_code or self.hierarchy_code or self.progressive_code or ''
        name = (self.name or '').strip()
        if code and name and code not in name:
            title = '%s — %s' % (code, name)
        else:
            title = name or code or (str(self.id) if isinstance(self.id, int) else '')
        note = self._qr_plain_description()
        if note:
            return '%s | %s' % (title, note[:120])
        return title

    def _qr_plain_description(self):
        self.ensure_one()
        raw = self.note or ''
        if isinstance(raw, dict):
            # translated jsonb-ish fallback
            raw = raw.get(self.env.lang) or raw.get('en_US') or next(iter(raw.values()), '')
        text = re.sub(r'<[^>]+>', ' ', str(raw))
        text = re.sub(r'\s+', ' ', text).strip()
        return text

    def _get_maintenance_request_qr_url(self):
        """Link che apre una nuova richiesta di lavoro sull'asset."""
        self.ensure_one()
        if not self.id or not isinstance(self.id, int):
            return ''
        base = self.get_base_url().rstrip('/')
        if self.unique_code:
            # preferisci codice univoco (stabile tra ambienti)
            from urllib.parse import quote
            return '%s/maudal/qr/code/%s' % (base, quote(str(self.unique_code), safe=''))
        return '%s/maudal/qr/id/%s' % (base, self.id)

    def _generate_qr_svg_document(self, url, label):
        """SVG completo: QR + nome univoco + descrizione."""
        self.ensure_one()
        import qrcode
        import qrcode.image.svg

        factory = qrcode.image.svg.SvgPathImage
        qr = qrcode.QRCode(version=None, error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=8, border=2)
        qr.add_data(url)
        qr.make(fit=True)
        img = qr.make_image(image_factory=factory)
        buf = io.BytesIO()
        img.save(buf)
        qr_svg = buf.getvalue().decode('utf-8')

        # Estrai path/content interno
        inner = qr_svg
        # rimuovi xml declaration e svg wrapper esterno se presenti
        inner = re.sub(r'<\?xml[^>]*\?>', '', inner)
        viewbox = '0 0 37 37'
        vb_m = re.search(r'viewBox="([^"]+)"', qr_svg)
        if vb_m:
            viewbox = vb_m.group(1)
        # body paths
        paths = re.findall(r'<path[^>]*/>', qr_svg)
        path_xml = ''.join(paths) if paths else re.sub(
            r'</?svg[^>]*>', '', qr_svg
        ).strip()

        code = self.unique_code or self.hierarchy_code or ''
        name = (self.name or '')[:80]
        desc = html.escape(self._qr_plain_description()[:160])
        url_esc = html.escape(url)
        if code and name and code not in name:
            title_line = '%s — %s' % (code, name)
        else:
            title_line = name or code
        title_esc = html.escape(title_line[:48])
        label_esc = html.escape((label or '')[:55])

        # Canvas: QR a sinistra, testo a destra (o sotto se stretto)
        qr_size = 180
        width = 420
        height = 220
        svg = f'''<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
  <rect width="100%" height="100%" fill="#ffffff"/>
  <a href="{url_esc}" target="_blank">
    <svg x="12" y="20" width="{qr_size}" height="{qr_size}" viewBox="{viewbox}">
      {path_xml}
    </svg>
  </a>
  <text x="210" y="40" font-family="DejaVu Sans, Arial, sans-serif" font-size="14" font-weight="bold" fill="#0b3d2e">{title_esc}</text>
  <text x="210" y="62" font-family="DejaVu Sans, Arial, sans-serif" font-size="11" fill="#145a32">{label_esc}</text>
  <foreignObject x="210" y="78" width="195" height="110">
    <div xmlns="http://www.w3.org/1999/xhtml" style="font-family:DejaVu Sans,Arial,sans-serif;font-size:11px;color:#333;line-height:1.35;">
      <div style="font-weight:600;margin-bottom:4px;">Descrizione</div>
      <div>{desc or '—'}</div>
      <div style="margin-top:8px;font-size:9px;color:#666;">Scansiona: apre richiesta lavoro</div>
    </div>
  </foreignObject>
</svg>'''
        return svg

    def action_download_qr_svg(self):
        self.ensure_one()
        if not self.qr_code_svg:
            self._compute_qr_code()
        if not self.qr_code_svg:
            raise ValidationError(_('Impossibile generare il QR SVG per questo asset.'))
        filename = 'QR_%s.svg' % (
            re.sub(r'[^\w.\-]+', '_', self.unique_code or self.name or str(self.id))
        )
        data = base64.b64encode(self.qr_code_svg.encode('utf-8'))
        attachment = self.env['ir.attachment'].create({
            'name': filename,
            'type': 'binary',
            'datas': data,
            'mimetype': 'image/svg+xml',
            'res_model': self._name,
            'res_id': self.id,
        })
        return {
            'type': 'ir.actions.act_url',
            'url': '/web/content/%s?download=true' % attachment.id,
            'target': 'self',
        }

    def action_open_qr_request_url(self):
        self.ensure_one()
        url = self._get_maintenance_request_qr_url()
        return {
            'type': 'ir.actions.act_url',
            'url': url,
            'target': 'new',
        }

    @api.onchange('parent_id')
    def _onchange_parent_id(self):
        # Categorie strutturali (Azienda/Stabilimento/Area) tengono il livello fisso
        # (es. Area L2 sotto Azienda L0). Altrimenti sempre padre + 1 fino a L6.
        structural = self.category_id and self.category_id.name in (
            'Azienda', 'Stabilimento', 'Area', 'Capannone',
        )
        if structural and self.category_id.hierarchy_level:
            self.hierarchy_level = self.category_id.hierarchy_level
            return
        if self.parent_id and self.parent_id.hierarchy_level:
            self.hierarchy_level = self.parent_id._next_child_hierarchy_level()

    @api.onchange('category_id')
    def _onchange_category_id_hierarchy(self):
        if self.category_id and self.category_id.hierarchy_level:
            self.hierarchy_level = self.category_id.hierarchy_level
        if self.category_id:
            if self.category_id.wbs_icon:
                self.wbs_icon = self.category_id.wbs_icon
                self.wbs_icon_name = self.category_id.wbs_icon_name
            else:
                self.action_assign_wbs_icon()

    @api.constrains('parent_id')
    def _check_hierarchy_recursion(self):
        has_cycle = getattr(self, '_has_cycle', None)
        if callable(has_cycle):
            if self._has_cycle():
                raise ValidationError(
                    _("Non puoi creare gerarchie ricorsive di asset."))
        elif not self._check_recursion():
            raise ValidationError(
                _("Non puoi creare gerarchie ricorsive di asset."))

    def action_assign_wbs_icon(self):
        from .wbs_icons import load_icon_b64, resolve_icon_name
        for rec in self:
            if rec.category_id and rec.category_id.wbs_icon:
                rec.wbs_icon = rec.category_id.wbs_icon
                rec.wbs_icon_name = rec.category_id.wbs_icon_name
                continue
            icon_name = rec.wbs_icon_name or resolve_icon_name(
                rec.name, rec.hierarchy_level,
            )
            data = load_icon_b64(icon_name)
            if data:
                rec.write({
                    'wbs_icon_name': icon_name,
                    'wbs_icon': data,
                })
        return True

    @api.model_create_multi
    def create(self, vals_list):
        seq = self.env['ir.sequence']
        from .wbs_icons import resolve_icon_name
        for vals in vals_list:
            if not vals.get('unique_code') or vals.get('unique_code') == _('Nuovo'):
                vals['unique_code'] = (
                    seq.next_by_code('maintenance.equipment.hierarchy')
                    or _('Nuovo')
                )
            if not vals.get('wbs_icon') and not vals.get('wbs_icon_name'):
                vals['wbs_icon_name'] = resolve_icon_name(
                    vals.get('name'), vals.get('hierarchy_level'),
                )
        records = super().create(vals_list)
        records._compute_progressive_code()
        records._compute_qr_code()
        records.filtered(lambda r: not r.wbs_icon).action_assign_wbs_icon()
        records.filtered(lambda r: r.hierarchy_level == '6')._ensure_ricambio_stock_product()
        # I figli dalla categoria NON si creano piu' in automatico:
        # dopo il salvataggio il client apre il wizard di selezione.
        return records

    def write(self, vals):
        res = super().write(vals)
        if vals.get('hierarchy_level') == '6' or (
            'name' in vals and any(r.hierarchy_level == '6' for r in self)
        ) or 'product_id' in vals:
            self.filtered(lambda r: r.hierarchy_level == '6')._ensure_ricambio_stock_product()
        return res

    def action_ask_generate_default_children(self):
        """Apri il wizard di selezione se la categoria ha una struttura di default."""
        self.ensure_one()
        if self.env.context.get('skip_generate_children_wizard'):
            return False
        if self.default_structure_generated or self.default_structure_skipped:
            return False
        if not self.category_id or not self.category_id.default_child_ids:
            return False
        wizard = self.env['equipment.generate.children.wizard'].create({
            'equipment_id': self.id,
        })
        wizard._prepare_preview()
        if not wizard.line_ids:
            return False
        return {
            'type': 'ir.actions.act_window',
            'name': _('Seleziona organi da generare'),
            'res_model': 'equipment.generate.children.wizard',
            'res_id': wizard.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'new',
        }

    def action_open_generate_children_wizard(self):
        """Apre il wizard anche se in precedenza si e' scelto No / gia' generato."""
        self.ensure_one()
        if not self.category_id or not self.category_id.default_child_ids:
            return False
        wizard = self.env['equipment.generate.children.wizard'].create({
            'equipment_id': self.id,
        })
        wizard._prepare_preview()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Seleziona organi da generare'),
            'res_model': 'equipment.generate.children.wizard',
            'res_id': wizard.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'new',
        }

    def action_generate_default_children(self, allowed_template_ids=None):
        """Crea ricorsivamente i figli previsti dalla categoria (opz. filtrati)."""
        self.ensure_one()
        created = self.with_context(
            skip_generate_children_wizard=True,
        )._generate_default_children_from_category(
            allowed_template_ids=allowed_template_ids,
        )
        self.default_structure_generated = True
        self.default_structure_skipped = False
        return created

    def _next_child_hierarchy_level(self):
        """Livello del figlio diretto = livello padre + 1 (max L6 Ricambio)."""
        self.ensure_one()
        try:
            parent_lvl = int(self.hierarchy_level or '0')
        except (TypeError, ValueError):
            parent_lvl = 0
        return str(min(parent_lvl + 1, MAX_HIERARCHY_LEVEL))

    def get_default_structure_generation_info(self):
        """Info per notifica UI dopo il salvataggio."""
        self.ensure_one()
        if not self.default_structure_generated:
            return {'created_count': 0, 'category_name': False}
        children = self.search([('id', 'child_of', self.id), ('id', '!=', self.id)])
        return {
            'created_count': len(children),
            'category_name': self.category_id.display_name if self.category_id else False,
        }

    def _generate_default_children_from_category(self, visited=None, allowed_template_ids=None):
        self.ensure_one()
        visited = set(visited or [])
        category = self.category_id
        if not category or not category.default_child_ids:
            return self.env['maintenance.equipment']
        if category.id in visited:
            return self.env['maintenance.equipment']
        path_visited = visited | {category.id}
        created = self.env['maintenance.equipment']
        # Sempre livello immediatamente sotto il padre (non il livello assoluto del template)
        child_level = self._next_child_hierarchy_level()
        templates = category.default_child_ids.sorted(lambda t: (t.sequence, t.id))
        for index, tmpl in enumerate(templates, start=1):
            if allowed_template_ids is not None and tmpl.id not in allowed_template_ids:
                continue
            existing = self.child_ids.filtered(lambda c, n=tmpl.name: c.name == n)[:1]
            if existing:
                child = existing
                # Allinea livello se errato (es. template assoluto non coerente col padre)
                if child.hierarchy_level != child_level:
                    child.with_context(skip_generate_children_wizard=True).write({
                        'hierarchy_level': child_level,
                    })
                created |= child
            else:
                vals = {
                    'name': tmpl.name,
                    'parent_id': self.id,
                    'category_id': tmpl.child_category_id.id,
                    'hierarchy_level': child_level,
                    'company_id': self.company_id.id if self.company_id else False,
                    'maintenance_team_id': (
                        self.maintenance_team_id.id if self.maintenance_team_id else False
                    ),
                    'hierarchy_code': self._next_child_hierarchy_code(index, tmpl),
                }
                if tmpl.product_id and child_level == '6':
                    vals['product_id'] = tmpl.product_id.id
                child = self.with_context(
                    skip_generate_children_wizard=True,
                ).create(vals)
                created |= child
            # L6 Ricambio: eredita prodotto / stock-warehouse
            if child.hierarchy_level == '6':
                child._ensure_ricambio_stock_product()
            if tmpl.child_category_id and tmpl.child_category_id.default_child_ids:
                created |= child._generate_default_children_from_category(
                    path_visited,
                    allowed_template_ids=allowed_template_ids,
                )
        return created

    def action_open_delete_children_wizard(self):
        """Apre wizard per eliminare tutti i figli e sotto-figli."""
        self.ensure_one()
        descendants = self.search([
            ('id', 'child_of', self.id),
            ('id', '!=', self.id),
        ])
        if not descendants:
            raise ValidationError(_('Questa attrezzatura non ha figli da eliminare.'))
        wizard = self.env['equipment.delete.children.wizard'].create({
            'equipment_id': self.id,
        })
        return {
            'type': 'ir.actions.act_window',
            'name': _('Elimina figli e sotto-figli'),
            'res_model': 'equipment.delete.children.wizard',
            'res_id': wizard.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'new',
        }

    def _next_child_hierarchy_code(self, index, template):
        """Deriva un codice gerarchico figlio univoco."""
        suffix = (template.code_suffix or '').strip()
        parent_code = (self.hierarchy_code or '').strip()
        candidate = False
        if suffix:
            if parent_code and parent_code.isdigit() and suffix.isdigit():
                candidate = str(int(parent_code) + int(suffix))
            else:
                candidate = '%s%s' % (parent_code, suffix)
        elif parent_code and parent_code.isdigit():
            step = 10 if int(self.hierarchy_level or '3') <= 3 else 1
            candidate = str(int(parent_code) + index * step)
        if not candidate:
            return False
        return self._ensure_unique_hierarchy_code(candidate)

    def _ensure_unique_hierarchy_code(self, code):
        Equipment = self.env['maintenance.equipment']
        base = code
        n = 1
        while Equipment.search_count([('hierarchy_code', '=', code)]):
            n += 1
            code = '%s-%s' % (base, n)
        return code

    def get_parts_timeline_data(self, scale='linear', include_children=True, product_id=False):
        """
        Dati per la timeline grafica degli utilizzi ricambi.

        :param scale: 'linear' | 'logarithmic'
        :param include_children: include organo/ricambi figli nella gerarchia
        :param product_id: filtra un prodotto specifico
        :return: dict serializzabile JSON
        """
        self.ensure_one()
        Spare = self.env['maintenance.spare.part']

        equipments = self._get_hierarchy_equipment() if include_children else self
        domain = [
            ('equipment_id', 'in', equipments.ids),
            ('state', 'in', ('done', 'confirmed')),
        ]
        if product_id:
            domain.append(('product_id', '=', int(product_id)))

        spares = Spare.search(domain, order='date_done asc, date_planned asc, id asc')
        events = []
        for spare in spares:
            event_date = spare.date_done or spare.date_planned or spare.create_date
            if not event_date:
                continue
            dt = fields.Datetime.to_datetime(event_date)
            events.append({
                'id': spare.id,
                'date': fields.Datetime.to_string(dt),
                'timestamp': dt.timestamp(),
                'product_id': spare.product_id.id,
                'product_name': spare.product_id.display_name,
                'product_code': spare.product_id.default_code or '',
                'quantity': spare.quantity,
                'uom': spare.product_uom_id.display_name if spare.product_uom_id else '',
                'state': spare.state,
                'equipment_id': spare.equipment_id.id,
                'equipment_name': spare.equipment_id.display_name,
                'hierarchy_code': spare.equipment_id.hierarchy_code or '',
                'request_id': spare.request_id.id,
                'request_name': spare.request_id.display_name,
                'note': spare.note or '',
            })

        events.sort(key=lambda e: e['timestamp'])
        timestamps = [e['timestamp'] for e in events]
        t_min = min(timestamps) if timestamps else 0.0
        t_max = max(timestamps) if timestamps else 1.0
        if t_max <= t_min:
            t_max = t_min + 1.0

        def _position(ts):
            if scale == 'logarithmic':
                denom = math.log1p(t_max - t_min)
                if denom <= 0:
                    return 0.0
                return math.log1p(max(ts - t_min, 0.0)) / denom
            return (ts - t_min) / (t_max - t_min)

        for ev in events:
            ev['position'] = round(_position(ev['timestamp']), 6)

        lanes_map = {}
        for ev in events:
            pid = ev['product_id']
            if pid not in lanes_map:
                lanes_map[pid] = {
                    'product_id': pid,
                    'product_name': ev['product_name'],
                    'product_code': ev['product_code'],
                    'event_ids': [],
                    'total_qty': 0.0,
                }
            lanes_map[pid]['event_ids'].append(ev['id'])
            lanes_map[pid]['total_qty'] += ev['quantity'] or 0.0

        return {
            'equipment': {
                'id': self.id,
                'name': self.display_name,
                'hierarchy_code': self.hierarchy_code or '',
                'complete_name': self.complete_name or self.name,
            },
            'scale': scale,
            'include_children': bool(include_children),
            't_min': t_min,
            't_max': t_max,
            'events': events,
            'lanes': list(lanes_map.values()),
            'message': False if events else _('Nessun utilizzo ricambi da mostrare.'),
        }

    def action_open_parts_timeline(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.client',
            'tag': 'maudal_maintenance_industry_parts_timeline',
            'name': _('Timeline Ricambi — %s') % (self.display_name,),
            'params': {
                'equipment_id': self.id,
            },
            'target': 'current',
        }

    def action_view_hierarchy_spare_parts(self):
        """Storico ricambi su questo nodo e sui discendenti."""
        self.ensure_one()
        Spare = self.env.get('maintenance.spare.part')
        if Spare is None:
            return False
        equip_ids = self._get_hierarchy_equipment().ids
        return {
            'type': 'ir.actions.act_window',
            'name': _('Ricambi usati — %s') % (self.display_name,),
            'res_model': 'maintenance.spare.part',
            'view_mode': 'list,form',
            'domain': [('equipment_id', 'in', equip_ids)],
            'context': {
                'default_equipment_id': self.id,
            },
        }

    def action_sync_parts_from_spares(self):
        """
        Aggiunge alla scheda macchina i prodotti gia' usati in manutenzione
        che non sono ancora elencati come parti.
        """
        self.ensure_one()
        Spare = self.env.get('maintenance.spare.part')
        if Spare is None:
            return False
        used_products = Spare.search([
            ('equipment_id', '=', self.id),
            ('state', '=', 'done'),
        ]).mapped('product_id')
        existing = self.part_line_ids.mapped('product_id')
        to_add = used_products - existing
        PartLine = self.env['equipment.part.line']
        for product in to_add:
            PartLine.create({
                'equipment_id': self.id,
                'product_id': product.id,
                'name': product.display_name,
                'quantity': 1.0,
            })
        return True

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    @api.model
    def _get_view_fields(self, view_type, models):
        """La vista hierarchy di Odoo 19 riceve solo i campi usati nell'arch.
        parent_id/child_ids devono esserci anche se sono solo attributi XML.
        """
        models = super()._get_view_fields(view_type, models)
        if view_type == 'hierarchy':
            model_fields = models.setdefault(self._name, set())
            if not isinstance(model_fields, set):
                model_fields = set(model_fields)
                models[self._name] = model_fields
            model_fields.update({'parent_id', 'child_ids'})
        return models

    def action_view_children(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Figli di %s') % (self.name or ''),
            'res_model': 'maintenance.equipment',
            'view_mode': 'hierarchy,list,form',
            'domain': [('parent_id', '=', self.id)],
            'context': {
                'default_parent_id': self.id,
                'default_hierarchy_level': str(min(int(self.hierarchy_level or '0') + 1, MAX_HIERARCHY_LEVEL)),
            },
        }

    def action_view_parts(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Parti di %s') % (self.name or ''),
            'res_model': 'equipment.part.line',
            'view_mode': 'list,form',
            'domain': [('equipment_id', '=', self.id)],
            'context': {'default_equipment_id': self.id},
        }
