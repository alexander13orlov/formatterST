# -*- coding: utf-8 -*-
"""Помощники по токенам (единый доступ .NET/Python),
сегменты {FMT.Disable}."""
import re

from stfmt.parser_backend import (LexerCls, _EOF, _IS_IRONPYTHON,
                                 AntlrInputStream, InputStream,
                                 CommonTokenStream)

def _GetTokIndex(tok):
    """Индекс токена: .NET (TokenIndex) или Python (tokenIndex)."""
    try:
        return tok.TokenIndex
    except AttributeError:  # noqa: BLE001
        return tok.tokenIndex


def _Tok(tok, name):
    """Атрибут токена с учётом регистра .NET/Python."""
    try:
        return getattr(tok, name[0].upper() + name[1:])
    except AttributeError:  # noqa: BLE001
        return getattr(tok, name)


def _GetTokType(tok):
    try:
        return tok.Type
    except AttributeError:  # noqa: BLE001
        return tok.type


def _tokens_with_hidden(text):
    """Все токены, включая HIDDEN (комментарии). Возвращает список
    (type, text, line, col, channel)."""
    out = []
    if _IS_IRONPYTHON:
        # .NET: BufferedTokenStream.tokens защищён — берём токены у лексера
        lexer = LexerCls(AntlrInputStream(text))
        while True:
            t = lexer.NextToken()
            if _GetTokType(t) == _EOF:
                break
            out.append((_GetTokType(t), _Tok(t, u'text'), _Tok(t, u'line'),
                        _Tok(t, u'column'), _Tok(t, u'channel')))
        return out
    lexer = LexerCls(InputStream(text))
    stream = CommonTokenStream(lexer)
    stream.fill()
    out = []
    for t in stream.tokens:
        if _GetTokType(t) == _EOF:
            continue
        out.append((_GetTokType(t), _Tok(t, u'text'), _Tok(t, u'line'),
                    _Tok(t, u'column'), _Tok(t, u'channel')))
    return out


_FMT_DISABLE = re.compile(r'^\s*\{\s*FMT\.Disable\s*\}\s*$', re.I)
_FMT_ENABLE = re.compile(r'^\s*\{\s*FMT\.Enable\s*\}\s*$', re.I)


def _strip_comment_markers(ln):
    """Строку без обрамляющих комментариев: «// {...}» -> «{...}».
    В комментарии прагма — единственная форма, которую примет CODESYS
    (голый «{FMT.Disable}» не является синтаксисом ST)."""
    s = ln.strip()
    if s.startswith(u'//'):
        return s[2:].strip()
    if s.startswith(u'(*') and s.endswith(u'*)') and s.count(u'(*') == 1:
        return s[2:-2].strip()
    return s


def _split_disable_regions(text):
    """Разбивает текст на сегменты: (verbatim?, lines). Между
    {FMT.Disable} и {FMT.Enable} строки переносятся без изменений.
    Прагма — в одиночку на строке, в том числе внутри комментария:
    «// {FMT.Disable}»."""
    lines = text.split('\n')
    segments = []
    disabled = False
    cur = []
    for ln in lines:
        st = _strip_comment_markers(ln)
        if not disabled and st and _FMT_DISABLE.match(st):
            if cur:
                segments.append((False, cur))
                cur = []
            segments.append((True, [ln]))
            disabled = True
        elif disabled:
            segments[-1][1].append(ln)
            if st and _FMT_ENABLE.match(st):
                disabled = False
        else:
            cur.append(ln)
    if cur:
        segments.append((False, cur))
    return segments


