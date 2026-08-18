# -*- coding: utf-8 -*-
"""Definizioni WBS standard per industria manifatturiera / produzione / stabilimento."""

from .equipment_category import AREA_DEFAULT_CHILDREN

_LETTERS = list('ABCDEFGHIJKLMNOPQRSTUVWXYZ')


def _organo(name, children=None, code_suffix=None, note=None, category=None):
    return {
        'name': name,
        'level': '4',
        'category': category or name,
        'code_suffix': code_suffix,
        'note': note,
        'children': children or [],
    }


def _part(name, children=None, category=None, note=None):
    return {
        'name': name,
        'level': '5',
        'category': category or name,
        'note': note,
        'children': children or [],
    }


def _ricambio(name, category=None):
    return {
        'name': name,
        'level': '6',
        'category': category or 'Ricambi generici',
        'children': [],
    }


def _process_unit(letter):
    return _organo(
        'Unita processo %s' % letter,
        children=[
            _part('Cilindro e vite', children=[
                _ricambio('Vite alimentazione'),
                _ricambio('Cilindro nitrurato'),
                _ricambio('Boccola alimentazione'),
            ]),
            _part('Gruppo motore-riduttore', children=[
                _ricambio('Motore AC'),
                _ricambio('Riduttore'),
                _ricambio('Giunto elastico'),
                _ricambio('Cinghia / puleggia'),
            ]),
            _part('Resistenze riscaldamento', children=[
                _ricambio('Resistenza fascia ceramica'),
                _ricambio('Termocoppia tipo J/K'),
                _ricambio('Isolamento termico'),
            ]),
            _part('Raffreddamento cilindro', children=[
                _ricambio('Ventola raffreddamento'),
                _ricambio('Elettrovalvola acqua'),
                _ricambio('Sensore portata'),
            ]),
            _part('Tramoggia e dosaggio', children=[
                _ricambio('Tramoggia'),
                _ricambio('Livello materiale'),
                _ricambio('Miscelatore / dosatore'),
            ]),
            _part('Quadro potenza unita processo', children=[
                _ricambio('Inverter'),
                _ricambio('Contattore'),
                _ricambio('Relè termico'),
            ]),
        ],
    )


def _cambiafiltro(letter):
    return _organo(
        'Cambiafiltro %s' % letter,
        children=[
            _part('Corpo cambiafiltro', children=[
                _ricambio('Piastre filtro'),
                _ricambio('Rete filtrante'),
                _ricambio('Guarnizioni alta temperatura'),
            ]),
            _part('Attuatore idraulico', children=[
                _ricambio('Cilindro idraulico'),
                _ricambio('Centralina olio'),
                _ricambio('Manometro'),
            ]),
            _part('Riscaldamento zona filtro', children=[
                _ricambio('Resistenze'),
                _ricambio('Sonda temperatura'),
            ]),
        ],
    )


def _blow_downstream():
    return [
        _organo('Gabbia calibrazione / Cage', children=[
            _part('Gabbia regolabile', children=[
                _ricambio('Rulli guida'),
                _ricambio('Cuscinetti gabbia'),
                _ricambio('Attuatori regolazione'),
            ]),
            _part('Sensori diametro prodotto'),
        ]),
        _organo('Anello di raffreddamento aria', children=[
            _part('Anello primario', children=[
                _ricambio('Ugelli aria'),
                _ricambio('Guarnizioni anello'),
            ]),
            _part('Soffianti', children=[
                _ricambio('Soffiante principale'),
                _ricambio('Filtro aspirazione'),
                _ricambio('Inverter soffiante'),
            ]),
            _part('Scambiatore / chiller aria'),
        ]),
        _organo('Calandra / nip rolls', children=[
            _part('Rulli pinch', children=[
                _ricambio('Rivestimento rullo'),
                _ricambio('Cuscinetti rullo'),
            ]),
            _part('Attuazione pneumatica'),
        ]),
        _organo('Traino', children=[
            _part('Rulli traino', children=[
                _ricambio('Motore traino'),
                _ricambio('Encoder linea'),
            ]),
            _part('Trasmissione'),
        ]),
        _organo('Allineatore / Guidatrice nastro', children=[
            _part('Telaio allineatore'),
            _part('Attuatori edge guide', children=[
                _ricambio('Motore brushless'),
                _ricambio('Sensore bordo'),
            ]),
        ]),
        _organo('Diagonali / collasso prodotto', children=[
            _part('Telaio diagonali'),
            _part('Rulli collasso'),
        ]),
        _organo('Avvolgitore', children=[
            _part('Mandrini avvolgimento', children=[
                _ricambio('Mandrino pneumatico'),
                _ricambio('Testa mandrino'),
            ]),
            _part('Motori avvolgimento'),
            _part('Sistema taglio / cambio bobina'),
            _part('Misura metraggio'),
        ]),
        _organo('Rulli di percorso'),
        _organo('Quadro elettrico linea', children=[
            _part('PLC e I/O'),
            _part('Azionamenti'),
            _part('Sicurezze'),
        ]),
        _organo('Impianto idraulico / pneumatico'),
        _organo('Spese generali linea', children=[
            _part('Lubrificanti e grassi'),
            _part('Materiale di consumo manutenzione'),
            _part('Sicurezza e DPI linea'),
        ]),
    ]


def _production_line_template(n_layers, sequence):
    letters = _LETTERS[:n_layers]
    label = 'Monostrato (1 strato)' if n_layers == 1 else '%s Strati' % n_layers
    children = [_process_unit(L) for L in letters]
    if n_layers == 1:
        children.append(_organo('Testa di produzione', children=[
            _part('Die'),
            _part('Mandrino'),
            _part('Riscaldamento testa'),
        ]))
    else:
        children.append(_organo('Testa multi-layer %s strati' % n_layers, children=[
            _part('Corpo testa / die', children=[
                _ricambio('Inserti die'),
                _ricambio('Flangia testa'),
                _ricambio('Guarnizioni die'),
            ]),
            _part('Mandrini / distributor'),
            _part('Riscaldamento testa'),
            _part('Spese generali testa'),
        ]))
    children.extend(_cambiafiltro(L) for L in letters)
    children.extend(_blow_downstream())
    return {
        'code': 'EXT-BLOW-%sL' % n_layers,
        'name': 'Linea produzione %s' % label,
        'category_name': 'Linea produzione %s' % label,
        'industry': 'production',
        'hierarchy_level': '3',
        'sequence': sequence,
        'description': (
            'WBS linea produzione a %s strato/i: unita processo, testa, filtri, '
            'raffreddamento, avvolgimento.'
        ) % n_layers,
        'children': children,
    }


STANDARD_STRUCTURES = [
    # ==================================================================
    # MULTI STABILIMENTO + AREE
    # ==================================================================
    {
        'code': 'SITE-MULTI',
        'name': 'Struttura Azienda → Stabilimenti → Aree',
        'category_name': 'Azienda',
        'industry': 'facility',
        'hierarchy_level': '0',
        'sequence': 1,
        'description': (
            'WBS aziendale: Stabilimento (L1) e sotto di esso le Aree (L2) '
            'es. Produzione, Trafile, Produzione, Packaging. '
            'Le Aree possono anche essere create direttamente sotto Azienda '
            '(vedi template Aree sotto Azienda).'
        ),
        'children': [
            {
                'name': 'Stabilimento Nord',
                'level': '1',
                'category': 'Stabilimento',
                'children': [
                    {
                        'name': 'Area Produzione',
                        'level': '2',
                        'category': 'Area',
                        'children': list(AREA_DEFAULT_CHILDREN),
                    },
                    {
                        'name': 'Area Trafile',
                        'level': '2',
                        'category': 'Area',
                        'children': list(AREA_DEFAULT_CHILDREN),
                    },
                    {
                        'name': 'Area Produzione',
                        'level': '2',
                        'category': 'Area',
                        'children': list(AREA_DEFAULT_CHILDREN),
                    },
                    {
                        'name': 'Area Packaging',
                        'level': '2',
                        'category': 'Area',
                        'children': list(AREA_DEFAULT_CHILDREN),
                    },
                    {
                        'name': 'Area Ribobinatura',
                        'level': '2',
                        'category': 'Area',
                        'children': list(AREA_DEFAULT_CHILDREN),
                    },
                    {
                        'name': 'Area Magazzino MP/PF',
                        'level': '2',
                        'category': 'Area',
                        'children': list(AREA_DEFAULT_CHILDREN),
                    },
                    {
                        'name': 'Area Carico / Scarico',
                        'level': '2',
                        'category': 'Area',
                        'children': list(AREA_DEFAULT_CHILDREN),
                    },
                    {
                        'name': 'Area Officina',
                        'level': '2',
                        'category': 'Area',
                        'children': list(AREA_DEFAULT_CHILDREN),
                    },
                    {
                        'name': 'Area Laboratorio Qualita',
                        'level': '2',
                        'category': 'Area',
                        'children': list(AREA_DEFAULT_CHILDREN),
                    },
                ],
            },
            {
                'name': 'Stabilimento Sud',
                'level': '1',
                'category': 'Stabilimento',
                'children': [
                    {
                        'name': 'Area Produzione',
                        'level': '2',
                        'category': 'Area',
                        'children': list(AREA_DEFAULT_CHILDREN),
                    },
                    {
                        'name': 'Area Logistica',
                        'level': '2',
                        'category': 'Area',
                        'children': list(AREA_DEFAULT_CHILDREN),
                    },
                    {
                        'name': 'Area Packaging',
                        'level': '2',
                        'category': 'Area',
                        'children': list(AREA_DEFAULT_CHILDREN),
                    },
                ],
            },
        ],
    },
    {
        'code': 'SITE-AREE-AZIENDA',
        'name': 'Aree direttamente sotto Azienda (senza Stabilimento)',
        'category_name': 'Azienda',
        'industry': 'facility',
        'hierarchy_level': '0',
        'sequence': 2,
        'description': (
            'Le Aree (L2) possono essere figlie dirette dell\'Azienda (L0), '
            'senza Stabilimento intermedio: Trafile, Produzione, Produzione, Packaging, ecc.'
        ),
        'children': [
            {
                'name': 'Area Produzione',
                'level': '2',
                'category': 'Area',
                'children': list(AREA_DEFAULT_CHILDREN),
            },
            {
                'name': 'Area Trafile',
                'level': '2',
                'category': 'Area',
                'children': list(AREA_DEFAULT_CHILDREN),
            },
            {
                'name': 'Area Produzione',
                'level': '2',
                'category': 'Area',
                'children': list(AREA_DEFAULT_CHILDREN),
            },
            {
                'name': 'Area Packaging',
                'level': '2',
                'category': 'Area',
                'children': list(AREA_DEFAULT_CHILDREN),
            },
            {
                'name': 'Area Ribobinatura',
                'level': '2',
                'category': 'Area',
                'children': list(AREA_DEFAULT_CHILDREN),
            },
            {
                'name': 'Area Logistica',
                'level': '2',
                'category': 'Area',
                'children': list(AREA_DEFAULT_CHILDREN),
            },
            {
                'name': 'Area Esterna / Piazzale',
                'level': '2',
                'category': 'Area',
                'children': list(AREA_DEFAULT_CHILDREN),
            },
        ],
    },

    # ==================================================================
    # LINEE PRODUZIONE 1 / 3 / 5 / 7 / 9
    # ==================================================================
    _production_line_template(1, 10),
    _production_line_template(3, 11),
    _production_line_template(5, 12),
    _production_line_template(7, 13),
    _production_line_template(9, 14),

    # ==================================================================
    # ALTRE LINEE PRODUZIONE
    # ==================================================================
    {
        'code': 'EXT-FLATDIE',
        'name': 'Linea produzione a Testa Piana (Flat Die)',
        'category_name': 'Linea produzione Testa Piana',
        'industry': 'production',
        'hierarchy_level': '3',
        'sequence': 20,
        'description': 'Produzione lastra a testa piana con calandra e avvolgimento.',
        'children': [
            _process_unit('A'),
            _process_unit('B'),
            _organo('Testa piana / flat die', children=[
                _part('Lip die / labbra', children=[
                    _ricambio('Inserti labbra'),
                    _ricambio('Viti regolazione gap'),
                ]),
                _part('Riscaldamento die'),
                _part('Blocco feedblock (se coproduzione)'),
            ]),
            _cambiafiltro('A'),
            _organo('Calandra raffreddamento', children=[
                _part('Rulli calandra'),
                _part('Circuito acqua rulli'),
                _part('Gap e pressione'),
            ]),
            _organo('Traino / haul-off'),
            _organo('Allineatore'),
            _organo('Trattamento corona (opzionale)', children=[
                _part('Generatore corona'),
                _part('Elettrodo'),
                _part('Rullo trattamento'),
            ]),
            _organo('Avvolgitore'),
            _organo('Rulli percorso'),
            _organo('Quadro elettrico'),
            _organo('Spese generali linea'),
        ],
    },
    {
        'code': 'EXT-COATING',
        'name': 'Linea produzione e Coating',
        'category_name': 'Linea produzione Coating',
        'industry': 'production',
        'hierarchy_level': '3',
        'sequence': 21,
        'description': 'Produzione con stazione di coating / laminazione su supporto.',
        'children': [
            _process_unit('A'),
            _organo('Testa di coating / die', children=[
                _part('Die coating'),
                _part('Riscaldamento'),
            ]),
            _cambiafiltro('A'),
            _organo('Svolgitore supporto', children=[
                _part('Mandrino svolgitore'),
                _part('Freno tensione'),
            ]),
            _organo('Stazione primer / trattamento', children=[
                _part('Trattamento corona'),
                _part('Applicatore primer'),
            ]),
            _organo('Nip di laminazione', children=[
                _part('Rulli nip'),
                _part('Attuazione pressione'),
            ]),
            _organo('Raffreddamento post-coating'),
            _organo('Traino'),
            _organo('Avvolgitore prodotto finito'),
            _organo('Quadro e tension control'),
            _organo('Spese generali coating'),
        ],
    },
    {
        'code': 'EXT-CAST',
        'name': 'Linea colata continua',
        'category_name': 'Linea produzione Cast',
        'industry': 'production',
        'hierarchy_level': '3',
        'sequence': 22,
        'description': 'Linea colata: testa piana, raffreddamento, avvolgimento.',
        'children': [
            _process_unit('A'),
            _process_unit('B'),
            _process_unit('C'),
            _organo('Testa cast / flat die', children=[
                _part('Die'),
                _part('Feedblock'),
                _part('Riscaldamento'),
            ]),
            _cambiafiltro('A'),
            _cambiafiltro('B'),
            _cambiafiltro('C'),
            _organo('Chill roll / rulli raffreddamento', children=[
                _part('Chill roll primario'),
                _part('Circuito acqua gelida'),
                _part('Vacuum / air knife pinning'),
            ]),
            _organo('Traino'),
            _organo('Allineatore'),
            _organo('Trattamento corona'),
            _organo('Avvolgitore'),
            _organo('Rulli'),
            _organo('Quadro elettrico'),
            _organo('Spese generali cast'),
        ],
    },
    {
        'code': 'EXT-MIXING',
        'name': 'Reparto Compounding / Dosaggio Materiali',
        'category_name': 'Compounding e Dosaggio',
        'industry': 'production',
        'hierarchy_level': '3',
        'sequence': 40,
        'children': [
            _organo('Silos materia prima', children=[
                _part('Silo PE'),
                _part('Silo PP'),
                _part('Silo masterbatch'),
                _part('Valvole e filtri silo'),
            ]),
            _organo('Trasporto pneumatico'),
            _organo('Dosatori gravimetrici', children=[
                _part('Tramoggia pesata'),
                _part('Celle di carico'),
                _part('Vite dosatrice'),
            ]),
            _organo('Miscelatore'),
            _organo('Essiccatori / deumidificatori'),
            _organo('Spese generali compounding'),
        ],
    },

    # ==================================================================
    # RIBOBINATURA
    # ==================================================================
    {
        'code': 'REW-SLIT',
        'name': 'Ribobinatrice / Taglierina (Slitter Rewinder)',
        'category_name': 'Ribobinatrice Slitter',
        'industry': 'rewinding',
        'hierarchy_level': '3',
        'sequence': 10,
        'children': [
            _organo('Svolgitore madre', children=[
                _part('Mandrino svolgitore'),
                _part('Freno / tension control'),
                _part('Sollevamento bobina'),
            ]),
            _organo('Gruppo taglio', children=[
                _part('Albero lame circolari', children=[
                    _ricambio('Lama circolare'),
                    _ricambio('Controcoltello'),
                ]),
                _part('Lame rasoio / razor'),
                _part('Aspirazione sfridi'),
            ]),
            _organo('Rulli percorso'),
            _organo('Allineatore web guide'),
            _organo('Avvolgitore bobine figlie'),
            _organo('Traino / nip'),
            _organo('Quadro e automazione'),
            _organo('Spese generali ribobinatrice'),
        ],
    },
    {
        'code': 'REW-DOCTOR',
        'name': 'Doctor Machine / Ribobinatrice ispezione',
        'category_name': 'Doctor Machine',
        'industry': 'rewinding',
        'hierarchy_level': '3',
        'sequence': 20,
        'children': [
            _organo('Svolgitore'),
            _organo('Stazione ispezione ottica', children=[
                _part('Telecamere'),
                _part('Illuminazione'),
                _part('Software vision'),
            ]),
            _organo('Stazione riparazione / splicing'),
            _organo('Contatore metri / stampante etichette'),
            _organo('Avvolgitore'),
            _organo('Quadro elettrico'),
            _organo('Spese generali'),
        ],
    },
    {
        'code': 'REW-CORE',
        'name': 'Taglia Anime / Core Cutter',
        'category_name': 'Taglio Anime',
        'industry': 'rewinding',
        'hierarchy_level': '3',
        'sequence': 30,
        'children': [
            _organo('Caricatore anime lunghe'),
            _organo('Unità di taglio', children=[
                _part('Lame', children=[_ricambio('Lama taglio anime')]),
                _part('Motore avanzamento'),
                _part('Sistema misura lunghezza'),
            ]),
            _organo('Scarico e magazzino anime'),
            _organo('Quadro'),
            _organo('Spese generali'),
        ],
    },

    # ==================================================================
    # CONFEZIONAMENTO / FINE LINEA
    # ==================================================================
    {
        'code': 'PKG-BAG',
        'name': 'Linea Confezionamento Sacchetti / Buste',
        'category_name': 'Linea Sacchetti',
        'industry': 'packaging',
        'hierarchy_level': '3',
        'sequence': 10,
        'children': [
            _organo('Svolgitore nastro'),
            _organo('Gruppo formatura'),
            _organo('Saldatura longitudinale'),
            _organo('Saldatura trasversale / taglio'),
            _organo('Dosaggio prodotto'),
            _organo('Trasporto e scarico'),
            _organo('Stampante / marcatore lotto'),
            _organo('Quadro e PLC'),
            _organo('Spese generali confezionamento'),
        ],
    },
    {
        'code': 'PKG-SHRINK',
        'name': 'Linea Fardellatrice / Shrink',
        'category_name': 'Fardellatrice Shrink',
        'industry': 'packaging',
        'hierarchy_level': '3',
        'sequence': 20,
        'children': [
            _organo('Ingresso prodotti / collazione'),
            _organo('Svolgitore nastro shrink'),
            _organo('Stazione saldatura / taglio'),
            _organo('Tunnel di termoretrazione'),
            _organo('Uscita e raffreddamento'),
            _organo('Quadro elettrico'),
            _organo('Spese generali'),
        ],
    },
    {
        'code': 'PKG-PALLET',
        'name': 'Avvolgitore Pallet / Stretch Hood',
        'category_name': 'Avvolgitore Pallet',
        'industry': 'packaging',
        'hierarchy_level': '3',
        'sequence': 30,
        'children': [
            _organo('Piattaforma / rulliera pallet'),
            _organo('Braccio / anello avvolgimento', children=[
                _part('Motore rotazione'),
                _part('Carrello materiale'),
                _part('Freno pre-stretch'),
            ]),
            _organo('Svolgitore bobina stretch'),
            _organo('Taglio e saldatura coda'),
            _organo('Sensori altezza carico'),
            _organo('Quadro'),
            _organo('Spese generali'),
        ],
    },
    {
        'code': 'PKG-PRINT',
        'name': 'Linea Stampa Flessografica',
        'category_name': 'Stampa Flessografica',
        'industry': 'packaging',
        'hierarchy_level': '3',
        'sequence': 40,
        'children': [
            _organo('Svolgitore'),
            _organo('Gruppi stampa (colori)'),
            _organo('Essiccazione / forno'),
            _organo('Registro colore / vision'),
            _organo('Avvolgitore'),
            _organo('Quadro'),
            _organo('Spese generali stampa'),
        ],
    },
    {
        'code': 'PKG-SCRAP',
        'name': 'Pressa Scarti / Compattatore',
        'category_name': 'Pressa Scarti',
        'industry': 'packaging',
        'hierarchy_level': '3',
        'sequence': 50,
        'description': 'Pressa per compattazione scarti e imballi.',
        'children': [
            _organo('Camera di pressatura', children=[
                _part('Piastra pressante'),
                _part('Cilindri idraulici'),
                _part('Guide e usure'),
            ]),
            _organo('Centralina idraulica', children=[
                _part('Pompa'),
                _part('Olio idraulico'),
                _part('Filtri'),
            ]),
            _organo('Porta / bloccaggi sicurezza'),
            _organo('Sistema legatura balle (opzionale)'),
            _organo('Quadro elettrico'),
            _organo('Spese generali pressa'),
        ],
    },

    # ==================================================================
    # LOGISTICA / FLOTTA / TRASPORTI
    # ==================================================================
    {
        'code': 'LOG-FORKLIFT',
        'name': 'Carrello Elevatore (unità flotta)',
        'category_name': 'Carrello Elevatore',
        'industry': 'logistics',
        'hierarchy_level': '3',
        'sequence': 10,
        'description': (
            'Creare N volte sotto l\'Area/Stabilimento di posizione '
            'per mappare la flotta multi-sito.'
        ),
        'children': [
            _organo('Mast e forche', children=[
                _ricambio('Catene sollevamento'),
                _ricambio('Rulli mast'),
                _ricambio('Forche'),
                _ricambio('Cilindri idraulici'),
            ]),
            _organo('Impianto idraulico', children=[
                _ricambio('Pompa idraulica'),
                _ricambio('Olio idraulico'),
                _ricambio('Filtri olio'),
            ]),
            _organo('Motore / batteria', children=[
                _part('Motore termico o elettrico'),
                _part('Batteria trazione (se elettrico)', children=[
                    _ricambio('Elementi batteria'),
                    _ricambio('Caricabatterie'),
                ]),
            ]),
            _organo('Trasmissione e freni'),
            _organo('Impianto elettrico / luci'),
            _organo('Pneumatici / ruote'),
            _organo('Sicurezze (cicalino, cintura, blue spot)'),
            _organo('Posizione operativa', note='Stabilimento / Area assegnata'),
            _organo('Spese generali carrello'),
        ],
    },
    {
        'code': 'LOG-FORK-FLEET',
        'name': 'Flotta Carrelli Elevatori (contenitore)',
        'category_name': 'Flotta Carrelli',
        'industry': 'logistics',
        'hierarchy_level': '3',
        'sequence': 11,
        'children': [
            _organo('Gestione flotta', children=[
                _part('Piano manutenzioni periodiche'),
                _part('Scadenze revisioni / CPI'),
                _part('Assegnazione posizioni multi-stabilimento'),
            ]),
            _organo('Ricambi comuni flotta'),
            _organo('Spese generali flotta'),
        ],
    },
    {
        'code': 'LOG-CAR',
        'name': 'Auto Aziendale',
        'category_name': 'Auto Aziendale',
        'industry': 'logistics',
        'hierarchy_level': '3',
        'sequence': 20,
        'children': [
            _organo('Motore / powertrain', children=[
                _ricambio('Filtro olio'),
                _ricambio('Filtro aria'),
                _ricambio('Cinghia servizi'),
            ]),
            _organo('Trasmissione'),
            _organo('Impianto frenante'),
            _organo('Sospensioni e sterzo'),
            _organo('Impianto elettrico', children=[
                _ricambio('Batteria'),
                _ricambio('Alternatore'),
            ]),
            _organo('Pneumatici e ruote'),
            _organo('Carrozzeria / telaio'),
            _organo('Documentazione / revisione / assicurazione'),
            _organo('Spese generali mezzo'),
        ],
    },
    {
        'code': 'LOG-VAN',
        'name': 'Camioncino / Furgone Trasporti e Spole',
        'category_name': 'Camioncino Aziendale',
        'industry': 'logistics',
        'hierarchy_level': '3',
        'sequence': 21,
        'description': 'Mezzo per trasporti interni/esterni e movimentazione spole.',
        'children': [
            _organo('Motore / powertrain'),
            _organo('Trasmissione'),
            _organo('Impianto frenante'),
            _organo('Cassone / pianale / sponde'),
            _organo('Attrezzatura carico spole', children=[
                _part('Gancio / cinghie'),
                _part('Supporti spole'),
            ]),
            _organo('Pneumatici e ruote'),
            _organo('Impianto elettrico'),
            _organo('Documentazione / revisione'),
            _organo('Posizione / deposito assegnato'),
            _organo('Spese generali mezzo'),
        ],
    },
    {
        'code': 'LOG-RAMP',
        'name': 'Rampa di Carico Container',
        'category_name': 'Rampa Carico Container',
        'industry': 'logistics',
        'hierarchy_level': '3',
        'sequence': 30,
        'children': [
            _organo('Struttura rampa / ponte', children=[
                _part('Piastra di carico'),
                _part('Cerniere e perni'),
                _part('Parapetti / stop ruota'),
            ]),
            _organo('Sistema sollevamento', children=[
                _part('Cilindri idraulici o elettrici'),
                _part('Centralina'),
                _part('Pompe / olio'),
            ]),
            _organo('Dock shelter / sigilli banchina'),
            _organo('Sicurezze (fermo tir, segnaletica)'),
            _organo('Quadro comandi'),
            _organo('Spese generali rampa'),
        ],
    },
    {
        'code': 'LOG-SCALE',
        'name': 'Bilancia Prodotti Finiti',
        'category_name': 'Bilancia Industriale',
        'industry': 'logistics',
        'hierarchy_level': '3',
        'sequence': 40,
        'description': 'Bilancia per pesatura bobine / pallet prodotto finito.',
        'children': [
            _organo('Piattaforma di pesatura', children=[
                _part('Celle di carico'),
                _part('Telaio / basamento'),
            ]),
            _organo('Indicatore / terminale peso', children=[
                _part('Display'),
                _part('Scheda elettronica'),
                _part('Stampante etichette (opz.)'),
            ]),
            _organo('Taratura e certificazione metrica'),
            _organo('Quadro / alimentazione'),
            _organo('Spese generali bilancia'),
        ],
    },

    # ==================================================================
    # QUALITA' / VIDEOISPEZIONE
    # ==================================================================
    {
        'code': 'QUA-LAB',
        'name': 'Laboratorio Qualita - Strumentazione',
        'category_name': 'Laboratorio Qualita',
        'industry': 'quality',
        'hierarchy_level': '3',
        'sequence': 10,
        'children': [
            _organo('Spessimetro / micrometro', children=[
                _part('Sonde / testine'),
                _part('Taratura'),
            ]),
            _organo('Dinamometro / tensile tester', children=[
                _part('Celle di carico'),
                _part('Grip / morse'),
            ]),
            _organo('Coefficiente d\'attrito (COF)'),
            _organo('Shock / dart impact tester'),
            _organo('Haze / gloss meter'),
            _organo('Termoseal tester / saldabilita'),
            _organo('Analisi densita / MFI (melt flow)', children=[
                _part('Unita processo capillare MFI'),
                _part('Pesi e pistoncino'),
            ]),
            _organo('Bilancia analitica laboratorio'),
            _organo('Stufa / camera climatica'),
            _organo('PC e software LIMS / report'),
            _organo('Spese generali laboratorio'),
        ],
    },
    {
        'code': 'QUA-VISION',
        'name': 'Sistema Videoispezione',
        'category_name': 'Videoispezione',
        'industry': 'quality',
        'hierarchy_level': '3',
        'sequence': 20,
        'description': 'Sistema vision in linea per difetti di produzione/stampa.',
        'children': [
            _organo('Telecamere lineari / area scan', children=[
                _ricambio('Telecamera'),
                _ricambio('Obiettivo'),
            ]),
            _organo('Illuminazione', children=[
                _part('Barre LED'),
                _part('Alimentatori LED'),
            ]),
            _organo('Encoder sincronismo linea'),
            _organo('PC / server elaborazione', children=[
                _part('Frame grabber'),
                _part('Software vision'),
            ]),
            _organo('HMI e allarmi difetto'),
            _organo('Marcatori / etichettatrici difetto'),
            _organo('Quadro e cablaggi'),
            _organo('Spese generali vision'),
        ],
    },

    # ==================================================================
    # FACILITY / EDIFICIO
    # ==================================================================
    {
        'code': 'FAC-DOOR',
        'name': 'Portone Rapido',
        'category_name': 'Portone Rapido',
        'industry': 'facility',
        'hierarchy_level': '3',
        'sequence': 10,
        'children': [
            _organo('Telo / anta rapida', children=[
                _ricambio('Telo PVC'),
                _ricambio('Finestre trasparenti'),
            ]),
            _organo('Motore e trasmissione', children=[
                _ricambio('Motore'),
                _ricambio('Centralina'),
                _ricambio('Cinghia / catena'),
            ]),
            _organo('Guide e rulli'),
            _organo('Sicurezze', children=[
                _part('Fotocellule'),
                _part('Bordo sensibile'),
                _part('Radar / radar pedonale'),
            ]),
            _organo('Quadro comandi'),
            _organo('Spese generali portone'),
        ],
    },

    # ==================================================================
    # OFFICINA MANUTENZIONE
    # ==================================================================
    {
        'code': 'WS-SHOP',
        'name': 'Officina Manutenzione',
        'category_name': 'Officina Manutenzione',
        'industry': 'workshop',
        'hierarchy_level': '3',
        'sequence': 10,
        'description': 'Reparto officina interna: macchine utensili e saldatura.',
        'children': [
            _organo('Tornio', children=[
                _part('Bancale e carrello'),
                _part('Mandrino / autocentrante'),
                _part('Utensili e portautensili'),
                _part('Motore e trasmissione'),
                _part('Impianto refrigerante'),
                _part('Sicurezze'),
            ]),
            _organo('Fresa', children=[
                _part('Tavola e guide'),
                _part('Mandrino fresa'),
                _part('Utensili'),
                _part('Motore / inverter'),
                _part('Sicurezze'),
            ]),
            _organo('Trapano a colonna', children=[
                _part('Mandrino e avanzamento'),
                _part('Tavola'),
                _part('Motore'),
                _part('Morse e attrezzature'),
            ]),
            _organo('Saldatrici', children=[
                _part('Saldatrice MMA / TIG / MIG', children=[
                    _ricambio('Torcia'),
                    _ricambio('Consumabili filo / elettrodi'),
                ]),
                _part('Generatore / inverter saldatura'),
                _part('Bombole gas / riduttori'),
                _part('DPI saldatura'),
            ]),
            _organo('Sega a nastro', children=[
                _part('Lama a nastro', children=[_ricambio('Lama sega nastro')]),
                _part('Guide lama'),
                _part('Motore e trasmissione'),
                _part('Tavola / morsa'),
            ]),
            _organo('Banco da lavoro e attrezzature', children=[
                _part('Morse da banco'),
                _part('Pressa da banco'),
                _part('Utensileria manuale'),
            ]),
            _organo('Smerigliatrice / flex / trapano portatile'),
            _organo('Compressore officina (locale)'),
            _organo('Magazzino ricambi officina'),
            _organo('Quadro e utenze officina'),
            _organo('Spese generali officina'),
        ],
    },

    # ==================================================================
    # UTILITIES
    # ==================================================================
    {
        'code': 'UTIL-COMP',
        'name': 'Centrale Aria Compressa',
        'category_name': 'Centrale Aria Compressa',
        'industry': 'utilities',
        'hierarchy_level': '3',
        'sequence': 10,
        'children': [
            _organo('Compressore 1', children=[
                _part('Vite / elemento compressore'),
                _part('Motore'),
                _part('Filtro olio / separatore'),
            ]),
            _organo('Compressore 2'),
            _organo('Essiccatore aria'),
            _organo('Serbatoi e filtri linea'),
            _organo('Rete distribuzione'),
            _organo('Quadro e controlli'),
            _organo('Spese generali aria'),
        ],
    },
    {
        'code': 'UTIL-CHILL',
        'name': 'Centrale Frigo / Acqua di processo',
        'category_name': 'Centrale Frigo',
        'industry': 'utilities',
        'hierarchy_level': '3',
        'sequence': 20,
        'children': [
            _organo('Chiller 1'),
            _organo('Chiller 2'),
            _organo('Torre evaporativa'),
            _organo('Pompe e filtri circuito'),
            _organo('Quadro'),
            _organo('Spese generali frigo'),
        ],
    },
    {
        'code': 'UTIL-ELEC',
        'name': 'Cabina Elettrica / Power Center',
        'category_name': 'Cabina Elettrica',
        'industry': 'utilities',
        'hierarchy_level': '3',
        'sequence': 30,
        'children': [
            _organo('Trasformatore'),
            _organo('Quadro generale BT'),
            _organo('Gruppi di continuità / UPS'),
            _organo('Gruppo elettrogeno'),
            _organo('Illuminazione industriale'),
            _organo('Spese generali elettriche'),
        ],
    },
]
