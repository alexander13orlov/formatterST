# -*- coding: utf-8 -*-
"""Предобработка текста перед разбором: вложенные
блочные комментарии, недостающие END_*."""
from stfmt.parser_backend import (LexerCls, _EOF, _IS_IRONPYTHON,
                                 _NAME_TO_TYPE, _OPENERS,
                                 AntlrInputStream, InputStream,
                                 CommonTokenStream)
from stfmt.tokutil import _GetTokType

# --- вложенные блочные комментарии CODESYS: (* a (* b *) c *) ---------------
# Лексер ANTLR не умеет вложенность, поэтому препроцессор заменяет маркеры
# ВНУТРИ чужого комментария на служебные пары, а после форматирования
# они восстанавливаются.
_P_OPEN = u'\ue000\ue001'   # вместо '(*' внутри комментария
_P_CLOSE = u'\ue002\ue003'  # вместо '*)' внутри комментария


def _flatten_nested_comments(text):
    out = []
    i, n = 0, len(text)
    depth = 0
    quote = None
    while i < n:
        if depth == 0 and quote is None and text[i] in (u"'", u'"'):
            quote = text[i]
            out.append(text[i])
            i += 1
            continue
        if quote is not None:
            if text[i] == quote:
                quote = None
            elif text[i] == u'$' and i + 1 < n:  # escape $' в строках CODESYS
                out.append(text[i:i + 2])
                i += 2
                continue
            out.append(text[i])
            i += 1
            continue
        if depth == 0 and text.startswith(u'/*', i):
            j = text.find(u'*/', i + 2)
            j = n if j < 0 else j + 2
            out.append(text[i:j])
            i = j
            continue
        if text.startswith(u'(*', i):
            if depth > 0:
                out.append(_P_OPEN)
            else:
                out.append(u'(*')
            depth += 1
            i += 2
            continue
        if text.startswith(u'*)', i):
            if depth > 1:
                out.append(_P_CLOSE)
                depth -= 1
            elif depth == 1:
                out.append(u'*)')
                depth -= 1
            else:
                out.append(u'*)')
            i += 2
            continue
        out.append(text[i])
        i += 1
    return u''.join(out)


def _restore_nested(text):
    if _P_OPEN in text:
        text = text.replace(_P_OPEN, u'(*')
    if _P_CLOSE in text:
        text = text.replace(_P_CLOSE, u'*)')
    return text


def _next_name(tokens, idx):
    """Имя токена после позиции idx (или None в конце списка)."""
    if idx + 1 < len(tokens):
        return _NAME_TO_TYPE.get(tokens[idx + 1][0])
    return None


def _missing_end_word(text):
    """Закрывающее слово (END_*) для дополнения текста при разборе.

    Возвращает слово, которого не хватает в тексте, или None. Первое
    значимое слово и наличие закрывающего слова определяет лексер, а не
    поиск подстроки: упоминание «end_program» в комментарии или строковом
    литерале не блокирует дополнение. (Слово дописывается только для
    разбора — в результат форматирования не попадает.)"""
    if _IS_IRONPYTHON:
        toks = []
        lexer = LexerCls(AntlrInputStream(text))
        while True:
            t = lexer.NextToken()
            if _GetTokType(t) == _EOF:
                break
            toks.append(t)
    else:
        lexer = LexerCls(InputStream(text))
        stream = CommonTokenStream(lexer)
        stream.fill()
        toks = [t for t in stream.tokens if _GetTokType(t) != _EOF]
    end_word = None
    found = False
    for t in toks:
        name = _NAME_TO_TYPE.get(_GetTokType(t))
        if name in (None, 'WS', 'IL_WS', 'COMMENT', 'LINE_COMMENT'):
            continue
        if end_word is None:
            end_word = _OPENERS.get(name)
        if end_word is not None and name == end_word:
            found = True
            break
    if end_word is not None and not found:
        return end_word
    return None


