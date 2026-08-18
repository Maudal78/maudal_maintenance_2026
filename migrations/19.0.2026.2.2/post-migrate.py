# -*- coding: utf-8 -*-
def migrate(cr, version):
    """Pulisce stage legacy: solo Nuova/Programmata/Eseguita/Chiusa."""
    from odoo import api, SUPERUSER_ID

    env = api.Environment(cr, SUPERUSER_ID, {})
    env['maintenance.request']._ensure_only_maudal_stages()
