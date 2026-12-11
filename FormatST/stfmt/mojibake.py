# -*- coding: utf-8 -*-
"""Починка кракозябр в комментариях (порт из FormatST v1.2.2)."""
import re

from stfmt.log import log

# --- исправление кодировки (порт из FormatST v1.2.2) ------------------------
# Символы Latin-1, в которые превращаются байты кириллицы cp1251
_MOJI_CHARS = set(
    u"àáâãäå¸èéêëìíîïðñòóôõö÷øùúûüýþÿ"
    u"ÀÁÂÃÄÅ¨ÈÉÊËÌÍÎÏÐÑÒÓÔÕÖ×ØÙÚÛÜÝÞß"
)
_MOJI_RE = re.compile(u'[' + re.escape(u''.join(sorted(_MOJI_CHARS))) + u']')


def _cyr(c):
    return (u"а" <= c <= u"я") or (u"А" <= c <= u"Я") or c in u"ёЁ"


def _is_mojibake(s):
    """True, если s — «кракозябры»: нет настоящей кириллицы, есть >= 3
    подозрительных символов, а обратное преобразование даёт >= 3 кириллических
    и не больше мусора, чем было."""
    if any(_cyr(c) for c in s):
        return False
    hits = sum(1 for c in s if c in _MOJI_CHARS)
    if hits < 3:
        return False
    try:
        fixed = s.encode(u"latin-1").decode(u"cp1251")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return False
    fixed_cyr = sum(1 for c in fixed if _cyr(c))
    fixed_hits = sum(1 for c in fixed if c in _MOJI_CHARS)
    return fixed_cyr >= 3 and fixed_hits < hits


def fix_mojibake_comments(text, src_name=u''):
    """Исправляет кракозябры внутри // и (* *) комментариев. Строковые
    литералы не трогаются. Идемпотентно. Каждая замена пишется в журнал:
    «кодировка: строка N: 'было' -> 'стало'».

    Возвращает исправленный текст."""
    if not _MOJI_RE.search(text):
        return text  # быстрый путь: подозрительных символов нет вообще
    out = []
    buf = []            # текущий комментарий
    starts = []         # номер строки, где начался комментарий
    line = 1
    in_s = in_d = in_lc = in_block = False
    i, n = 0, len(text)

    def flush_comment(mode):
        if buf:
            s = u"".join(buf)
            start = starts[0]
            del buf[:]
            del starts[:]
            tail = u""
            if mode == u"lc" and s.endswith(u"\n"):
                s, tail = s[:-1], u"\n"
            elif mode == u"block" and s.endswith(u"*)"):
                s, tail = s[:-2], u"*)"
            fixed = _fix_if_moji(s)
            if fixed != s:
                log(u"кодировка: %sстрока %d: %r -> %r"
                    % (src_name, start, s.strip(), fixed.strip()))
            out.append(fixed + tail)

    while i < n:
        c = text[i]
        if c == u"\n":
            line += 1
        if in_s:
            out.append(c)
            if c == u"'":
                if i + 1 < n and text[i + 1] == u"'":
                    out.append(u"'")
                    i += 2
                    continue
                in_s = False
            i += 1
            continue
        if in_d:
            out.append(c)
            if c == u'"':
                if i + 1 < n and text[i + 1] == u'"':
                    out.append(u'"')
                    i += 2
                    continue
                in_d = False
            i += 1
            continue
        if in_lc:
            if not buf:
                starts.append(line)
            buf.append(c)
            if c == u"\n":
                in_lc = False
                flush_comment(u"lc")
            i += 1
            continue
        if in_block:
            if not buf:
                starts.append(line)
            buf.append(c)
            if c == u"*" and i + 1 < n and text[i + 1] == u")":
                buf.append(u")")
                i += 2
                in_block = False
                flush_comment(u"block")
                continue
            i += 1
            continue
        # вне комментария и строки
        if c == u"(" and i + 1 < n and text[i + 1] == u"*":
            in_block = True
            starts.append(line)
            out.append(u"(*")
            i += 2
            continue
        if c == u"/" and i + 1 < n and text[i + 1] == u"/":
            in_lc = True
            starts.append(line)
            out.append(u"//")
            i += 2
            continue
        if c == u"'":
            in_s = True
            out.append(c)
            i += 1
            continue
        if c == u'"':
            in_d = True
            out.append(c)
            i += 1
            continue
        out.append(c)
        i += 1
    flush_comment(u"block" if in_block else (u"lc" if in_lc else u"none"))
    return u"".join(out)


def _fix_if_moji(s):
    """Заменяет содержимое комментария, если это кракозябры; сохраняет
    обрамление (* ... *) и ведущие пробелы."""
    core = s
    prefix = suffix = u""
    if core.startswith(u"(*") and core.endswith(u"*)"):
        prefix, core, suffix = u"(*", core[2:-2], u"*)"
    stripped = core.strip(u" ")
    if not stripped:
        return s
    lead = core[:len(core) - len(core.lstrip(u" "))]
    trail = core[len(core.rstrip(u" ")):]
    if _is_mojibake(stripped):
        return (prefix + lead
                + stripped.encode(u"latin-1").decode(u"cp1251")
                + trail + suffix)
    return s


