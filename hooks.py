# -*- coding: utf-8 -*-
import logging

from odoo import fields

_logger = logging.getLogger(__name__)

# code max 5 caratteri (limite stock.warehouse Odoo)
DEFAULT_WAREHOUSES = [
    ('ELET', 'Magazzino Elettrico'),
    ('MECC', 'Magazzino Meccanico'),
    ('PNEU', 'Magazzino Pneumatico'),
    ('IDRA', 'Magazzino Idraulico'),
    ('VITI', 'Magazzino Viti Processo'),
    ('CILI', 'Magazzino Cilindri'),
    ('RESI', 'Magazzino Resistenze Riscaldamento'),
]


def post_init_hook(env):
    _ensure_warehouses(env)
    _ensure_demo_stock(env)
    _ensure_user_passwords(env)
    _ensure_demo_requests(env)
    _ensure_cron_sunday_2359(env)
    _ensure_wbs_catalogs(env)
    try:
        env['maintenance.request']._ensure_only_maudal_stages()
    except Exception:  # noqa: BLE001
        _logger.exception('Stage cleanup failed')
    # I dati inclusi sono DEMO. Per personalizzazioni: maurilio.dalmasso@gmail.com
    # KPI: se esistono già OD (es. demo), ricostruisci tutte le settimane; altrimenti niente.
    try:
        if env['maintenance.request'].sudo().search_count([]):
            env['maintenance.kpi.week'].sudo().action_rebuild_history()
    except Exception:  # noqa: BLE001
        _logger.exception('KPI history rebuild failed')


def _ensure_cron_sunday_2359(env):
    """Prossima esecuzione: domenica 23:59 (KPI + report)."""
    from datetime import datetime, timedelta
    Cron = env['ir.cron'].sudo()
    now = fields.Datetime.now()
    # weekday: lun=0 ... dom=6
    days_ahead = (6 - now.weekday()) % 7
    target = (now + timedelta(days=days_ahead)).replace(
        hour=23, minute=59, second=0, microsecond=0,
    )
    if target <= now:
        target = target + timedelta(days=7)
    for xmlid in (
        'maudal_maintenance_industry.ir_cron_kpi_weekly_snapshot',
        'maudal_maintenance_industry.ir_cron_weekly_request_report',
    ):
        cron = env.ref(xmlid, raise_if_not_found=False)
        if cron:
            cron.write({'nextcall': fields.Datetime.to_string(target), 'active': True})


def _ensure_user_passwords(env):
    logins = {
        'demo.manager': 'password',
        'demo.tecnico': 'password',
        'demo.pianificatore': 'password',
        'demo.magazzino': 'password',
    }
    Users = env['res.users'].sudo()
    Group = env.ref('maintenance.group_equipment_manager', raise_if_not_found=False)
    user_ids = []
    for login, pwd in logins.items():
        user = Users.search([('login', '=', login)], limit=1)
        if user:
            user.write({'password': pwd})
            user_ids.append(user.id)
    if user_ids:
        ICP = env['ir.config_parameter'].sudo()
        import json
        ICP.set_param('maudal_maintenance_industry.spare_notify_user_ids', json.dumps(user_ids[:3]))
        ICP.set_param('maudal_maintenance_industry.weekly_report_user_ids', json.dumps(user_ids))


def _ensure_demo_requests(env):
    Request = env['maintenance.request'].sudo()
    Equipment = env['maintenance.equipment'].sudo()
    Product = env['product.product'].sudo()
    Spare = env['maintenance.spare.part'].sudo()
    if Request.search_count([('name', 'ilike', 'DEMO-MAUDAL-%')]):
        return
    machines = Equipment.search([('hierarchy_level', '=', '3')], limit=5) if 'hierarchy_level' in Equipment._fields else Equipment.search([], limit=5)
    if not machines:
        machines = Equipment.search([], limit=5)
    if not machines:
        return
    products = Product.search([('default_code', 'like', 'MAUDAL-SP-%')])
    types = ['corrective', 'preventive', 'improvement', 'new_plant', 'security', 'legal']
    states = ['new', 'scheduled', 'done', 'closed', 'scheduled']
    loc = env['stock.warehouse'].sudo().search([], limit=1).lot_stock_id
    for i, eq in enumerate(machines):
        req = Request.create({
            'name': 'DEMO-MAUDAL-%02d %s' % (i + 1, eq.name[:40]),
            'equipment_id': eq.id,
            'work_type': types[i % len(types)],
            'work_state': states[i % len(states)],
            'description': 'Intervento di test Maudal Maintenance Industry su %s' % eq.display_name,
            'schedule_date': fields.Datetime.now(),
            'maintenance_type': 'corrective' if types[i % len(types)] == 'corrective' else 'preventive',
        })
        if products and loc and req.work_state in ('done', 'scheduled'):
            prod = products[i % len(products)]
            spare = Spare.create({
                'request_id': req.id,
                'product_id': prod.id,
                'quantity': 1.0 + (i % 3),
                'location_id': loc.id,
                'notify_on_consume': False,
                'state': 'draft',
            })
            if req.work_state == 'done':
                try:
                    spare.action_confirm()
                    spare.action_done()
                except Exception:  # noqa: BLE001
                    _logger.exception('Demo spare consume skip')


def _ensure_warehouses(env):
    Warehouse = env['stock.warehouse'].sudo()
    company = env.company
    for code, name in DEFAULT_WAREHOUSES:
        wh = Warehouse.search([
            ('company_id', '=', company.id),
            '|', ('code', '=', code), ('name', '=', name),
        ], limit=1)
        if wh:
            vals = {}
            if wh.name != name:
                vals['name'] = name
            if wh.code != code and len(code) <= 5:
                # evita collisioni se il codice nuovo e' gia' usato
                clash = Warehouse.search([
                    ('code', '=', code),
                    ('company_id', '=', company.id),
                    ('id', '!=', wh.id),
                ], limit=1)
                if not clash:
                    vals['code'] = code
            if vals:
                try:
                    wh.write(vals)
                except Exception:  # noqa: BLE001
                    _logger.exception('Cannot update warehouse %s', name)
            continue
        try:
            Warehouse.create({
                'name': name,
                'code': code,
                'company_id': company.id,
            })
            _logger.info('Created warehouse %s', code)
        except Exception:  # noqa: BLE001
            _logger.exception('Cannot create warehouse %s', code)


def _ensure_demo_stock(env):
    """Giacenza iniziale sui prodotti demo se presenti."""
    Product = env['product.product'].sudo()
    Quant = env['stock.quant'].sudo()
    Warehouse = env['stock.warehouse'].sudo()
    demos = Product.search([('default_code', 'like', 'MAUDAL-SP-%')])
    if not demos:
        return
    wh = Warehouse.search([
        ('code', 'in', [c for c, _n in DEFAULT_WAREHOUSES]),
        ('company_id', '=', env.company.id),
    ], limit=1)
    if not wh:
        wh = Warehouse.search([('company_id', '=', env.company.id)], limit=1)
    if not wh:
        return
    loc = wh.lot_stock_id
    for product in demos:
        quant = Quant.search([
            ('product_id', '=', product.id),
            ('location_id', '=', loc.id),
        ], limit=1)
        if quant:
            continue
        try:
            Quant.with_context(inventory_mode=True).create({
                'product_id': product.id,
                'location_id': loc.id,
                'inventory_quantity': 50.0,
            }).action_apply_inventory()
        except Exception:  # noqa: BLE001
            try:
                Quant.create({
                    'product_id': product.id,
                    'location_id': loc.id,
                    'quantity': 50.0,
                })
            except Exception:  # noqa: BLE001
                _logger.exception('Stock init failed for %s', product.default_code)


def _ensure_wbs_catalogs(env):
    """Carica cataloghi WBS, categorie strutturali, default Area e icone (ex maudal_maintenance_industry)."""
    try:
        Category = env['maintenance.equipment.category']
        Category.ensure_structural_categories()
        Category.ensure_area_defaults()
        Template = env['equipment.structure.template']
        if not Template.search_count([('is_standard', '=', True)]):
            Template._load_standard_catalog_data()
        else:
            Category.ensure_area_defaults()
            Category.search([('wbs_icon', '=', False)]).action_assign_wbs_icon()
    except Exception:  # noqa: BLE001
        _logger.exception('WBS catalog init failed')
