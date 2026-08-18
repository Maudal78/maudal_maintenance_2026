# -*- coding: utf-8 -*-
"""Migrazione merge: trasferisce ownership XML/ICP da maudal_maintenance_industry."""


def migrate(cr, version):
    # Parametri di sistema con prefisso vecchio modulo
    cr.execute(
        """
        UPDATE ir_config_parameter
           SET key = replace(key, 'maudal_maintenance_industry.', 'maudal_maintenance_industry.')
         WHERE key LIKE 'maudal_maintenance_industry.%'
           AND NOT EXISTS (
                SELECT 1 FROM ir_config_parameter p2
                 WHERE p2.key = replace(
                     ir_config_parameter.key,
                     'maudal_maintenance_industry.',
                     'maudal_maintenance_industry.'
                 )
           )
        """
    )

    # Sposta XML-ID senza conflitto di nome
    cr.execute(
        """
        UPDATE ir_model_data AS d
           SET module = 'maudal_maintenance_industry'
         WHERE module = 'maudal_maintenance_industry'
           AND NOT EXISTS (
                SELECT 1 FROM ir_model_data x
                 WHERE x.module = 'maudal_maintenance_industry'
                   AND x.name = d.name
           )
        """
    )

    # Dove c'è già lo stesso name nel modulo unificato, elimina il duplicato WBS
    # (il record dati resta; resta l'xmlid del modulo target).
    cr.execute(
        """
        DELETE FROM ir_model_data d
         WHERE d.module = 'maudal_maintenance_industry'
           AND EXISTS (
                SELECT 1 FROM ir_model_data x
                 WHERE x.module = 'maudal_maintenance_industry'
                   AND x.name = d.name
           )
        """
    )

    # Eventuali xmlid residui del vecchio modulo → unificato
    cr.execute(
        """
        UPDATE ir_model_data
           SET module = 'maudal_maintenance_industry'
         WHERE module = 'maudal_maintenance_industry'
        """
    )

    # Asset JS/CSS registrati sul vecchio nome modulo
    cr.execute(
        """
        UPDATE ir_asset
           SET path = replace(path, 'maudal_maintenance_industry/', 'maudal_maintenance_industry/')
         WHERE path LIKE 'maudal_maintenance_industry/%'
        """
    )
    cr.execute(
        """
        UPDATE ir_attachment
           SET url = replace(url, '/maudal_maintenance_industry/', '/maudal_maintenance_industry/')
         WHERE url LIKE '%/maudal_maintenance_industry/%'
        """
    )

    # Bridge WBS: lasciato installato vuoto; disinstallabile a mano dopo verifica.
    # Non impostare 'to remove' qui: evita cancellazioni aggressive in fase di merge.
