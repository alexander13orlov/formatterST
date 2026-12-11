# -*- coding: utf-8 -*-
"""Проверка разбора: SLL -> полный LL, сообщения об ошибках,
подсказка о зарезервированных словах."""
import re

from stfmt.parser_backend import (LexerCls, ParserCls, _Err, _ErrInt,
                                 _ErrToken, _EOF, _IS_IRONPYTHON,
                                 AntlrInputStream, InputStream,
                                 CommonTokenStream)
from stfmt.preprocess import _flatten_nested_comments, _missing_end_word
from stfmt.tokutil import _GetTokIndex, _GetTokType, _Tok

class STFormatError(Exception):
    pass


def _reserved_hint(msg):
    """Наша правка: если в ошибке фигурирует лексема, совпадающая с ключевым
    словом грамматики (например, Task как имя переменной), добавляем к
    сообщению подсказку — иначе «no viable alternative at input ', Task'»
    непонятен без знания грамматики."""
    try:
        names = set(n for n in getattr(LexerCls, 'symbolicNames', []) if n)
    except Exception:
        return msg
    if not names:
        return msg
    _skip = set((u'IDENTIFIER', u'WS', u'IL_WS', u'EOF', u'ERROR_CHAR',
                 u'COMMENT', u'LINE_COMMENT', u'EXTRA'))
    m = re.search(u"input '([^']*)'", msg)
    if not m:
        return msg
    for w in m.group(1).split():
        w = w.strip(u',()')
        if w and w.upper() in names and w.upper() not in _skip \
                and not w.upper().startswith(u'END_'):
            return (msg + u'  («%s» — зарезервированное слово ST/CODESYS, '
                    u'именем переменной быть не может)' % w)
    return msg


def _fmt_parse_errors(errors):
    """Читаемое сообщение об ошибках парсинга: 'строка 12, столбец 3:
    текст'. Ошибки приходят как (line, col, message)."""
    parts = []
    for e in errors[:3]:
        try:
            ln, col, msg = e
        except Exception:
            parts.append(repr(e))
            continue
        # ANTLR вставляет '\ufeff' в текст входа — из сообщения убираем
        msg = (msg or u'').replace(u'\\ufeff', u'').replace(u'\ufeff', u'')
        msg = _reserved_hint(msg)
        parts.append(u'строка %d, столбец %d: %s' % (ln, col, msg))
    head = u'Ошибок разбора: %d. ' % len(errors)
    return head + u' | '.join(parts)



def _make_parser(text, sink):
    """Лексер + парсер; ошибки пишутся в список sink."""
    if _IS_IRONPYTHON:
        lexer = LexerCls(AntlrInputStream(text))
        lexer.RemoveErrorListeners()
        lexer.AddErrorListener(_ErrInt(sink))
        parser = ParserCls(CommonTokenStream(lexer))
        parser.RemoveErrorListeners()
        parser.AddErrorListener(_ErrToken(sink))
    else:
        lexer = LexerCls(InputStream(text))
        lexer.removeErrorListeners()
        lexer.addErrorListener(_Err(sink))
        parser = ParserCls(CommonTokenStream(lexer))
        parser.removeErrorListeners()
        parser.addErrorListener(_Err(sink))
    return parser


def _set_sll_mode(parser):
    """Быстрый SLL-режим предсказаний ANTLR (полный LL — повторным
    проходом, когда SLL дал ошибки и нужны точные сообщения)."""
    try:
        if _IS_IRONPYTHON:
            from Antlr4.Runtime.Atn import PredictionMode  # noqa: E402
            parser.Interpreter.PredictionMode = PredictionMode.SLL
        else:
            from antlr4.atn.PredictionMode import PredictionMode  # noqa: E402
            parser._interp.predictionMode = PredictionMode.SLL
    except Exception:  # noqa: BLE001
        pass


def parse_errors(text, entry=None):
    """Разбирает text; возвращает список ошибок (line, col, msg). Пустой
    список = текст корректен.

    entry: стартовое правило (None = авто-подбор: start для полного
    объявления, statement_list для реализации, var_decls для объявлений).
    Требуется полное поглощение текста (EOF) — иначе считается ошибкой."""
    end_word = _missing_end_word(text)
    if end_word:
        # текстовые выгрузки CODESYS не содержат END_* у полного объявления
        text = text + u'\n' + end_word + u'\n'
    text = _flatten_nested_comments(text)

    if entry is None:
        entries = ('start', 'statement_list', 'var_decls')
    else:
        entries = (entry,)

    best = [(0, 0, u'не удалось разобрать ни одним правилом')]
    best_consumed = -1
    best_nerr = 10 ** 9
    for entry_name in entries:
        if not hasattr(ParserCls, entry_name):
            continue
        errors = []
        parser = _make_parser(text, errors)
        # двухстадийный парсинг: быстрый SLL, при ошибках — полный LL
        _set_sll_mode(parser)
        try:
            getattr(parser, entry_name)()
        except Exception as exc:  # noqa: BLE001
            errors.append((0, 0, 'parser exception: %r' % (exc,)))
            continue
        if errors:
            # повтор с полным LL (точные сообщения), если SLL дал ошибки
            errors = []
            parser = _make_parser(text, errors)
            try:
                getattr(parser, entry_name)()
            except Exception as exc:  # noqa: BLE001
                errors.append((0, 0, 'parser exception: %r' % (exc,)))
                continue
        if errors:
            consumed = -1
            tok = (parser.CurrentToken if _IS_IRONPYTHON else parser.getCurrentToken())
            if tok is not None and (_GetTokIndex(tok)) is not None:
                consumed = (_GetTokIndex(tok))
            if consumed > best_consumed or (
                    consumed == best_consumed and len(errors) < best_nerr):
                best_consumed, best_nerr, best = consumed, len(errors), errors
            continue
        # текст должен быть поглощён целиком
        tok = (parser.CurrentToken if _IS_IRONPYTHON else parser.getCurrentToken())
        if tok is not None and _GetTokType(tok) != _EOF:
            consumed = (_GetTokIndex(tok)) if (_GetTokIndex(tok)) is not None else 0
            if consumed > best_consumed:
                best_consumed = consumed
                best = [(_Tok(tok, u'line'), _Tok(tok, u'column'),
                         u'нераспознанный хвост, начиная с %r' % _Tok(tok, u'text'))]
            continue
        return []
    return best


