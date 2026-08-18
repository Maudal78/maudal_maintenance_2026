# -*- coding: utf-8 -*-
"""Riapre una sola volta il todo di import dati (upgrade da 2.5 → 2.6)."""


def migrate(cr, version):
    cr.execute(
        """
        UPDATE ir_actions_todo AS t
           SET state = 'open'
          FROM ir_model_data AS d
         WHERE d.module = 'maudal_maintenance_industry'
           AND d.name = 'todo_maudal_data_install'
           AND d.model = 'ir.actions.todo'
           AND d.res_id = t.id
        """
    )
