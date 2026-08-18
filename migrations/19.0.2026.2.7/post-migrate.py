# -*- coding: utf-8 -*-
"""Chiude il todo popup legacy (sostituito dal pulsante in scheda Apps)."""


def migrate(cr, version):
    cr.execute(
        """
        UPDATE ir_actions_todo AS t
           SET state = 'done'
          FROM ir_model_data AS d
         WHERE d.module = 'maudal_maintenance_industry'
           AND d.name = 'todo_maudal_data_install'
           AND d.model = 'ir.actions.todo'
           AND d.res_id = t.id
        """
    )
    cr.execute(
        """
        UPDATE ir_config_parameter
           SET value = 'done'
         WHERE key = 'maudal_maintenance_industry.ask_import_data'
        """
    )
