# -*- coding: utf-8 -*-
"""Helper dominio prodotti stoccabili (Odoo 19: is_storable / legacy type=product)."""


def stockable_product_domain():
    """Domain per prodotti gestiti a magazzino (nativi stock)."""
    return ['|', ('is_storable', '=', True), ('type', '=', 'product')]


def prepare_storable_product_vals(env, name, default_code=False, company_id=False):
    """Valori create per un prodotto ricambio tracciato in inventario."""
    Product = env['product.product']
    vals = {
        'name': name,
        'default_code': default_code or False,
        'sale_ok': False,
        'purchase_ok': True,
    }
    if company_id:
        vals['company_id'] = company_id
    # Odoo 17+/19: Goods (consu) + Track Inventory
    if 'is_storable' in Product._fields:
        vals['type'] = 'consu'
        vals['is_storable'] = True
    elif 'type' in Product._fields:
        # Legacy: prodotto stoccabile
        vals['type'] = 'product'
    return vals
