# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError

from .wbs_card_palette import WBS_CARD_PALETTE

HIERARCHY_LEVELS = [
    ('0', 'Livello 0 - Azienda'),
    ('1', 'Livello 1 - Stabilimento'),
    ('2', 'Livello 2 - Area'),
    ('3', 'Livello 3 - Asset / Macchinario'),
    ('4', 'Livello 4 - Organo'),
    ('5', 'Livello 5 - Particolare'),
    ('6', 'Livello 6 - Ricambio / Parte'),
]

MAX_HIERARCHY_LEVEL = 6

# Figli di default per ogni Area (ex Capannone): facility comuni
AREA_DEFAULT_CHILDREN = [
    {'name': 'Uffici', 'level': '3', 'category': 'Uffici', 'icon': 'uffici'},
    {'name': 'Servizi Igienici', 'level': '3', 'category': 'Servizi Igienici', 'icon': 'servizi_igienici'},
    {'name': 'Antincendio', 'level': '3', 'category': 'Antincendio', 'icon': 'antincendio'},
    {'name': 'Scaffalature', 'level': '3', 'category': 'Scaffalature', 'icon': 'scaffalature'},
    {'name': 'Aree Verdi', 'level': '3', 'category': 'Aree Verdi', 'icon': 'aree_verdi'},
    {'name': 'Pavimentazione Esterna', 'level': '3', 'category': 'Pavimentazione Esterna', 'icon': 'pavimentazione'},
    {'name': 'Sala Server', 'level': '3', 'category': 'Sala Server', 'icon': 'sala_server'},
    {'name': 'Impianti', 'level': '3', 'category': 'Impianti', 'icon': 'impianti'},
]

# Alias retrocompatibile
CAPANNONE_DEFAULT_CHILDREN = AREA_DEFAULT_CHILDREN

# Categorie strutturali con livello gia' assegnato
STRUCTURAL_CATEGORIES = [
    {'name': 'Azienda', 'hierarchy_level': '0', 'icon': 'azienda'},
    {'name': 'Stabilimento', 'hierarchy_level': '1', 'icon': 'stabilimento'},
    {'name': 'Area', 'hierarchy_level': '2', 'icon': 'capannone'},
]


class MaintenanceEquipmentCategory(models.Model):
    _inherit = 'maintenance.equipment.category'

    hierarchy_level = fields.Selection(
        selection=HIERARCHY_LEVELS,
        string='Livello Gerarchico Predefinito',
        default='3',
        help="Livello proposto alle attrezzature di questa categoria.",
    )
    wbs_icon = fields.Binary(
        string='Icona WBS',
        attachment=True,
        help="Icona rappresentativa (file in icons/ del modulo).",
    )
    wbs_icon_name = fields.Char(
        string='Nome file icona',
        help="Nome file in maudal_maintenance_industry/icons/ (senza estensione).",
    )
    wbs_card_color = fields.Char(
        string='Colore scheda gerarchia',
        default='#27ae60',
        help="Colore applicato alle card nella vista gerarchica per questa categoria.",
    )
    wbs_card_palette = fields.Selection(
        selection='_selection_wbs_card_palette',
        string='Tavolozza colori',
        help="Scegli una sfumatura dalla tavolozza; aggiorna il colore scheda.",
    )
    default_child_ids = fields.One2many(
        comodel_name='equipment.category.default.child',
        inverse_name='parent_category_id',
        string='Figli di default',
        copy=True,
    )
    default_child_count = fields.Integer(
        string='N. Figli default',
        compute='_compute_default_child_count',
        store=True,
    )
    default_structure_preview = fields.Html(
        string='Anteprima struttura',
        compute='_compute_default_structure_preview',
        sanitize=False,
    )

    @api.depends('default_child_ids')
    def _compute_default_child_count(self):
        for rec in self:
            rec.default_child_count = len(rec.default_child_ids)

    @api.model
    def _selection_wbs_card_palette(self):
        return list(WBS_CARD_PALETTE)

    @api.onchange('wbs_card_palette')
    def _onchange_wbs_card_palette(self):
        if self.wbs_card_palette:
            self.wbs_card_color = self.wbs_card_palette

    @api.onchange('wbs_card_color')
    def _onchange_wbs_card_color(self):
        color = (self.wbs_card_color or '').strip().lower()
        if color and not color.startswith('#'):
            color = '#' + color
            self.wbs_card_color = color
        palette_codes = {c for c, _l in WBS_CARD_PALETTE}
        if color in palette_codes:
            self.wbs_card_palette = color
        else:
            self.wbs_card_palette = False

    def action_apply_default_level_colors(self):
        """Assegna colori default per livello alle categorie senza colore."""
        from .wbs_card_palette import DEFAULT_LEVEL_CARD_COLORS
        for rec in self:
            if rec.wbs_card_color:
                continue
            rec.wbs_card_color = DEFAULT_LEVEL_CARD_COLORS.get(
                rec.hierarchy_level or '3', '#27ae60',
            )
        return True

    def write(self, vals):
        if vals.get('wbs_card_palette') and 'wbs_card_color' not in vals:
            vals = dict(vals, wbs_card_color=vals['wbs_card_palette'])
        return super().write(vals)

    @api.depends(
        'default_child_ids',
        'default_child_ids.name',
        'default_child_ids.hierarchy_level',
        'default_child_ids.child_category_id',
        'default_child_ids.child_category_id.default_child_ids',
    )
    def _compute_default_structure_preview(self):
        for rec in self:
            rec.default_structure_preview = rec._render_structure_preview()

    def _iter_default_structure(self, visited=None, depth=0, parent_template=None):
        """Yield dicts describing the recursive default tree."""
        self.ensure_one()
        visited = set(visited or [])
        if self.id in visited:
            return
        visited = visited | {self.id}
        for tmpl in self.default_child_ids.sorted('sequence'):
            yield {
                'depth': depth,
                'name': tmpl.name,
                'template': tmpl,
                'parent_template': parent_template,
                'category': tmpl.child_category_id,
                'level': tmpl.hierarchy_level,
                'code_suffix': tmpl.code_suffix or '',
            }
            child_cat = tmpl.child_category_id
            if child_cat and child_cat.default_child_ids:
                yield from child_cat._iter_default_structure(
                    visited, depth + 1, parent_template=tmpl,
                )

    def _render_structure_preview(self):
        self.ensure_one()
        rows = list(self._iter_default_structure())
        if not rows:
            return '<p class="text-muted">Nessun figlio di default definito.</p>'
        items = []
        for row in rows:
            indent = '&nbsp;' * (row['depth'] * 6)
            level = dict(HIERARCHY_LEVELS).get(row['level'] or '', '')
            cat = row['category'].display_name if row['category'] else ''
            items.append(
                '<li>%s<strong>%s</strong> <span class="text-muted">(%s — %s)</span></li>'
                % (indent, row['name'], cat, level)
            )
        return '<ul class="mb-0">%s</ul>' % ''.join(items)

    def action_open_structure(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Struttura: %s') % (self.display_name,),
            'res_model': 'maintenance.equipment.category',
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def action_assign_wbs_icon(self):
        """Assegna icona in base a nome/livello dalla cartella icons/."""
        from .wbs_icons import load_icon_b64, resolve_icon_name
        for rec in self:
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

    @api.model
    def ensure_structural_categories(self):
        """Crea/aggiorna Azienda, Stabilimento, Area con livello di default."""
        Cap = self.env['maintenance.equipment.category']
        for data in STRUCTURAL_CATEGORIES:
            cat = Cap.search([('name', '=', data['name'])], limit=1)
            if not cat:
                # Retrocompat: Capannone → Area
                if data['name'] == 'Area':
                    cat = Cap.search([('name', '=', 'Capannone')], limit=1)
                    if cat:
                        cat.write({
                            'name': 'Area',
                            'hierarchy_level': '2',
                            'wbs_icon_name': data['icon'],
                        })
            if not cat:
                cat = Cap.create({
                    'name': data['name'],
                    'hierarchy_level': data['hierarchy_level'],
                    'wbs_icon_name': data['icon'],
                })
            else:
                cat.write({
                    'hierarchy_level': data['hierarchy_level'],
                    'wbs_icon_name': data.get('icon') or cat.wbs_icon_name,
                })
            cat.action_assign_wbs_icon()
        return True

    @api.model
    def ensure_area_defaults(self):
        """Crea categoria Area e figli di default facility se mancanti."""
        self.ensure_structural_categories()
        Cap = self.env['maintenance.equipment.category']
        Default = self.env['equipment.category.default.child']
        area = Cap.search([('name', '=', 'Area')], limit=1)
        if not area:
            area = Cap.create({
                'name': 'Area',
                'hierarchy_level': '2',
                'wbs_icon_name': 'capannone',
            })
        else:
            area.hierarchy_level = '2'
        area.action_assign_wbs_icon()
        seq = max(area.default_child_ids.mapped('sequence') or [0])
        for child in AREA_DEFAULT_CHILDREN:
            exists = area.default_child_ids.filtered(
                lambda r, n=child['name']: r.name == n
            )[:1]
            if exists:
                continue
            child_cat = Cap.search([('name', '=', child['category'])], limit=1)
            if not child_cat:
                child_cat = Cap.create({
                    'name': child['category'],
                    'hierarchy_level': child['level'],
                    'wbs_icon_name': child.get('icon'),
                })
            child_cat.action_assign_wbs_icon()
            seq += 10
            Default.create({
                'parent_category_id': area.id,
                'name': child['name'],
                'child_category_id': child_cat.id,
                'hierarchy_level': child['level'],
                'sequence': seq,
            })
        return area

    # Alias
    ensure_capannone_defaults = ensure_area_defaults

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('wbs_card_palette') and not vals.get('wbs_card_color'):
                vals['wbs_card_color'] = vals['wbs_card_palette']
            if not vals.get('wbs_icon_name') and vals.get('name'):
                from .wbs_icons import resolve_icon_name
                vals['wbs_icon_name'] = resolve_icon_name(
                    vals.get('name'), vals.get('hierarchy_level'),
                )
        records = super().create(vals_list)
        records.filtered(lambda r: not r.wbs_icon).action_assign_wbs_icon()
        return records


class EquipmentCategoryDefaultChild(models.Model):
    _name = 'equipment.category.default.child'
    _description = 'Figlio di default per categoria attrezzatura'
    _order = 'parent_category_id, sequence, id'

    parent_category_id = fields.Many2one(
        comodel_name='maintenance.equipment.category',
        string='Categoria padre',
        required=True,
        ondelete='cascade',
        index=True,
    )
    sequence = fields.Integer(string='Sequenza', default=10)
    name = fields.Char(
        string='Nome figlio',
        required=True,
        help="Nome dell'organo/attrezzatura creato automaticamente.",
    )
    child_category_id = fields.Many2one(
        comodel_name='maintenance.equipment.category',
        string='Categoria del figlio',
        required=True,
        ondelete='restrict',
        help="Categoria assegnata al figlio. Se quella categoria ha a sua volta "
             "figli di default, verranno creati in cascata.",
    )
    hierarchy_level = fields.Selection(
        selection=HIERARCHY_LEVELS,
        string='Livello',
        required=True,
        default='4',
    )
    code_suffix = fields.Char(
        string='Suffisso codice',
        help="Opzionale. Se il padre ha codice 2000 e il suffisso e' 10, "
             "il figlio avra' 2010. In alternativa si usa sequenza * 10.",
    )
    product_id = fields.Many2one(
        comodel_name='product.product',
        string='Prodotto / Ricambio',
        help="Usato se il figlio e' di livello 6 (Ricambio / Parte). "
             "Deve essere un prodotto stoccabile (Stock).",
    )
    note = fields.Char(string='Note')
    nested_child_ids = fields.One2many(
        related='child_category_id.default_child_ids',
        string='Figli della categoria selezionata',
        readonly=True,
    )
    nested_child_count = fields.Integer(
        related='child_category_id.default_child_count',
        string='N. nipoti',
    )

    @api.onchange('child_category_id')
    def _onchange_child_category_id(self):
        if self.child_category_id:
            if self.child_category_id.hierarchy_level:
                self.hierarchy_level = self.child_category_id.hierarchy_level
            if not self.name:
                self.name = self.child_category_id.name

    @api.constrains('parent_category_id', 'child_category_id')
    def _check_category_cycle(self):
        for rec in self:
            if rec.parent_category_id and rec.child_category_id:
                if rec.parent_category_id == rec.child_category_id:
                    raise ValidationError(_(
                        "Una categoria non puo' avere se stessa come figlio di default."
                    ))
                if rec._has_template_cycle():
                    raise ValidationError(_(
                        "Ciclo nelle strutture di default: '%(parent)s' → '%(child)s'.",
                        parent=rec.parent_category_id.display_name,
                        child=rec.child_category_id.display_name,
                    ))

    def _has_template_cycle(self):
        self.ensure_one()
        start = self.parent_category_id.id
        stack = [self.child_category_id]
        seen = set()
        while stack:
            cat = stack.pop()
            if not cat or cat.id in seen:
                continue
            if cat.id == start:
                return True
            seen.add(cat.id)
            stack.extend(cat.default_child_ids.mapped('child_category_id'))
        return False
