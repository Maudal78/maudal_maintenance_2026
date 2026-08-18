# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import api, fields, models, _

from .maintenance_request import WORK_TYPE_SELECTION, WORK_TYPE_COLOR_HEX


class MaintenanceKpiWeek(models.Model):
    _name = 'maintenance.kpi.week'
    _description = 'KPI settimanale richieste per tipologia'
    _order = 'week_end desc, id desc'

    name = fields.Char(string='Settimana', required=True)
    week_start = fields.Date(required=True, index=True)
    week_end = fields.Date(required=True, index=True)
    company_id = fields.Many2one(
        'res.company', default=lambda self: self.env.company, required=True,
    )
    line_ids = fields.One2many('maintenance.kpi.week.line', 'week_id', string='Dettaglio')
    total_requests = fields.Integer(compute='_compute_totals', store=True)
    note = fields.Char()

    @api.depends('line_ids.quantity')
    def _compute_totals(self):
        for rec in self:
            rec.total_requests = sum(rec.line_ids.mapped('quantity'))

    @api.model
    def action_rebuild_history(self):
        """Ricostruisce gli snapshot KPI per tutte le settimane con richieste."""
        Request = self.env['maintenance.request']
        company = self.env.company

        def _kpi_date(req):
            if req.request_date:
                return req.request_date
            if req.schedule_date:
                return fields.Date.to_date(req.schedule_date)
            return False

        requests_all = Request.search([])
        dates = [_kpi_date(r) for r in requests_all]
        dates = [d for d in dates if d]
        if not dates:
            return True
        self.search([('company_id', '=', company.id)]).unlink()
        dmin, dmax = min(dates), max(dates)
        week_start = dmin - timedelta(days=dmin.weekday())
        color_map = WORK_TYPE_COLOR_HEX
        Line = self.env['maintenance.kpi.week.line']
        cur = week_start
        while cur <= dmax:
            week_end = cur + timedelta(days=6)
            counts = {key: 0 for key, _label in WORK_TYPE_SELECTION}
            for req in requests_all:
                d = _kpi_date(req)
                if not d or d < cur or d > week_end:
                    continue
                if 'company_id' in Request._fields and req.company_id and req.company_id != company:
                    continue
                if req.work_type in counts:
                    counts[req.work_type] += 1
            total = sum(counts.values())
            if total:
                week = self.create({
                    'name': _('Settimana %s → %s') % (cur, week_end),
                    'week_start': cur,
                    'week_end': week_end,
                    'note': _('Ricostruito da storico'),
                    'company_id': company.id,
                })
                seq = 10
                for wtype, _label in WORK_TYPE_SELECTION:
                    qty = counts.get(wtype, 0)
                    Line.create({
                        'week_id': week.id,
                        'work_type': wtype,
                        'quantity': qty,
                        'ratio': (qty / float(total)) * 100.0,
                        'color_hex': color_map.get(wtype, '#95a5a6'),
                        'sequence': seq,
                    })
                    seq += 10
            cur = cur + timedelta(days=7)
        self.env['maintenance.kpi.asset.cost'].action_refresh()
        return True

    @api.model
    def action_snapshot_current_week(self, simulate=False):
        """Crea/aggiorna snapshot KPI della settimana (domenica 23:59)."""
        today = fields.Date.context_today(self)
        weekday = today.weekday()
        week_start = today - timedelta(days=weekday)
        week_end = week_start + timedelta(days=6)
        name = _('Settimana %s → %s') % (week_start, week_end)
        week = self.search([
            ('week_start', '=', week_start),
            ('company_id', '=', self.env.company.id),
        ], limit=1)
        if not week:
            week = self.create({
                'name': name,
                'week_start': week_start,
                'week_end': week_end,
                'note': _('Simulazione') if simulate else _('Snapshot automatico'),
            })
        else:
            week.line_ids.unlink()
            week.write({'name': name, 'note': _('Aggiornato %s') % fields.Datetime.now()})

        Request = self.env['maintenance.request']
        domain = [
            ('request_date', '>=', week_start),
            ('request_date', '<=', week_end),
        ]
        if 'company_id' in Request._fields:
            domain.append(('company_id', '=', self.env.company.id))
        requests = Request.search(domain)
        counts = {key: 0 for key, _label in WORK_TYPE_SELECTION}
        for req in requests:
            if req.work_type in counts:
                counts[req.work_type] += 1

        if simulate and not any(counts.values()):
            counts = {
                'corrective': 4,
                'preventive': 9,
                'improvement': 3,
                'new_plant': 1,
                'security': 2,
                'legal': 2,
            }
            week.note = _('Simulazione prima settimana (demo)')

        Line = self.env['maintenance.kpi.week.line']
        color_map = WORK_TYPE_COLOR_HEX
        seq = 10
        total = sum(counts.values()) or 1
        for wtype, _label in WORK_TYPE_SELECTION:
            qty = counts.get(wtype, 0)
            Line.create({
                'week_id': week.id,
                'work_type': wtype,
                'quantity': qty,
                'ratio': (qty / float(total)) * 100.0,
                'color_hex': color_map.get(wtype, '#95a5a6'),
                'sequence': seq,
            })
            seq += 10
        # refresh asset costs too
        self.env['maintenance.kpi.asset.cost'].action_refresh()
        return True


class MaintenanceKpiWeekLine(models.Model):
    _name = 'maintenance.kpi.week.line'
    _description = 'Riga KPI tipologia/settimana'
    _order = 'sequence, id'

    week_id = fields.Many2one('maintenance.kpi.week', required=True, ondelete='cascade')
    work_type = fields.Selection(WORK_TYPE_SELECTION, string='Tipo manutenzione', required=True)
    quantity = fields.Integer(string='Quantità', required=True, default=0)
    ratio = fields.Float(string='% su totale', digits=(16, 2))
    color_hex = fields.Char(string='Colore')
    sequence = fields.Integer(default=10)
    week_end = fields.Date(related='week_id.week_end', store=True)
    week_name = fields.Char(related='week_id.name', store=True)


class MaintenanceKpiAssetCost(models.Model):
    _name = 'maintenance.kpi.asset.cost'
    _description = 'KPI spese ricambi per macchinario (L3)'
    _order = 'total_cost desc'

    equipment_id = fields.Many2one('maintenance.equipment', string='Macchinario', required=True, ondelete='cascade')
    equipment_name = fields.Char(string='Nome')
    hierarchy_code = fields.Char(string='Codice WBS')
    total_cost = fields.Float(string='Spesa ricambi', digits=(16, 2))
    spare_count = fields.Integer(string='N. scarichi')
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)

    @api.model
    def action_refresh(self):
        """Ricalcola spese ricambi aggregate sul macchinario L3 (o radice utile)."""
        self.search([]).unlink()
        Equipment = self.env['maintenance.equipment']
        Spare = self.env['maintenance.spare.part']
        machines = Equipment.search([])
        if 'hierarchy_level' in Equipment._fields:
            machines = Equipment.search([('hierarchy_level', '=', '3')])
            if not machines:
                machines = Equipment.search([])
        vals_list = []
        for eq in machines:
            # include costi figli sotto questo nodo
            if 'hierarchy_level' in Equipment._fields:
                nodes = Equipment.search([('id', 'child_of', eq.id)])
            else:
                nodes = eq
            spares = Spare.search([
                ('equipment_id', 'in', nodes.ids),
                ('state', '=', 'done'),
            ])
            total = sum(
                (s.quantity or 0.0) * (s.product_id.standard_price or 0.0) for s in spares
            )
            vals_list.append({
                'equipment_id': eq.id,
                'equipment_name': eq.name,
                'hierarchy_code': getattr(eq, 'hierarchy_code', False) or False,
                'total_cost': total,
                'spare_count': len(spares),
                'company_id': self.env.company.id,
            })
        if vals_list:
            self.create(vals_list)
        return True
