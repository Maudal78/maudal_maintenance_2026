# -*- coding: utf-8 -*-
def migrate(cr, version):
    cr.execute("""
        ALTER TABLE maintenance_request
        ADD COLUMN IF NOT EXISTS state_color_hex VARCHAR
    """)
    cr.execute("""
        UPDATE maintenance_request
        SET
            color = CASE work_state
                WHEN 'new' THEN 2
                WHEN 'scheduled' THEN 1
                WHEN 'done' THEN 10
                WHEN 'closed' THEN 8
                ELSE COALESCE(color, 0)
            END,
            state_color_hex = CASE work_state
                WHEN 'new' THEN '#e74c3c'
                WHEN 'scheduled' THEN '#5dade2'
                WHEN 'done' THEN '#27ae60'
                WHEN 'closed' THEN '#95a5a6'
                ELSE '#5dade2'
            END
        WHERE work_state IS NOT NULL
    """)
