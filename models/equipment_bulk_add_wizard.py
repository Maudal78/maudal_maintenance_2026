# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError

from .equipment_category import HIERARCHY_LEVELS


class EquipmentBulkAddWizard(models.TransientModel):
    _name = 'equipment.bulk.add.wizard'
    _description = 'Aggiungi organi/parti in massa su livelli o categorie'

    name = fields.Char(
        string='Nome da creare',
        required=True,
        help="Nome dell'asset/organo/particolare/ricambio da inserire.",
    )
    hierarchy_level = fields.Selection(
        selection=HIERARCHY_LEVELS,
        string='Livello del nuovo elemento',
        required=True,
        default='3',
    )
    child_category_id = fields.Many2one(
        comodel_name='maintenance.equipment.category',
        string='Categoria del nuovo elemento',
        help="Categoria assegnata ai figli creati.",
    )
    product_id = fields.Many2one(
        comodel_name='product.product',
        string='Prodotto / Ricambio',
        help="Solo per livello 6 - Ricambio / Parte.",
    )
    code_suffix = fields.Char(
        string='Suffisso codice',
        help="Opzionale. Es. se il padre e' 2000 e il suffisso e' 10 → 2010.",
    )

    target_mode = fields.Selection(
        selection=[
            ('level', 'Tutte le attrezzature dei livelli selezionati'),
            ('category', 'Tutte le attrezzature delle categorie selezionate'),
        ],
        string='Applica a',
        required=True,
        default='category',
    )

    sel_level_0 = fields.Boolean(string='Livello 0 - Azienda')
    sel_level_1 = fields.Boolean(string='Livello 1 - Stabilimento')
    sel_level_2 = fields.Boolean(string='Livello 2 - Area')
    sel_level_3 = fields.Boolean(string='Livello 3 - Asset / Macchinario')
    sel_level_4 = fields.Boolean(string='Livello 4 - Organo')
    sel_level_5 = fields.Boolean(string='Livello 5 - Particolare')
    sel_level_6 = fields.Boolean(string='Livello 6 - Ricambio / Parte')

    category_ids = fields.Many2many(
        comodel_name='maintenance.equipment.category',
        string='Categorie attrezzatura',
        help="I padri saranno tutte le attrezzature con queste categorie.",
    )

    skip_existing = fields.Boolean(
        string="Salta se esiste gia' un figlio con lo stesso nome",
        default=True,
    )
    also_update_category_structure = fields.Boolean(
        string='Aggiungi anche alla struttura default delle categorie',
        default=False,
        help="Se attivo, inserisce la stessa riga anche in "
             "Strutture Organi Categorie (per le future creazioni).",
    )

    parent_count = fields.Integer(string='Padri trovati', compute='_compute_counts')
    to_create_count = fields.Integer(string='Da creare', compute='_compute_counts')
    skip_count = fields.Integer(string="Gia' presenti", compute='_compute_counts')

    preview_line_ids = fields.One2many(
        comodel_name='equipment.bulk.add.wizard.line',
        inverse_name='wizard_id',
        string='Anteprima dettagliata',
    )
    state = fields.Selection(
        selection=[('draft', 'Bozza'), ('done', 'Completato')],
        default='draft',
    )
    result_log = fields.Text(string='Esito', readonly=True)
    created_count = fields.Integer(string='Creati', readonly=True)

    @api.onchange('hierarchy_level', 'child_category_id')
    def _onchange_hierarchy_level(self):
        if self.child_category_id and self.child_category_id.hierarchy_level:
            self.hierarchy_level = self.child_category_id.hierarchy_level
        if self.hierarchy_level != '6':
            self.product_id = False

    @api.onchange(
        'target_mode',
        'sel_level_0', 'sel_level_1', 'sel_level_2',
        'sel_level_3', 'sel_level_4', 'sel_level_5', 'sel_level_6',
        'category_ids', 'name', 'skip_existing',
    )
    def _onchange_targets(self):
        # Forza ricalcolo contatori in form wizard (NewId)
        self._compute_counts()

    def _selected_parent_levels(self):
        levels = []
        mapping = [
            ('0', 'sel_level_0'),
            ('1', 'sel_level_1'),
            ('2', 'sel_level_2'),
            ('3', 'sel_level_3'),
            ('4', 'sel_level_4'),
            ('5', 'sel_level_5'),
            ('6', 'sel_level_6'),
        ]
        for level, fname in mapping:
            if self[fname]:
                levels.append(level)
        return levels

    def _get_parent_equipments(self):
        self.ensure_one()
        Equipment = self.env['maintenance.equipment']
        if self.target_mode == 'level':
            levels = self._selected_parent_levels()
            if not levels:
                return Equipment.browse()
            return Equipment.search([('hierarchy_level', 'in', levels)])
        if self.target_mode == 'category':
            if not self.category_ids:
                return Equipment.browse()
            return Equipment.search([('category_id', 'in', self.category_ids.ids)])
        return Equipment.browse()

    @api.depends(
        'target_mode',
        'sel_level_0', 'sel_level_1', 'sel_level_2',
        'sel_level_3', 'sel_level_4', 'sel_level_5', 'sel_level_6',
        'category_ids', 'name', 'skip_existing',
    )
    def _compute_counts(self):
        for wiz in self:
            parents = wiz._get_parent_equipments()
            wiz.parent_count = len(parents)
            to_create = 0
            skipped = 0
            child_name = wiz.name or ''
            for parent in parents:
                exists = parent.child_ids.filtered(lambda c, n=child_name: c.name == n)[:1]
                if exists and wiz.skip_existing:
                    skipped += 1
                else:
                    to_create += 1
            wiz.to_create_count = to_create
            wiz.skip_count = skipped

    def action_refresh_preview(self):
        """Materializza l'anteprima in righe."""
        self.ensure_one()
        self.preview_line_ids.unlink()
        parents = self._get_parent_equipments()
        vals_list = []
        for parent in parents:
            exists = parent.child_ids.filtered(lambda c, n=self.name: c.name == n)[:1]
            will_skip = bool(exists and self.skip_existing)
            vals_list.append({
                'wizard_id': self.id,
                'parent_id': parent.id,
                'parent_level': parent.hierarchy_level,
                'parent_category_id': parent.category_id.id,
                'status': 'skip' if will_skip else 'create',
                'message': _("Gia' presente") if will_skip else _('Sara\' creato'),
            })
        if vals_list:
            self.env['equipment.bulk.add.wizard.line'].create(vals_list)
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'new',
        }

    def action_apply(self):
        self.ensure_one()
        if not self.name:
            raise UserError(_('Indica il nome da creare.'))
        parents = self._get_parent_equipments()
        if not parents:
            raise UserError(_(
                'Nessuna attrezzatura padre trovata. '
                'Seleziona almeno un livello o una categoria.'
            ))
        if self.target_mode == 'level' and not self._selected_parent_levels():
            raise UserError(_('Seleziona almeno un livello padre.'))
        if self.target_mode == 'category' and not self.category_ids:
            raise UserError(_('Seleziona almeno una categoria.'))

        Equipment = self.env['maintenance.equipment'].with_context(
            skip_generate_children_wizard=True,
        )
        created = Equipment.browse()
        skipped = 0
        logs = []

        for parent in parents:
            exists = parent.child_ids.filtered(lambda c, n=self.name: c.name == n)[:1]
            if exists and self.skip_existing:
                skipped += 1
                logs.append(_("%s: saltato (gia' presente)") % parent.display_name)
                continue
            vals = {
                'name': self.name,
                'parent_id': parent.id,
                'hierarchy_level': parent._next_child_hierarchy_level(),
                'company_id': parent.company_id.id if parent.company_id else False,
                'maintenance_team_id': (
                    parent.maintenance_team_id.id if parent.maintenance_team_id else False
                ),
            }
            if self.child_category_id:
                vals['category_id'] = self.child_category_id.id
            # Solo se il livello figlio e' L6 collega eventuale prodotto stock
            if self.product_id and vals['hierarchy_level'] == '6':
                vals['product_id'] = self.product_id.id
            fake_tmpl = type('T', (), {
                'code_suffix': self.code_suffix or '',
            })()
            code = parent._next_child_hierarchy_code(
                len(parent.child_ids) + 1, fake_tmpl
            )
            if code:
                vals['hierarchy_code'] = code
            child = Equipment.create(vals)
            created |= child
            logs.append(_('%s → creato %s (%s)') % (
                parent.display_name,
                child.display_name,
                child.unique_code or '',
            ))

        structure_msg = ''
        if self.also_update_category_structure:
            structure_msg = self._update_category_structures()

        self.write({
            'state': 'done',
            'created_count': len(created),
            'result_log': _(
                'Creati: %(created)s\n'
                'Saltati: %(skipped)s\n'
                '%(structure)s\n\n'
                '%(log)s'
            ) % {
                'created': len(created),
                'skipped': skipped,
                'structure': structure_msg or '',
                'log': '\n'.join(logs[-300:]),
            },
        })
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'new',
        }

    def _update_category_structures(self):
        """Aggiunge la riga di default sulle categorie interessate."""
        self.ensure_one()
        if self.target_mode == 'category':
            categories = self.category_ids
        else:
            parents = self._get_parent_equipments()
            categories = parents.mapped('category_id')
        if not categories:
            return ''
        if not self.child_category_id:
            return _(
                'Struttura categorie non aggiornata: manca la categoria del nuovo elemento.'
            )
        DefaultChild = self.env['equipment.category.default.child']
        added = 0
        for cat in categories:
            exists = cat.default_child_ids.filtered(
                lambda r, n=self.name, c=self.child_category_id:
                r.name == n and r.child_category_id == c
            )[:1]
            if exists:
                continue
            seqs = cat.default_child_ids.mapped('sequence')
            DefaultChild.create({
                'parent_category_id': cat.id,
                'name': self.name,
                'child_category_id': self.child_category_id.id,
                'hierarchy_level': self.hierarchy_level,
                'code_suffix': self.code_suffix or False,
                'product_id': self.product_id.id if self.product_id else False,
                'sequence': (max(seqs) if seqs else 0) + 10,
            })
            added += 1
        return _('Strutture categorie aggiornate: %s categorie.') % added

    def action_open_hierarchy(self):
        return self.env['ir.actions.act_window']._for_xml_id(
            'maudal_maintenance_industry.action_equipment_hierarchy'
        )


class EquipmentBulkAddWizardLine(models.TransientModel):
    _name = 'equipment.bulk.add.wizard.line'
    _description = 'Anteprima padri bulk add'
    _order = 'parent_id'

    wizard_id = fields.Many2one(
        comodel_name='equipment.bulk.add.wizard',
        required=True,
        ondelete='cascade',
    )
    parent_id = fields.Many2one(
        comodel_name='maintenance.equipment',
        string='Attrezzatura padre',
        required=True,
    )
    parent_level = fields.Selection(
        selection=HIERARCHY_LEVELS,
        string='Livello padre',
    )
    parent_category_id = fields.Many2one(
        comodel_name='maintenance.equipment.category',
        string='Categoria padre',
    )
    status = fields.Selection(
        selection=[
            ('create', 'Da creare'),
            ('skip', "Gia' presente"),
        ],
        string='Esito previsto',
    )
    message = fields.Char(string='Messaggio')
