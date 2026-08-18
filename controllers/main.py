# -*- coding: utf-8 -*-
import json
from urllib.parse import quote

from odoo import http, _
from odoo.http import request


class MaudalEquipmentQrController(http.Controller):
    """QR asset → apre form nuova richiesta di lavoro con asset precompilato."""

    @http.route(
        [
            '/maudal/qr/<int:equipment_id>',
            '/maudal/qr/id/<int:equipment_id>',
            '/maudal/qr/code/<string:unique_code>',
        ],
        type='http',
        auth='user',
        website=False,
    )
    def open_work_request(self, equipment_id=None, unique_code=None, **kwargs):
        Equipment = request.env['maintenance.equipment'].sudo()
        if unique_code:
            equipment = Equipment.search([('unique_code', '=', unique_code)], limit=1)
        else:
            equipment = Equipment.browse(equipment_id)
        if not equipment.exists():
            return request.not_found()

        action = request.env.ref(
            'maintenance.hr_equipment_request_action',
            raise_if_not_found=False,
        )
        title = _('Intervento su %s') % (
            equipment.unique_code or equipment.name or equipment.display_name
        )
        if equipment.name and equipment.unique_code:
            title = _('Intervento su %s — %s') % (equipment.unique_code, equipment.name)

        context = {
            'default_equipment_id': equipment.id,
            'default_name': title,
            'default_maintenance_type': 'corrective',
            'default_work_type': 'corrective',
            'default_work_state': 'new',
            'default_description': equipment.note or False,
        }
        ctx_enc = quote(json.dumps(context), safe='')
        action_part = ('action=%s&' % action.id) if action else ''
        # Hash URL backend Odoo (login già richiesto da auth=user)
        url = '/web#%smodel=maintenance.request&view_type=form&context=%s' % (
            action_part, ctx_enc,
        )
        return request.redirect(url)
