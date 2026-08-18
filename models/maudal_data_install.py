# -*- coding: utf-8 -*-
"""Opzione «Carica tutti i dati ad oggi» nella scheda Apps del modulo."""
import logging

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

ICP_LOADED = 'maudal_maintenance_industry.data_snapshot_loaded'


class IrModuleModule(models.Model):
    _inherit = 'ir.module.module'

    maudal_show_data_load = fields.Boolean(
        string='Mostra carico dati Maudal',
        compute='_compute_maudal_show_data_load',
    )
    maudal_data_already_loaded = fields.Boolean(
        string='Dati storici già caricati',
        compute='_compute_maudal_show_data_load',
    )

    @api.depends('name', 'state')
    def _compute_maudal_show_data_load(self):
        loaded = self.env['ir.config_parameter'].sudo().get_param(ICP_LOADED) == '1'
        for rec in self:
            is_ours = rec.name == 'maudal_maintenance_industry'
            rec.maudal_show_data_load = bool(
                is_ours and rec.state in ('installed', 'to upgrade')
            )
            rec.maudal_data_already_loaded = bool(is_ours and loaded)

    def action_maudal_load_all_data(self):
        """Dalla scheda Apps del modulo: importa snapshot + KPI settimane storiche."""
        self.ensure_one()
        if self.name != 'maudal_maintenance_industry':
            raise UserError(_('Azione disponibile solo per Maudal Maintenance Industry.'))
        if self.state not in ('installed', 'to upgrade'):
            raise UserError(_('Installa prima il modulo, poi carica i dati.'))

        Bundle = self.env['maudal.data.bundle.wizard'].sudo()
        wiz = Bundle.create({
            'mode': 'import_bundled',
            'update_existing': True,
            'include_settings': True,
            'include_categories': True,
            'include_equipment': True,
            'include_requests': True,
            'include_plans': True,
            'include_budget': True,
            'include_spares': True,
        })
        try:
            wiz._action_import()
        except UserError:
            raise
        except Exception as err:  # noqa: BLE001
            _logger.exception('Maudal full data load failed')
            raise UserError(_('Import fallito: %s') % err) from err

        self.env['maintenance.kpi.week'].sudo().action_rebuild_history()
        self.env['ir.config_parameter'].sudo().set_param(ICP_LOADED, '1')
        # chiudi eventuale todo legacy
        todo = self.env.ref(
            'maudal_maintenance_industry.todo_maudal_data_install',
            raise_if_not_found=False,
        )
        if todo and todo.state != 'done':
            todo.write({'state': 'done'})
        self.env['ir.config_parameter'].sudo().set_param(
            'maudal_maintenance_industry.ask_import_data', 'done',
        )

        kpi_n = self.env['maintenance.kpi.week'].sudo().search_count([])
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Dati caricati'),
                'message': _(
                    'Caricati tutti i dati ad oggi (WBS, OD, budget, impostazioni). '
                    'KPI settimane ricostruite: %s.\n\n%s'
                ) % (kpi_n, wiz.result_log or ''),
                'type': 'success',
                'sticky': True,
            },
        }
