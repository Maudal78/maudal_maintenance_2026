# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class EquipmentGenerateChildrenWizard(models.TransientModel):
    _name = 'equipment.generate.children.wizard'
    _description = 'Seleziona organi da generare dalla categoria'

    equipment_id = fields.Many2one(
        comodel_name='maintenance.equipment',
        string='Attrezzatura',
        required=True,
        ondelete='cascade',
    )
    category_id = fields.Many2one(
        related='equipment_id.category_id',
        string='Categoria',
        readonly=True,
    )
    line_ids = fields.One2many(
        comodel_name='equipment.generate.children.wizard.line',
        inverse_name='wizard_id',
        string='Figli previsti',
    )
    child_count = fields.Integer(
        string='Nodi previsti',
        compute='_compute_counts',
    )
    selected_count = fields.Integer(
        string='Da generare',
        compute='_compute_counts',
    )

    @api.depends('line_ids', 'line_ids.to_generate')
    def _compute_counts(self):
        for wiz in self:
            wiz.child_count = len(wiz.line_ids)
            wiz.selected_count = len(wiz.line_ids.filtered('to_generate'))

    @api.model
    def default_get(self, fields_list):
        vals = super().default_get(fields_list)
        equipment = self.env['maintenance.equipment']
        if vals.get('equipment_id'):
            equipment = equipment.browse(vals['equipment_id'])
        elif self.env.context.get('active_model') == 'maintenance.equipment':
            equipment = equipment.browse(self.env.context.get('active_id'))
            vals['equipment_id'] = equipment.id
        return vals

    def _prepare_preview(self):
        self.ensure_one()
        self.line_ids.unlink()
        category = self.equipment_id.category_id
        if not category:
            return
        rows = list(category._iter_default_structure())
        Line = self.env['equipment.generate.children.wizard.line']
        try:
            root_lvl = int(self.equipment_id.hierarchy_level or '0')
        except (TypeError, ValueError):
            root_lvl = 0
        vals_list = []
        for seq, row in enumerate(rows, start=1):
            tmpl = row.get('template')
            parent_tmpl = row.get('parent_template')
            already = False
            if tmpl and self.equipment_id.child_ids:
                if row['depth'] == 0:
                    already = bool(self.equipment_id.child_ids.filtered(
                        lambda c, n=row['name']: c.name == n
                    )[:1])
            # Livello effettivo rispetto al macchinario padre (profondita' + 1)
            effective_level = str(min(root_lvl + row['depth'] + 1, 6))
            vals_list.append({
                'wizard_id': self.id,
                'sequence': seq,
                'depth': row['depth'],
                'name': row['name'],
                'hierarchy_level': effective_level,
                'category_id': row['category'].id if row['category'] else False,
                'template_id': tmpl.id if tmpl else False,
                'parent_template_id': parent_tmpl.id if parent_tmpl else False,
                'to_generate': not already,
                'already_exists': already,
            })
        if vals_list:
            Line.create(vals_list)

    def action_select_all(self):
        self.ensure_one()
        self.line_ids.write({'to_generate': True})
        return self._reopen()

    def action_select_none(self):
        self.ensure_one()
        self.line_ids.write({'to_generate': False})
        return self._reopen()

    def action_select_top_level_only(self):
        """Seleziona solo i figli diretti (profondita' 0)."""
        self.ensure_one()
        self.line_ids.write({'to_generate': False})
        self.line_ids.filtered(lambda l: l.depth == 0).write({'to_generate': True})
        return self._reopen()

    def _reopen(self):
        return {
            'type': 'ir.actions.act_window',
            'name': _('Seleziona organi da generare'),
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'new',
        }

    def _selected_template_ids_with_ancestors(self):
        """Template selezionati + antenati necessari per creare il percorso."""
        self.ensure_one()
        selected = self.line_ids.filtered(
            lambda l: l.to_generate and l.template_id
        )
        if not selected:
            return set()
        by_tmpl = {l.template_id.id: l for l in self.line_ids if l.template_id}
        needed = set(selected.mapped('template_id').ids)
        for line in selected:
            parent_id = line.parent_template_id.id if line.parent_template_id else False
            while parent_id:
                if parent_id in needed:
                    break
                needed.add(parent_id)
                parent_line = by_tmpl.get(parent_id)
                parent_id = (
                    parent_line.parent_template_id.id
                    if parent_line and parent_line.parent_template_id
                    else False
                )
        return needed

    def action_generate(self):
        self.ensure_one()
        allowed = self._selected_template_ids_with_ancestors()
        if not allowed:
            raise UserError(_(
                'Seleziona almeno un figlio da generare '
                '(colonna «Genera»), oppure scegli «Non generare».'
            ))
        # Allinea le checkbox antenati auto-inclusi
        auto = self.line_ids.filtered(
            lambda l: l.template_id.id in allowed and not l.to_generate
        )
        if auto:
            auto.write({'to_generate': True})
        created = self.equipment_id.action_generate_default_children(
            allowed_template_ids=allowed,
        )
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Organi generati'),
                'message': _('Creati / aggiornati %s elementi per %s.') % (
                    len(created), self.equipment_id.display_name),
                'type': 'success',
                'sticky': False,
                'next': {
                    'type': 'ir.actions.act_window',
                    'res_model': 'maintenance.equipment',
                    'res_id': self.equipment_id.id,
                    'views': [(False, 'form')],
                    'target': 'current',
                },
            },
        }

    def action_skip(self):
        self.ensure_one()
        self.equipment_id.default_structure_skipped = True
        return {'type': 'ir.actions.act_window_close'}


class EquipmentGenerateChildrenWizardLine(models.TransientModel):
    _name = 'equipment.generate.children.wizard.line'
    _description = 'Riga selezione generazione organi'
    _order = 'sequence, id'

    wizard_id = fields.Many2one(
        comodel_name='equipment.generate.children.wizard',
        required=True,
        ondelete='cascade',
    )
    sequence = fields.Integer()
    depth = fields.Integer(string='Profondita\'')
    name = fields.Char(string='Nome')
    hierarchy_level = fields.Selection(
        selection=[
            ('0', 'L0 Azienda'),
            ('1', 'L1 Stabilimento'),
            ('2', 'L2 Area'),
            ('3', 'L3 Asset'),
            ('4', 'L4 Organo'),
            ('5', 'L5 Particolare'),
            ('6', 'L6 Ricambio / Parte'),
        ],
        string='Livello',
    )
    category_id = fields.Many2one(
        comodel_name='maintenance.equipment.category',
        string='Categoria',
    )
    template_id = fields.Many2one(
        comodel_name='equipment.category.default.child',
        string='Template',
        ondelete='cascade',
    )
    parent_template_id = fields.Many2one(
        comodel_name='equipment.category.default.child',
        string='Template padre',
        ondelete='cascade',
    )
    to_generate = fields.Boolean(
        string='Genera',
        default=True,
        help="Sì = crea questo nodo nella WBS. No = salta.",
    )
    already_exists = fields.Boolean(
        string="Gia' presente",
        readonly=True,
    )

    def write(self, vals):
        if self.env.context.get('skip_generate_cascade'):
            return super().write(vals)
        res = super().write(vals)
        if 'to_generate' not in vals:
            return res
        if not vals['to_generate']:
            for line in self:
                descendants = line._get_descendant_lines()
                if descendants:
                    descendants.with_context(skip_generate_cascade=True).write({
                        'to_generate': False,
                    })
        else:
            for line in self:
                ancestors = line._get_ancestor_lines()
                missing = ancestors.filtered(lambda l: not l.to_generate)
                if missing:
                    missing.with_context(skip_generate_cascade=True).write({
                        'to_generate': True,
                    })
        return res

    def _get_descendant_lines(self):
        self.ensure_one()
        if not self.template_id or not self.wizard_id:
            return self.browse()
        result = self.browse()
        stack = [self.template_id.id]
        while stack:
            tid = stack.pop()
            children = self.wizard_id.line_ids.filtered(
                lambda l, t=tid: l.parent_template_id.id == t
            )
            result |= children
            stack.extend(children.mapped('template_id').ids)
        return result

    def _get_ancestor_lines(self):
        self.ensure_one()
        result = self.browse()
        parent = self.parent_template_id
        seen = set()
        by_id = {
            l.template_id.id: l
            for l in self.wizard_id.line_ids
            if l.template_id
        }
        while parent and parent.id not in seen:
            seen.add(parent.id)
            pl = by_id.get(parent.id)
            if not pl:
                break
            result |= pl
            parent = pl.parent_template_id
        return result
