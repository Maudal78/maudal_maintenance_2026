# -*- coding: utf-8 -*-
"""Catalogo strutture WBS predefinite per industria manifatturiera/produzione/confezionamento."""
from odoo import api, fields, models, _
from odoo.exceptions import UserError

from .equipment_category import HIERARCHY_LEVELS


class EquipmentStructureTemplate(models.Model):
    _name = 'equipment.structure.template'
    _description = 'Template struttura WBS attrezzatura'
    _order = 'industry, sequence, name'

    name = fields.Char(string='Nome struttura', required=True, translate=True)
    code = fields.Char(string='Codice', required=True, index=True)
    industry = fields.Selection(
        selection=[
            ('production', 'Produzione industriale'),
            ('rewinding', 'Ribobinatura'),
            ('packaging', 'Confezionamento / fine linea'),
            ('logistics', 'Logistica / Flotte / Trasporti'),
            ('quality', 'Qualita / Videoispezione'),
            ('workshop', 'Officina manutenzione'),
            ('facility', 'Stabilimenti / Capannoni / Edificio'),
            ('utilities', 'Utilities / Impianti di servizio'),
            ('general', 'Generale / Trasversale'),
        ],
        string='Settore',
        required=True,
        default='production',
        index=True,
    )
    sequence = fields.Integer(default=10)
    description = fields.Text(string='Descrizione')
    hierarchy_level = fields.Selection(
        selection=HIERARCHY_LEVELS,
        string='Livello radice',
        default='3',
        required=True,
    )
    active = fields.Boolean(default=True)
    line_ids = fields.One2many(
        comodel_name='equipment.structure.template.line',
        inverse_name='template_id',
        string='Nodi WBS',
        copy=True,
    )
    line_count = fields.Integer(compute='_compute_line_count')
    is_standard = fields.Boolean(
        string='Catalogo standard',
        default=False,
        help="Creato dal catalogo industria predefinito.",
    )

    _sql_constraints = [
        ('code_uniq', 'unique(code)', 'Il codice template deve essere univoco.'),
    ]

    @api.depends('line_ids')
    def _compute_line_count(self):
        for rec in self:
            rec.line_count = len(rec.line_ids)

    def action_apply_to_category(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Applica struttura a categoria'),
            'res_model': 'equipment.structure.apply.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_template_id': self.id,
                'default_mode': 'category',
            },
        }

    def action_create_under_equipment(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Crea WBS sotto attrezzatura'),
            'res_model': 'equipment.structure.apply.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_template_id': self.id,
                'default_mode': 'equipment',
            },
        }

    def action_create_new_asset(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Crea nuovo asset da template'),
            'res_model': 'equipment.structure.apply.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_template_id': self.id,
                'default_mode': 'new_asset',
                'default_new_name': self.name,
            },
        }

    @api.model
    def action_load_standard_catalog(self):
        """Carica/aggiorna i template industria standard."""
        self._load_standard_catalog_data()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Catalogo WBS'),
                'message': _('Cataloghi industria caricati / aggiornati.'),
                'type': 'success',
                'sticky': False,
            },
        }

    @api.model
    def _load_standard_catalog_data(self):
        from .structure_catalog_data import STANDARD_STRUCTURES
        Category = self.env['maintenance.equipment.category']
        # Azienda / Stabilimento / Area + figli facility Area
        Category.ensure_structural_categories()
        Category.ensure_area_defaults()
        created = 0
        updated = 0
        for data in STANDARD_STRUCTURES:
            tmpl = self.search([('code', '=', data['code'])], limit=1)
            cat = Category.search([('name', '=', data['category_name'])], limit=1)
            if not cat:
                cat = Category.create({
                    'name': data['category_name'],
                    'hierarchy_level': data.get('hierarchy_level', '3'),
                })
            else:
                if data.get('hierarchy_level'):
                    cat.hierarchy_level = data['hierarchy_level']
                cat.action_assign_wbs_icon()
            vals = {
                'name': data['name'],
                'code': data['code'],
                'industry': data['industry'],
                'description': data.get('description'),
                'hierarchy_level': data.get('hierarchy_level', '3'),
                'sequence': data.get('sequence', 10),
                'is_standard': True,
            }
            if tmpl:
                tmpl.line_ids.unlink()
                tmpl.write(vals)
                updated += 1
            else:
                tmpl = self.create(vals)
                created += 1
            self._create_lines_recursive(tmpl, False, data.get('children', []), cat)
            self._sync_category_defaults(cat, data.get('children', []))
        Category.ensure_structural_categories()
        Category.ensure_area_defaults()
        Category.search([('wbs_icon', '=', False)]).action_assign_wbs_icon()
        return created, updated

    def _create_lines_recursive(self, template, parent_line, children, root_category):
        Line = self.env['equipment.structure.template.line']
        Category = self.env['maintenance.equipment.category']
        seq = 10
        for child in children:
            cat_name = child.get('category') or child['name']
            cat = Category.search([('name', '=', cat_name)], limit=1)
            level = child.get('level', '4')
            if not cat:
                cat = Category.create({
                    'name': cat_name,
                    'hierarchy_level': level,
                    'wbs_icon_name': child.get('icon') or False,
                })
            else:
                if child.get('level'):
                    cat.hierarchy_level = child['level']
                if child.get('icon') and not cat.wbs_icon_name:
                    cat.wbs_icon_name = child['icon']
                cat.action_assign_wbs_icon()
            line = Line.create({
                'template_id': template.id,
                'parent_id': parent_line.id if parent_line else False,
                'name': child['name'],
                'hierarchy_level': level,
                'suggested_category_id': cat.id,
                'code_suffix': child.get('code_suffix'),
                'sequence': child.get('sequence', seq),
                'note': child.get('note'),
            })
            seq += 10
            nested = child.get('children') or []
            if nested:
                self._create_lines_recursive(template, line, nested, root_category)
                self._sync_category_defaults(cat, nested)

    def _sync_category_defaults(self, parent_category, children):
        """Allinea i figli di default della categoria (senza duplicare per nome)."""
        Default = self.env['equipment.category.default.child']
        Category = self.env['maintenance.equipment.category']
        seq = max(parent_category.default_child_ids.mapped('sequence') or [0])
        for child in children:
            cat_name = child.get('category') or child['name']
            cat = Category.search([('name', '=', cat_name)], limit=1)
            if not cat:
                continue
            exists = parent_category.default_child_ids.filtered(
                lambda r, n=child['name']: r.name == n
            )[:1]
            if exists:
                continue
            seq += 10
            Default.create({
                'parent_category_id': parent_category.id,
                'name': child['name'],
                'child_category_id': cat.id,
                'hierarchy_level': child.get('level', '3'),
                'code_suffix': child.get('code_suffix') or False,
                'sequence': seq,
            })


class EquipmentStructureTemplateLine(models.Model):
    _name = 'equipment.structure.template.line'
    _description = 'Nodo WBS template'
    _order = 'sequence, id'
    _parent_store = True
    _parent_name = 'parent_id'

    template_id = fields.Many2one(
        comodel_name='equipment.structure.template',
        required=True,
        ondelete='cascade',
        index=True,
    )
    parent_id = fields.Many2one(
        comodel_name='equipment.structure.template.line',
        string='Padre',
        ondelete='cascade',
        index=True,
    )
    parent_path = fields.Char(index=True)
    child_ids = fields.One2many(
        comodel_name='equipment.structure.template.line',
        inverse_name='parent_id',
        string='Figli',
    )
    name = fields.Char(required=True)
    sequence = fields.Integer(default=10)
    hierarchy_level = fields.Selection(
        selection=HIERARCHY_LEVELS,
        string='Livello',
        required=True,
        default='3',
    )
    suggested_category_id = fields.Many2one(
        comodel_name='maintenance.equipment.category',
        string='Categoria suggerita',
    )
    code_suffix = fields.Char(string='Suffisso codice')
    note = fields.Char(string='Note')


class EquipmentStructureApplyWizard(models.TransientModel):
    _name = 'equipment.structure.apply.wizard'
    _description = 'Applica template WBS'

    template_id = fields.Many2one(
        comodel_name='equipment.structure.template',
        required=True,
        string='Struttura',
    )
    mode = fields.Selection(
        selection=[
            ('equipment', 'Crea sotto un\'attrezzatura esistente'),
            ('category', 'Imposta come struttura default di una categoria'),
            ('new_asset', 'Crea nuovo asset con tutta la WBS'),
        ],
        required=True,
        default='new_asset',
    )
    parent_equipment_id = fields.Many2one(
        comodel_name='maintenance.equipment',
        string='Attrezzatura padre',
    )
    category_id = fields.Many2one(
        comodel_name='maintenance.equipment.category',
        string='Categoria da aggiornare',
    )
    new_name = fields.Char(string='Nome nuovo asset')
    new_category_id = fields.Many2one(
        comodel_name='maintenance.equipment.category',
        string='Categoria nuovo asset',
    )
    company_id = fields.Many2one(
        comodel_name='res.company',
        string='Azienda',
        default=lambda self: self.env.company,
    )

    def action_apply(self):
        self.ensure_one()
        tmpl = self.template_id
        if self.mode == 'category':
            if not self.category_id:
                raise UserError(_('Seleziona una categoria.'))
            root_lines = tmpl.line_ids.filtered(lambda l: not l.parent_id)
            children_data = [self._line_to_dict(l) for l in root_lines]
            tmpl._sync_category_defaults(self.category_id, children_data)
            # ricorsione categorie
            for line in root_lines:
                if line.child_ids and line.suggested_category_id:
                    tmpl._sync_category_defaults(
                        line.suggested_category_id,
                        [self._line_to_dict(c) for c in line.child_ids],
                    )
            return {
                'type': 'ir.actions.act_window',
                'res_model': 'maintenance.equipment.category',
                'res_id': self.category_id.id,
                'view_mode': 'form',
            }
        if self.mode == 'equipment':
            if not self.parent_equipment_id:
                raise UserError(_('Seleziona l\'attrezzatura padre.'))
            created = self._create_equipment_tree(
                self.parent_equipment_id,
                tmpl.line_ids.filtered(lambda l: not l.parent_id),
            )
            return self._open_equipment(self.parent_equipment_id, created)
        # new_asset
        name = self.new_name or tmpl.name
        cat = self.new_category_id
        if not cat:
            cat = self.env['maintenance.equipment.category'].search(
                [('name', '=', tmpl.name)], limit=1
            )
        Equipment = self.env['maintenance.equipment'].with_context(
            skip_generate_children_wizard=True,
        )
        root = Equipment.create({
            'name': name,
            'hierarchy_level': tmpl.hierarchy_level,
            'category_id': cat.id if cat else False,
            'company_id': self.company_id.id,
        })
        created = self._create_equipment_tree(
            root,
            tmpl.line_ids.filtered(lambda l: not l.parent_id),
        )
        root.default_structure_generated = True
        return self._open_equipment(root, created)

    def _line_to_dict(self, line):
        return {
            'name': line.name,
            'level': line.hierarchy_level,
            'category': line.suggested_category_id.name if line.suggested_category_id else line.name,
            'code_suffix': line.code_suffix,
            'children': [self._line_to_dict(c) for c in line.child_ids],
        }

    def _create_equipment_tree(self, parent, lines):
        Equipment = self.env['maintenance.equipment'].with_context(
            skip_generate_children_wizard=True,
        )
        created = Equipment.browse()
        index = 1
        child_level = parent._next_child_hierarchy_level()
        for line in lines.sorted(lambda l: (l.sequence, l.id)):
            exists = parent.child_ids.filtered(lambda c, n=line.name: c.name == n)[:1]
            if exists:
                child = exists
                if child.hierarchy_level != child_level:
                    child.write({'hierarchy_level': child_level})
            else:
                fake = type('T', (), {'code_suffix': line.code_suffix or ''})()
                code = parent._next_child_hierarchy_code(index, fake)
                vals = {
                    'name': line.name,
                    'parent_id': parent.id,
                    'hierarchy_level': child_level,
                    'category_id': line.suggested_category_id.id if line.suggested_category_id else False,
                    'company_id': parent.company_id.id if parent.company_id else False,
                    'maintenance_team_id': (
                        parent.maintenance_team_id.id if parent.maintenance_team_id else False
                    ),
                }
                if code:
                    vals['hierarchy_code'] = code
                child = Equipment.create(vals)
                created |= child
            if child.hierarchy_level == '6':
                child._ensure_ricambio_stock_product()
            index += 1
            if line.child_ids:
                created |= self._create_equipment_tree(child, line.child_ids)
        return created

    def _open_equipment(self, equipment, created):
        return {
            'type': 'ir.actions.act_window',
            'name': _('WBS creata (%s nodi)') % len(created),
            'res_model': 'maintenance.equipment',
            'res_id': equipment.id,
            'view_mode': 'form',
            'target': 'current',
        }
