# -*- coding: utf-8 -*-
"""format_text() — публичная точка входа: прагмы,
атрибуты {attribute}, кодировка, вызов Formatter."""
import re

from stfmt.log import log, _LOG
from stfmt.mojibake import fix_mojibake_comments
from stfmt.formatter import Formatter
from stfmt.parsing import STFormatError

def format_text(text, indent_spaces=None, keep_breaks=None,
                max_line_length=None, settings=None, src_name=u'',
                fix_encoding=True):
    """Удобная обёртка: возвращает (новый_текст, ошибки_парсинга).
    Если ошибки парсинга — текст возвращается без изменений.

    Порядок работы: 1) исправление кодировки в комментариях (до форматера:
    эвристики «голых» комментариев и любой дальнейший анализ работают с
    нормальным текстом, парсеру кодировка безразлична); 2) форматирование.
    Все замены кодировки и предупреждения об отказе пишутся в журнал
    (get_log()/clear_log())."""
    del _LOG[:]
    # BOM (CODESYS отдаёт текст секции с U+FEFF) — лексер спотыкается
    # о самый первый токен: убираем с начала
    if text[:1] in (u'\ufeff', u'\ufffe'):
        text = text.lstrip(u'\ufeff\ufffe')
        log(u'Убран BOM в начале текста секции.')
    if fix_encoding is None:
        fix_encoding = getattr(settings, u'fix_encoding', True) \
            if settings is not None else True
    if fix_encoding:
        try:
            text = fix_mojibake_comments(text, src_name)
        except Exception as exc:  # кодировка — не повод отказываться
            log(u'ПРЕДУПРЕЖДЕНИЕ: исправление кодировки не выполнено: %s'
                % (exc,))
    # {attribute ...} — атрибуты объекта CODESYS: не форматировать,
    # вернуть как есть (см. _protect_attr_blocks)
    text, attr_blocks = _protect_attr_blocks(text)
    # прагма отключения форматтера: {FormatST off} ... {FormatST on}
    # (регистронезависимо). Внутри выключенного диапазона текст не меняется;
    # включённые участки форматируются независимо.
    segments = _split_pragma_segments(text)
    if len(segments) > 1:
        log(u'Прагма {FormatST off}: отключённых участков — %d.'
            % sum(1 for en, _ in segments if not en))
    out_parts = []
    errors = []
    for enabled, seg in segments:
        if not enabled:
            out_parts.append(seg)
            continue
        try:
            f = Formatter(settings=settings, indent_spaces=indent_spaces,
                          keep_breaks=keep_breaks,
                          max_line_length=max_line_length)
            out_parts.append(f.format(seg))
        except STFormatError as exc:
            errors.append(str(exc))
            out_parts.append(seg)
    result = u''.join(out_parts)
    if attr_blocks:
        result = _restore_attr_blocks(result, attr_blocks)
        log(u'{attribute ...}: блоков передано без изменений — %d.'
            % len(attr_blocks))
    return result, errors


_PRAGMA_OFF_RE = re.compile(r'\{\s*formatst\s+off\s*\}', re.I)
_PRAGMA_ON_RE = re.compile(r'\{\s*formatst\s+on\s*\}', re.I)

# {attribute 'имя' := 'значение'} — атрибуты объекта CODESYS: блок в начале
# текстовой секции (объявления). Грамматике IEC 61131-3 неизвестен —
# маскируем комментарием, чтобы форматировать остальное, и возвращаем как есть
_ATTR_BLOCK_RE = re.compile(u'\\{\\s*attribute\\b', re.I)
_ATTR_PLACEHOLDER = u'(*__FMTST_ATTR%d__*)'


def _protect_attr_blocks(text):
    """Маскирует блоки {attribute ...} плейсхолдер-комментариями.

    Возвращает (masked_text, [блоки]). Блок ищется до закрывающей '}'
    (строковые литералы внутри блока учитываются — ' в них не закрывает).
    Незакрытый блок не маскируется (останется ошибкой разбора, как раньше).
    """
    blocks = []
    out = []
    i, n = 0, len(text)
    while i < n:
        m = _ATTR_BLOCK_RE.search(text, i)
        if not m:
            out.append(text[i:])
            break
        out.append(text[i:m.start()])
        j, in_s = m.end(), False
        while j < n:
            c = text[j]
            if in_s:
                if c == u"'":
                    in_s = False
            elif c == u"'":
                in_s = True
            elif c == u'}':
                break
            j += 1
        if j >= n:
            out.append(text[m.start():])
            break
        out.append(_ATTR_PLACEHOLDER % len(blocks))
        blocks.append(text[m.start():j + 1])
        i = j + 1
    return u''.join(out), blocks


def _restore_attr_blocks(text, blocks):
    """Возвращает маскированные блоки; плейсхолдер мог получить отступ
    форматирования — он отбрасывается (блок лежит в начале строки)."""
    for idx, block in enumerate(blocks):
        text = re.sub(u'^\\s*' + re.escape(_ATTR_PLACEHOLDER % idx),
                      block, text, count=1, flags=re.M)
    return text


def _comment_guard(line, pos):
    """True, если позиция pos в строке — внутри комментария: после «//»
    или после незакрытого на строке «(*». Строковые литералы до позиции
    учитываются (скобки в них комментариями не считаются)."""
    in_s = in_d = False
    i, n = 0, pos
    while i < n:
        c = line[i]
        if in_s:
            if c == u"'":
                in_s = False
        elif in_d:
            if c == u'"':
                in_d = False
        elif c == u"'":
            in_s = True
        elif c == u'"':
            in_d = True
        elif c == u'/' and i + 1 < n and line[i + 1] == u'/':
            return True
        elif c == u'(' and i + 1 < n and line[i + 1] == u'*':
            return True
        i += 1
    return False


def _pragma_in_comment(line, regex):
    """Совпадение прагмы, только если оно внутри комментария. Иначе
    текст «{FormatST off}» в коде или строковом литерале — не прагма."""
    m = regex.search(line)
    if m and _comment_guard(line, m.start()):
        return m
    return None


def _split_pragma_segments(text):
    """Разбивает текст на участки (enabled, text) по прагмам
    {FormatST off} / {FormatST on}. Прагма действует с конца своей строки
    до аналогичной прагмы и учитывается только в комментарии
    («// {FormatST off}»). Возвращает список кортежей; если прагм нет —
    [(True, text)]."""
    if not _PRAGMA_OFF_RE.search(text):
        return [(True, text)]
    lines = text.split(u'\n')
    segments = []
    enabled = True
    cur = []
    for line in lines:
        if enabled:
            m = _pragma_in_comment(line, _PRAGMA_OFF_RE)
        else:
            m = _pragma_in_comment(line, _PRAGMA_ON_RE)
        if m:
            # до прагмы строка остаётся в текущем участке (включая «// »)
            head = line[:m.start()]
            if enabled:
                if head or cur:
                    cur.append(head)
                segments.append((True, u'\n'.join(cur)))
            else:
                cur.append(head)
                segments.append((False, u'\n'.join(cur)))
            cur = [line[m.start():]]
            enabled = not enabled
            continue
        cur.append(line)
    segments.append((enabled, u'\n'.join(cur)))
    # вернуть исходные переводы строк: сегменты соединяются тем же '\n'
    return segments

