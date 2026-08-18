# -*- coding: utf-8 -*-
import json

from odoo import api, fields, models, _
from odoo.exceptions import UserError

from .ollama_client import ollama_list_models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    notify_spare_consume = fields.Boolean(
        string='Mail allo scarico ricambio',
        config_parameter='maudal_maintenance_industry.notify_spare_consume',
        default=True,
    )
    spare_notify_user_ids = fields.Many2many(
        'res.users', 'maudal_maint_spare_notify_rel', 'config_id', 'user_id',
        string='Utenti notifica scarico (max 3 consigliati)',
    )
    weekly_report_user_ids = fields.Many2many(
        'res.users', 'maudal_maint_weekly_report_rel', 'config_id', 'user_id',
        string='Utenti report settimanale (+ admin)',
    )

    ollama_enabled = fields.Boolean(
        string='Abilita suggerimenti AI (Ollama)',
        config_parameter='maudal_maintenance_industry.ollama_enabled',
        default=False,
    )
    ollama_url = fields.Char(
        string='URL server Ollama',
        config_parameter='maudal_maintenance_industry.ollama_url',
        default='http://127.0.0.1:11434',
    )
    ollama_model = fields.Char(
        string='Modello Ollama',
        config_parameter='maudal_maintenance_industry.ollama_model',
        default='deepseek-r1:1.5b',
        help='Modello Ollama installato sul server. DeepSeek-V4-Flash richiede molto spazio disco; '
             'su host piccoli usare deepseek-r1:1.5b (o 8b/14b se c\'e\' spazio). '
             'Esempi: deepseek-r1:1.5b, deepseek-v4-flash, frob/deepseek-v4-flash.',
    )
    ollama_timeout = fields.Integer(
        string='Timeout Ollama (secondi)',
        config_parameter='maudal_maintenance_industry.ollama_timeout',
        default=180,
    )
    ollama_similar_limit = fields.Integer(
        string='Max richieste simili',
        config_parameter='maudal_maintenance_industry.ollama_similar_limit',
        default=8,
    )
    ollama_auto_enabled = fields.Boolean(
        string='Prefill automatico AI (notturno/idle)',
        config_parameter='maudal_maintenance_industry.ollama_auto_enabled',
        default=True,
    )
    ollama_auto_batch = fields.Integer(
        string='Batch prefill AI',
        config_parameter='maudal_maintenance_industry.ollama_auto_batch',
        default=3,
    )
    ollama_night_start = fields.Integer(
        string='Inizio fascia notturna (ora)',
        config_parameter='maudal_maintenance_industry.ollama_night_start',
        default=22,
    )
    ollama_night_end = fields.Integer(
        string='Fine fascia notturna (ora)',
        config_parameter='maudal_maintenance_industry.ollama_night_end',
        default=6,
    )
    ollama_idle_minutes = fields.Integer(
        string='Minuti idle per prefill AI',
        config_parameter='maudal_maintenance_industry.ollama_idle_minutes',
        default=20,
    )

    @api.model
    def get_values(self):
        res = super().get_values()
        ICP = self.env['ir.config_parameter'].sudo()
        spare_ids = self._parse_ids(ICP.get_param('maudal_maintenance_industry.spare_notify_user_ids', '[]'))
        week_ids = self._parse_ids(ICP.get_param('maudal_maintenance_industry.weekly_report_user_ids', '[]'))
        res.update({
            'spare_notify_user_ids': [(6, 0, spare_ids)],
            'weekly_report_user_ids': [(6, 0, week_ids)],
        })
        return res

    def set_values(self):
        super().set_values()
        ICP = self.env['ir.config_parameter'].sudo()
        ICP.set_param(
            'maudal_maintenance_industry.spare_notify_user_ids',
            json.dumps(self.spare_notify_user_ids.ids[:3]),
        )
        ICP.set_param(
            'maudal_maintenance_industry.weekly_report_user_ids',
            json.dumps(self.weekly_report_user_ids.ids),
        )

    def action_test_ollama(self):
        self.ensure_one()
        url = self.ollama_url or 'http://127.0.0.1:11434'
        models = ollama_list_models(url, timeout=15)
        wanted = (self.ollama_model or '').strip()
        found = wanted in models or any(
            wanted and m.startswith(wanted.split(':')[0]) for m in models
        )
        msg = _('Ollama raggiungibile. Modelli: %s') % (
            ', '.join(models[:20]) or '(nessuno)'
        )
        if wanted and not found:
            msg += _(
                '\nAttenzione: "%s" non risulta in lista. Esegui: ollama pull %s'
            ) % (wanted, wanted)
        raise UserError(msg)

    @api.model
    def _parse_ids(self, raw):
        try:
            data = json.loads(raw or '[]')
            return [int(x) for x in data]
        except Exception:  # noqa: BLE001
            return []
