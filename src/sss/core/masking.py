# -*- coding: utf-8 -*-
"""Mascaramento de segredos em texto, fluxos em blocos e logs (README §4.1, §8.10).

Modulo puro: nao importa gluon (AGENTS §7.1).
"""
import logging
import re
import threading

MASK = "****"
MIN_LENGTH = 1

# usuario/senha@dsn -> usuario/****@dsn. O lookbehind impede tentar a partir do meio de uma sequencia de
# caracteres do usuario: sem ele, uma linha longa sem '/' custava tempo quadratico (F8.2). O resultado e o
# mesmo, porque o match mais a esquerda sempre comeca no inicio da sequencia.
_RE_CONNECT_START = re.compile(r"(?<![A-Za-z0-9_$#./])([A-Za-z0-9_$#.]+)/")
_FILTER_MARK = "_sss_filtro_masking"
_RE_TOKEN_FINAL = re.compile(r"\S+\Z")
MAX_HELD_TOKEN = 4096


class Masker(object):
    """Substitui segredos registrados por '****' (o mais longo primeiro)."""

    def __init__(self):
        self._lock = threading.Lock()
        self._secrets = []
        self._regex = None
        self.max_len = 0

    def register(self, value):
        """Registra um segredo textual nao vazio."""
        if not isinstance(value, str) or len(value) < MIN_LENGTH:
            return
        with self._lock:
            if value in self._secrets:
                return
            secrets_value = sorted(self._secrets + [value], key=len, reverse=True)
            self._regex = re.compile("|".join(re.escape(s) for s in secrets_value))
            self._secrets = secrets_value
            self.max_len = len(secrets_value[0])

    @property
    def regex(self):
        return self._regex

    def snapshot_secrets(self):
        """Tupla dos segredos registrados neste mascarador."""
        with self._lock:
            return tuple(self._secrets)

    def mask(self, text):
        """Mascara segredos registrados e senhas em connect strings."""
        if not isinstance(text, str) or not text:
            return text
        spans = []
        regex = self._regex
        if regex is not None:
            spans.extend(match.span() for match in regex.finditer(text))
        line_start = 0
        for line in text.split("\n"):
            last_at = line.rfind("@")
            if last_at >= 0:
                match = _RE_CONNECT_START.search(line, 0, last_at)
                if match is not None:
                    span_start = line_start + match.end()
                    span_end = line_start + len(line.rstrip("\r"))
                    spans.append((span_start, span_end))
            line_start += len(line) + 1
        if not spans:
            return text
        spans.sort()
        pieces = []
        start, end = spans[0]
        cursor = 0
        for next_start, next_end in spans[1:]:
            if next_start <= end:
                end = max(end, next_end)
            else:
                pieces.extend((text[cursor:start], MASK))
                cursor, start, end = end, next_start, next_end
        pieces.extend((text[cursor:start], MASK, text[end:]))
        return "".join(pieces)


def _trim_connect_string(text, cutoff):
    # Um corte dentro de 'usuario/senha@dsn' emitiria parte da senha sem casar o padrao:
    # nunca corta um token sem espaco ainda nao terminado (limite de MAX_HELD_TOKEN caracteres).
    line_start = text.rfind("\n", 0, cutoff) + 1
    window_start = max(line_start, cutoff - MAX_HELD_TOKEN)
    match = _RE_CONNECT_START.search(text, window_start, cutoff)
    if match is not None:
        return match.start()
    if cutoff < len(text) and text[cutoff].isspace():
        return cutoff
    m = _RE_TOKEN_FINAL.search(text, max(0, cutoff - MAX_HELD_TOKEN), cutoff)
    return m.start() if m else cutoff


def safe_byte_boundary(raw, cutoff):
    """Recua o corte em bytes para preservar uma possivel conexao incompleta."""
    return _trim_connect_string(raw.decode("latin-1"), cutoff)


class StreamMasker(object):
    """Mascara um fluxo em blocos retendo a cauda que pode conter um segredo cortado."""

    def __init__(self, masker):
        self._masker = masker
        self._pending = ""

    def feed(self, chunk):
        """Recebe um bloco e devolve o texto ja seguro para emissao."""
        text = self._pending + (chunk or "")
        regex = self._masker.regex
        cutoff = len(text)
        if regex is not None:
            cutoff = max(0, cutoff - (self._masker.max_len - 1))
            multiline_lengths = [len(value) for value in self._masker.snapshot_secrets()
                                 if "\n" in value]
            multiline_hold = max(multiline_lengths or [1]) - 1
            complete_lines = text.rfind("\n") + 1
            cutoff = max(cutoff, min(complete_lines, max(0, len(text) - multiline_hold)))
        cutoff = _trim_connect_string(text, cutoff)
        if regex is not None:
            for match in regex.finditer(text):
                if match.start() < cutoff < match.end():
                    cutoff = _trim_connect_string(text, match.start())
                    break
        self._pending = text[cutoff:]
        return self._masker.mask(text[:cutoff])

    def finalize(self):
        """Mascara e devolve o restante retido."""
        rest, self._pending = self._pending, ""
        return self._masker.mask(rest)


def _mask_arg(masker, value):
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return masker.mask(value)
    return masker.mask(str(value))


class _MaskFilter(logging.Filter):

    def __init__(self, masker):
        super(_MaskFilter, self).__init__()
        self.masker = masker

    def filter(self, record):
        m = self.masker
        if isinstance(record.msg, str):
            record.msg = m.mask(record.msg)
        else:
            record.msg = _mask_arg(m, record.msg)
        if isinstance(record.args, dict):
            record.args = dict((k, _mask_arg(m, v)) for k, v in record.args.items())
        elif record.args:
            record.args = tuple(_mask_arg(m, a) for a in record.args)
        if record.exc_info and not record.exc_text:
            record.exc_text = logging.Formatter().formatException(record.exc_info)
        if record.exc_text:
            record.exc_text = m.mask(record.exc_text)
        if record.stack_info:
            record.stack_info = m.mask(record.stack_info)
        return True


def logging_filter(masker):
    """logging.Filter que mascara msg, args e traceback do registro."""
    return _MaskFilter(masker)


MASKER = Masker()


def register_secret(value):
    """Registra um segredo no mascarador global do processo."""
    MASKER.register(value)


def ticket_masker(base_masker=None, snapshot=None, extra_secrets=None):
    """Mascarador proprio do ticket: segredos carregados e respostas sensitive='Y' do snapshot."""
    m = Masker()
    base = MASKER if base_masker is None else base_masker
    if base is not None:
        if hasattr(base, "snapshot_secrets"):
            for value in base.snapshot_secrets():
                m.register(value)
        elif isinstance(base, (list, tuple, set, frozenset)):
            for value in base:
                m.register(value)
    for value in extra_secrets or ():
        m.register(value)
    snap = snapshot or {}
    answers = snap.get("answers") or {}
    for code in snap.get("sensitive") or ():
        m.register(answers.get(code))
    return m


def install_filter_on_handlers(masker=None):
    """Instala (uma vez por handler) o filtro de mascaramento em todos os handlers de log."""
    masker = masker or MASKER
    loggers = [logging.getLogger()]
    for lg in list(logging.Logger.manager.loggerDict.values()):
        if isinstance(lg, logging.Logger):
            loggers.append(lg)
    for lg in loggers:
        for handler in list(lg.handlers):
            if getattr(handler, _FILTER_MARK, None) is masker:
                continue
            handler.addFilter(logging_filter(masker))
            setattr(handler, _FILTER_MARK, masker)
