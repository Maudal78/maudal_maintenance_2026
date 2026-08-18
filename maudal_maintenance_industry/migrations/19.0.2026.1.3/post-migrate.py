# -*- coding: utf-8 -*-
def migrate(cr, version):
    """Ricalcola colori calendario in base al nuovo mapping stati."""
    cr.execute("""
        UPDATE maintenance_request
        SET color = CASE work_state
            WHEN 'new' THEN 2
            WHEN 'scheduled' THEN 1
            WHEN 'done' THEN 10
            WHEN 'closed' THEN 8
            ELSE COALESCE(color, 0)
        END
        WHERE work_state IS NOT NULL
    """)
