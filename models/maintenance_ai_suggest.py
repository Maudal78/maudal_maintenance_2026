# -*- coding: utf-8 -*-
import logging
import re
from html import escape

from odoo import api, fields, models, _
from odoo.exceptions import UserError

from .ollama_client import ollama_chat

_logger = logging.getLogger(__name__)


def _plain(html_or_text, limit=800):
    if not html_or_text:
        return ''
    text = re.sub(r'<br\s*/?>', '\n', str(html_or_text), flags=re.I)
    text = re.sub(r'</p\s*>', '\n', text, flags=re.I)
    text = re.sub(r'<[^>]+>', ' ', text)
    text = re.sub(r'\s+', ' ', text).strip()
    if limit and len(text) > limit:
        return text[: limit - 1] + '…'
    return text


class MaintenanceRequest(models.Model):
    _inherit = 'maintenance.request'

    ai_suggestion_html = fields.Html(
        string='Suggerimenti AI',
        sanitize=True,
        help='Suggerimenti generati da Ollama (DeepSeek) su richieste simili.',
    )
    ai_suggestion_date = fields.Datetime(
        string='AI generato il',
        readonly=True,
        copy=False,
    )
    ai_similar_request_ids = fields.Many2many(
        comodel_name='maintenance.request',
        relation='maintenance_request_ai_similar_rel',
        column1='request_id',
        column2='similar_id',
        string='Richieste simili usate',
        copy=False,
    )
    ai_suggestion_status = fields.Char(
        string='Stato AI',
        readonly=True,
        copy=False,
    )
    ai_suggestion_log = fields.Text(
        string='Log elaborazione AI',
        readonly=True,
        copy=False,
        help='Passi eseguiti durante Analizza storico (visibile anche se il modello non risponde).',
    )
    ai_suggestion_auto = fields.Boolean(
        string='Suggerimento auto (cron)',
        default=False,
        copy=False,
        help='True se il suggerimento e stato generato in automatico (notturno/idle).',
    )

    def _ai_log(self, lines, do_commit=True):
        """Aggiorna log+stato; opzionalmente commit cosi restano salvati anche in caso di errore."""
        self.ensure_one()
        text = '\n'.join(lines)
        self.sudo().write({
            'ai_suggestion_log': text,
            'ai_suggestion_status': lines[-1][:200] if lines else '',
        })
        if do_commit:
            self.env.cr.commit()

    def _ai_comment_count(self):
        """Numero di commenti/email chatter sulla richiesta."""
        self.ensure_one()
        return self.env['mail.message'].sudo().search_count([
            ('model', '=', 'maintenance.request'),
            ('res_id', '=', self.id),
            ('message_type', 'in', ['comment', 'email']),
        ])

    def _ai_needs_prefill(self):
        """Candidato a prefill: aperta (new/scheduled), senza commenti, senza AI completata."""
        self.ensure_one()
        if self.work_state not in ('new', 'scheduled'):
            return False
        if self._ai_comment_count():
            return False
        status = (self.ai_suggestion_status or '').lower()
        if status.startswith('completato'):
            return False
        if self.ai_suggestion_html and status and 'errore' not in status:
            # gia presente un esito utile
            if 'completato' in status or 'casi simili' in status:
                return False
        return True

    @api.model
    def _ai_is_night_or_idle(self):
        """True se orario notturno (ICP) oppure nessuna write recente sulle richieste (idle)."""
        ICP = self.env['ir.config_parameter'].sudo()
        night_start = int(ICP.get_param('maudal_maintenance_industry.ollama_night_start', '22') or 22)
        night_end = int(ICP.get_param('maudal_maintenance_industry.ollama_night_end', '6') or 6)
        idle_minutes = int(ICP.get_param('maudal_maintenance_industry.ollama_idle_minutes', '20') or 20)

        now = fields.Datetime.now()
        hour = now.hour
        if night_start >= night_end:
            # es. 22 → 6 attraversa mezzanotte
            is_night = hour >= night_start or hour < night_end
        else:
            is_night = night_start <= hour < night_end
        if is_night:
            return True

        threshold = fields.Datetime.subtract(now, minutes=idle_minutes)
        recent = self.env['maintenance.request'].sudo().search_count([
            ('write_date', '>=', threshold),
        ], limit=1)
        return not recent

    @api.model
    def cron_ai_prefill_suggestions(self, force=False, batch_limit=None):
        """Prefill notturno/idle: OD aperte senza commenti con simili DONE/CLOSED."""
        ICP = self.env['ir.config_parameter'].sudo()
        if ICP.get_param('maudal_maintenance_industry.ollama_enabled', 'False') != 'True':
            _logger.info('AI prefill: Ollama disabilitato, skip.')
            return {'processed': 0, 'ids': [], 'errors': [], 'mode': 'disabled'}

        if ICP.get_param('maudal_maintenance_industry.ollama_auto_enabled', 'True') != 'True':
            _logger.info('AI prefill: auto prefill disabilitato, skip.')
            return {'processed': 0, 'ids': [], 'errors': [], 'mode': 'auto_disabled'}

        is_window = force or self._ai_is_night_or_idle()
        if not is_window:
            _logger.info('AI prefill: fuori fascia notte/idle, skip.')
            return {'processed': 0, 'ids': [], 'errors': [], 'mode': 'outside_window'}

        if batch_limit is None:
            batch_limit = int(ICP.get_param('maudal_maintenance_industry.ollama_auto_batch', '3') or 3)
        batch_limit = max(1, int(batch_limit))

        mode = 'force' if force else 'night_or_idle'
        _logger.info('AI prefill: avvio (mode=%s, batch=%s)', mode, batch_limit)

        candidates = self.search([
            ('work_state', 'in', ['new', 'scheduled']),
        ], order='write_date asc', limit=max(80, batch_limit * 25))

        to_process = self.browse()
        for rec in candidates:
            if not rec._ai_needs_prefill():
                continue
            similar = rec._ai_find_similar_requests(limit=3)
            similar_done = similar.filtered(lambda r: r.work_state in ('done', 'closed'))
            if not similar_done:
                continue
            to_process |= rec
            if len(to_process) >= batch_limit:
                break

        processed_ids = []
        errors = []
        for rec in to_process:
            try:
                result = rec._ai_generate_suggestions(
                    auto=True,
                    require_similar_done=True,
                    do_commit=True,
                )
                if result.get('ok'):
                    processed_ids.append(rec.id)
                    _logger.info('AI prefill: OK richiesta %s (%s)', rec.id, rec.name)
                else:
                    errors.append({'id': rec.id, 'error': result.get('error') or 'skip'})
                    _logger.warning(
                        'AI prefill: skip richiesta %s: %s',
                        rec.id, result.get('error'),
                    )
            except Exception as exc:  # noqa: BLE001
                errors.append({'id': rec.id, 'error': str(exc)})
                _logger.exception('AI prefill: errore su richiesta %s', rec.id)
                try:
                    self.env.cr.rollback()
                except Exception:  # noqa: BLE001
                    pass

        _logger.info(
            'AI prefill: fine processed=%s errors=%s',
            len(processed_ids), len(errors),
        )
        return {
            'processed': len(processed_ids),
            'ids': processed_ids,
            'errors': errors,
            'mode': mode,
        }

    def action_ai_suggest(self):
        """Trova OD simili + chiama Ollama; lascia sempre un esito leggibile in form."""
        self.ensure_one()
        ICP = self.env['ir.config_parameter'].sudo()
        if ICP.get_param('maudal_maintenance_industry.ollama_enabled', 'False') != 'True':
            raise UserError(_(
                'Suggerimenti AI disattivati. Attivali in Impostazioni → Maudal Maintenance → Ollama.'
            ))
        result = self._ai_generate_suggestions(auto=False, do_commit=True)
        if not result.get('ok'):
            return self._ai_notify_and_reload(
                _('Analisi AI fallita'),
                (result.get('error') or _('Errore sconosciuto'))[:200],
                notif_type='danger',
            )
        similar_n = result.get('similar_count', 0)
        msg = _(
            'Fatto. Casi simili: %(n)s. Apri la scheda «Suggerimenti AI» per leggere il testo.'
        ) % {'n': similar_n}
        if not similar_n:
            msg = _(
                'Fatto, ma nessuna OD simile in archivio. '
                'Ho comunque generato suggerimenti generici sulla richiesta corrente.'
            )
        return self._ai_notify_and_reload(
            _('Analisi AI completata'),
            msg,
            notif_type='success' if similar_n else 'warning',
        )

    def _ai_generate_suggestions(self, auto=False, require_similar_done=False, do_commit=True):
        """Motore condiviso: ricerca simili, prompt Ollama, scrittura HTML/log."""
        self.ensure_one()
        ICP = self.env['ir.config_parameter'].sudo()
        log = []

        def step(msg):
            log.append('%s | %s' % (
                fields.Datetime.to_string(fields.Datetime.now()),
                msg,
            ))
            self._ai_log(log, do_commit=do_commit)

        base_url = ICP.get_param(
            'maudal_maintenance_industry.ollama_url', 'http://127.0.0.1:11434',
        )
        model = ICP.get_param(
            'maudal_maintenance_industry.ollama_model', 'deepseek-r1:1.5b',
        )
        timeout = int(ICP.get_param('maudal_maintenance_industry.ollama_timeout', '300') or 300)
        limit = int(ICP.get_param('maudal_maintenance_industry.ollama_similar_limit', '8') or 8)
        # Modelli piccoli: meno contesto = risposte piu utili
        if '1.5b' in (model or '') or '1b' in (model or ''):
            limit = min(limit, 3)

        mode_label = _('auto') if auto else _('manuale')
        step(_('Avvio analisi AI %s (modello %s, timeout %ss)…') % (mode_label, model, timeout))
        self.write({
            'ai_suggestion_html': _(
                '<p><strong>Elaborazione in corso…</strong></p>'
                '<p>Sto cercando richieste simili e interrogando Ollama. '
                'Attendi senza chiudere la scheda (puo richiedere 1–3 minuti al primo avvio).</p>'
            ),
            'ai_suggestion_auto': bool(auto),
        })
        if do_commit:
            self.env.cr.commit()

        step(_('Ricerca richieste simili (max %s)…') % limit)
        similar = self._ai_find_similar_requests(limit=limit)
        if require_similar_done:
            similar = similar.filtered(lambda r: r.work_state in ('done', 'closed'))
            if not similar:
                step(_('Nessuna richiesta simile DONE/CLOSED: skip prefill.'))
                self.write({
                    'ai_suggestion_html': False,
                    'ai_suggestion_status': _('Skip — nessun simile DONE/CLOSED'),
                    'ai_suggestion_auto': bool(auto),
                })
                if do_commit:
                    self.env.cr.commit()
                return {
                    'ok': False,
                    'error': 'no_similar_done',
                    'similar_count': 0,
                }

        step(_('Trovate %s richieste simili: %s') % (
            len(similar),
            ', '.join(similar.mapped('name')[:8]) or _('(nessuna)'),
        ))

        current_ctx = self._ai_build_case_dict(include_messages=True)
        similar_ctx = [
            rec._ai_build_case_dict(include_messages=True) for rec in similar
        ]
        prompt = self._ai_build_prompt(current_ctx, similar_ctx)
        system = _(
            'Sei un assistente di manutenzione industriale. '
            'Rispondi SOLO in italiano, in markdown breve (titoli e elenchi). '
            'NON mostrare ragionamento interno. '
            'Se non ci sono casi simili utili, scrivi chiaramente: '
            '"Non ho trovato casi simili sufficienti" e dai comunque controlli generici '
            'basati sulla descrizione corrente. '
            'Non inventare codici ricambio assenti dallo storico.'
        )

        step(_('Invio prompt a Ollama (%s caratteri)…') % len(prompt))
        try:
            answer, meta = ollama_chat(
                base_url=base_url,
                model=model,
                messages=[
                    {'role': 'system', 'content': system},
                    {'role': 'user', 'content': prompt},
                ],
                timeout=timeout,
                temperature=0.3,
            )
        except UserError as exc:
            err = str(exc)
            step(_('ERRORE: %s') % err)
            self.write({
                'ai_suggestion_html': _(
                    '<div class="alert alert-danger">'
                    '<p><strong>Analisi non completata</strong></p>'
                    '<p>%s</p>'
                    '<p>Casi simili trovati prima dell\'errore: <b>%s</b></p>'
                    '<pre>%s</pre></div>'
                ) % (escape(err), len(similar), escape('\n'.join(log))),
                'ai_suggestion_date': fields.Datetime.now(),
                'ai_similar_request_ids': [(6, 0, similar.ids)],
                'ai_suggestion_status': _('Errore Ollama'),
                'ai_suggestion_auto': bool(auto),
            })
            if do_commit:
                self.env.cr.commit()
            return {
                'ok': False,
                'error': err,
                'similar_count': len(similar),
            }

        step(_(
            'Risposta ricevuta (%s caratteri, fonte=%s, token≈%s).'
        ) % (len(answer), meta.get('source'), meta.get('eval_count') or 'n/d'))

        if not similar:
            preface = _(
                '## Esito ricerca\n'
                'Non ho trovato richieste simili nello storico.\n'
                'Suggerimenti basati solo sulla richiesta corrente:\n\n'
            )
            answer = preface + answer

        html = self._ai_markdownish_to_html(answer)
        auto_badge = ''
        if auto:
            auto_badge = _(
                '<span class="badge text-bg-info">Generato automaticamente (cron)</span> '
            )
        header = _(
            '<div class="alert alert-success">'
            '<p><strong>Analisi completata</strong> %(badge)s— modello <code>%(model)s</code>, '
            'casi simili: <b>%(n)s</b>, alle %(when)s</p>'
            '<p class="mb-0 text-muted">Fonte risposta: %(src)s</p>'
            '</div>'
        ) % {
            'badge': auto_badge,
            'model': escape(model),
            'n': len(similar),
            'when': fields.Datetime.to_string(fields.Datetime.now()),
            'src': escape(str(meta.get('source') or '')),
        }
        log_html = _(
            '<details><summary>Dettaglio elaborazione</summary><pre>%s</pre></details>'
        ) % escape('\n'.join(log))

        self.write({
            'ai_suggestion_html': header + html + log_html,
            'ai_suggestion_date': fields.Datetime.now(),
            'ai_similar_request_ids': [(6, 0, similar.ids)],
            'ai_suggestion_status': _('Completato — %s casi simili') % len(similar),
            'ai_suggestion_log': '\n'.join(log),
            'ai_suggestion_auto': bool(auto),
        })
        if do_commit:
            self.env.cr.commit()

        return {
            'ok': True,
            'similar_count': len(similar),
            'error': False,
        }

    def _ai_notify_and_reload(self, title, message, notif_type='success'):
        self.ensure_one()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': title,
                'message': message,
                'type': notif_type,
                'sticky': True,
                'next': {
                    'type': 'ir.actions.act_window',
                    'name': _('Richiesta'),
                    'res_model': 'maintenance.request',
                    'res_id': self.id,
                    'view_mode': 'form',
                    'views': [(False, 'form')],
                    'target': 'current',
                },
            },
        }

    def _ai_find_similar_requests(self, limit=8):
        self.ensure_one()
        Request = self.env['maintenance.request']
        domain = [('id', '!=', self.id)]
        candidates = Request.browse()

        if self.equipment_id:
            candidates |= Request.search(
                domain + [('equipment_id', '=', self.equipment_id.id)],
                order='write_date desc',
                limit=limit * 2,
            )
            parent = self.equipment_id.parent_id
            if parent:
                siblings = parent.child_ids.ids
                if siblings:
                    candidates |= Request.search(
                        domain + [('equipment_id', 'in', siblings)],
                        order='write_date desc',
                        limit=limit,
                    )

        if self.work_type:
            candidates |= Request.search(
                domain + [('work_type', '=', self.work_type)],
                order='write_date desc',
                limit=limit,
            )

        tokens = self._ai_tokens_from_text(
            ' '.join([
                self.name or '',
                _plain(self.description, 500),
                self.work_note or '',
            ])
        )
        for token in tokens[:6]:
            candidates |= Request.search(
                domain + [
                    '|', '|',
                    ('name', 'ilike', token),
                    ('description', 'ilike', token),
                    ('work_note', 'ilike', token),
                ],
                order='write_date desc',
                limit=5,
            )

        # Preferisci chiuse/eseguite, stesso asset, stesso tipo
        scored = []
        for rec in candidates:
            score = 0
            if self.equipment_id and rec.equipment_id == self.equipment_id:
                score += 50
            elif (
                self.equipment_id
                and rec.equipment_id
                and rec.equipment_id.parent_id
                and rec.equipment_id.parent_id == self.equipment_id.parent_id
            ):
                score += 25
            if self.work_type and rec.work_type == self.work_type:
                score += 15
            if rec.work_state in ('done', 'closed'):
                score += 20
            elif rec.work_state == 'scheduled':
                score += 5
            blob = ' '.join([
                rec.name or '',
                _plain(rec.description, 400),
                rec.work_note or '',
            ]).lower()
            for token in tokens:
                if token in blob:
                    score += 3
            scored.append((score, rec.id))

        scored.sort(key=lambda x: (-x[0], -x[1]))
        ids = [i for s, i in scored if s > 0][:limit]
        if not ids:
            # fallback: ultime richieste dello stesso tipo
            return Request.search(
                domain + ([('work_type', '=', self.work_type)] if self.work_type else []),
                order='write_date desc',
                limit=min(limit, 5),
            )
        # Mantieni ordine score
        recs = Request.browse(ids)
        return recs.sorted(key=lambda r: ids.index(r.id))

    @api.model
    def _ai_tokens_from_text(self, text):
        stop = {
            'per', 'con', 'una', 'uno', 'dei', 'delle', 'della', 'del', 'che',
            'non', 'sul', 'sulla', 'sono', 'alla', 'agli', 'come', 'questo',
            'questa', 'dopo', 'prima', 'intervento', 'manutenzione', 'richiesta',
        }
        words = re.findall(r'[A-Za-zÀ-ÿ0-9]{4,}', (text or '').lower())
        out = []
        for w in words:
            if w in stop or w in out:
                continue
            out.append(w)
            if len(out) >= 12:
                break
        return out

    def _ai_build_case_dict(self, include_messages=True):
        self.ensure_one()
        spares = []
        for sp in self.spare_part_ids.filtered(lambda s: s.state != 'cancelled')[:8]:
            spares.append({
                'product': sp.product_id.display_name,
                'qty': sp.quantity,
                'state': sp.state,
                'note': (sp.note or '')[:120],
            })
        comments = []
        if include_messages:
            messages = self.env['mail.message'].sudo().search([
                ('model', '=', 'maintenance.request'),
                ('res_id', '=', self.id),
                ('message_type', 'in', ['comment', 'email']),
            ], order='date asc', limit=6)
            for msg in messages:
                body = _plain(msg.body, 250)
                if body:
                    comments.append({
                        'date': fields.Datetime.to_string(msg.date) if msg.date else '',
                        'author': msg.author_id.name or '',
                        'body': body,
                    })
        return {
            'id': self.id,
            'name': self.name or '',
            'equipment': self.equipment_id.display_name if self.equipment_id else '',
            'equipment_code': getattr(self.equipment_id, 'unique_code', '') or '',
            'work_type': self.work_type or '',
            'work_state': self.work_state or '',
            'description': _plain(self.description, 500),
            'work_note': (self.work_note or '')[:400],
            'spares': spares,
            'comments': comments,
        }

    def _ai_build_prompt(self, current, similar_list):
        lines = [
            'CASO CORRENTE (nuova o aperta richiesta di lavoro):',
            json_dumps_case(current),
            '',
            'CASI SIMILI DALLO STORICO ODOO (usa questi per ispirare i suggerimenti):',
        ]
        if not similar_list:
            lines.append('(nessun caso simile trovato)')
        for i, case in enumerate(similar_list, 1):
            lines.append('--- Caso simile #%s ---' % i)
            lines.append(json_dumps_case(case))
        lines.extend([
            '',
            'COMPITO:',
            '1) Indica quanto i casi simili sono pertinenti.',
            '2) Elenca controlli diagnostici consigliati.',
            '3) Elenca ricambi/materiali ricorrenti (solo se presenti nello storico).',
            '4) Proponi una sequenza di intervento e note di sicurezza.',
            '5) Se utile, suggerisci durata indicativa e tipo manutenzione.',
        ])
        return '\n'.join(lines)

    @api.model
    def _ai_markdownish_to_html(self, text):
        """Conversione leggera markdown → HTML per campo Html Odoo."""
        if not text:
            return ''
        # Evita HTML grezzo dall'LLM
        safe = escape(text)
        lines = safe.splitlines()
        out = []
        in_ul = False
        for line in lines:
            heading = re.match(r'^(#{1,3})\s+(.*)$', line)
            bullet = re.match(r'^(\-|\*|\d+\.)\s+(.*)$', line)
            if heading:
                if in_ul:
                    out.append('</ul>')
                    in_ul = False
                level = len(heading.group(1))
                out.append('<h%s>%s</h%s>' % (level + 1, heading.group(2), level + 1))
            elif bullet:
                if not in_ul:
                    out.append('<ul>')
                    in_ul = True
                out.append('<li>%s</li>' % bullet.group(2))
            elif not line.strip():
                if in_ul:
                    out.append('</ul>')
                    in_ul = False
                out.append('<br/>')
            else:
                if in_ul:
                    out.append('</ul>')
                    in_ul = False
                # bold **x**
                line = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', line)
                out.append('<p>%s</p>' % line)
        if in_ul:
            out.append('</ul>')
        return '\n'.join(out)


def json_dumps_case(case):
    """Serializzazione leggibile per il prompt (senza json module obbligatorio in template)."""
    import json
    return json.dumps(case, ensure_ascii=False, indent=2)
