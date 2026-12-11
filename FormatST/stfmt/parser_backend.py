# -*- coding: utf-8 -*-
"""Подключение ANTLR-парсера: gen_py (CPython) /
STParserNet.dll (IronPython). Карты типов токенов и блочных слов."""
import re
# ---------------------------------------------------------------------------
# Подключение парсера: gen_py (CPython) либо STParserNet.dll (IronPython).
# ---------------------------------------------------------------------------
_IS_IRONPYTHON = 'clr' in globals() or __import__('sys').platform == 'cli'

if _IS_IRONPYTHON:
    import clr
    import os
    import System
    from System.IO import Path as _Path
    # модуль лежит в пакете stfmt/ — DLL на уровень выше (рядом с пакетом)
    _BIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    clr.AddReferenceToFileAndPath(_Path.Combine(_BIN, 'Antlr4.Runtime.Standard.dll'))
    clr.AddReferenceToFileAndPath(_Path.Combine(_BIN, 'STParserNet.dll'))
    import STParserNet as _stn
    from Antlr4.Runtime import (AntlrInputStream, CommonTokenStream,
                                IAntlrErrorListener, IToken)
    LexerCls = _stn.IEC61131Lexer
    ParserCls = _stn.IEC61131Parser
    _EOF = -1  # Token.EOF в .NET-рантайме

    class _ErrInt(IAntlrErrorListener[int]):
        def __init__(self, sink):
            self._sink = sink

        def SyntaxError(self, output, recognizer, offendingSymbol, line,
                        col, msg, e):
            self._sink.append((line, col, msg))

    class _ErrToken(IAntlrErrorListener[IToken]):
        def __init__(self, sink):
            self._sink = sink

        def SyntaxError(self, output, recognizer, offendingSymbol, line,
                        col, msg, e):
            self._sink.append((line, col, msg))
else:
    import os as _os
    import sys as _sys
    # модуль лежит в пакете stfmt/ — gen_py на уровень выше (рядом с пакетом)
    _sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.dirname(
        _os.path.abspath(__file__))), 'gen_py'))
    from antlr4 import InputStream, CommonTokenStream  # noqa: E402
    from antlr4 import Token  # noqa: E402
    from antlr4.error.ErrorListener import ErrorListener  # noqa: E402
    from IEC61131Lexer import IEC61131Lexer as LexerCls  # noqa: E402
    from IEC61131Parser import IEC61131Parser as ParserCls  # noqa: E402
    _EOF = Token.EOF

    class _Err(ErrorListener):
        def __init__(self, sink):
            ErrorListener.__init__(self)
            self.sink = sink

        def syntaxError(self, recognizer, offendingSymbol, line, column,
                        msg, e):
            self.sink.append((line, column, msg))


# Типы токенов (по именам лексера).
_T = {}
_missing_tokens = []
for _name in ('IF', 'ELSEIF', 'ELSE', 'END_IF', 'FOR', 'END_FOR', 'DO',
              'WHILE', 'END_WHILE', 'REPEAT', 'UNTIL', 'END_REPEAT',
              'CASE', 'END_CASE', 'OF', 'VAR', 'END_VAR', 'VAR_INPUT',
              'VAR_OUTPUT', 'VAR_IN_OUT', 'VAR_GLOBAL', 'VAR_ACCESS',
              'VAR_TEMP', 'VAR_STAT', 'VAR_CONFIG', 'STRUCT', 'END_STRUCT',
              'TYPE', 'END_TYPE', 'FUNCTION', 'END_FUNCTION',
              'FUNCTION_BLOCK', 'END_FUNCTION_BLOCK', 'PROGRAM',
              'END_PROGRAM', 'NAMESPACE', 'END_NAMESPACE', 'CLASS',
              'END_CLASS', 'INTERFACE', 'END_INTERFACE', 'METHOD',
              'END_METHOD', 'PROPERTY', 'END_PROPERTY', 'SEMICOLON',
              'COMMENT', 'LINE_COMMENT', 'THEN',
              #Наша правка (v1.20.2, P24): __TRY/__CATCH/__FINALLY/__ENDTRY
              'TRY', 'CATCH', 'FINALLY', 'ENDTRY'):
    try:
        _T[_name] = getattr(LexerCls, _name)
    except AttributeError:
        _missing_tokens.append(_name)


# Блоки: открывающее ключевое слово -> закрывающее.
_OPENERS = {
    'IF': 'END_IF', 'ELSEIF': 'END_IF',
    'FOR': 'END_FOR', 'WHILE': 'END_WHILE', 'REPEAT': 'END_REPEAT',
    'CASE': 'END_CASE',
    'VAR': 'END_VAR', 'VAR_INPUT': 'END_VAR', 'VAR_OUTPUT': 'END_VAR',
    'VAR_IN_OUT': 'END_VAR', 'VAR_GLOBAL': 'END_VAR', 'VAR_ACCESS': 'END_VAR',
    'VAR_TEMP': 'END_VAR', 'VAR_STAT': 'END_VAR', 'VAR_CONFIG': 'END_VAR',
    'STRUCT': 'END_STRUCT', 'TYPE': 'END_TYPE',
    'FUNCTION': 'END_FUNCTION', 'FUNCTION_BLOCK': 'END_FUNCTION_BLOCK',
    'PROGRAM': 'END_PROGRAM', 'NAMESPACE': 'END_NAMESPACE',
    'CLASS': 'END_CLASS', 'INTERFACE': 'END_INTERFACE',
    'METHOD': 'END_METHOD', 'PROPERTY': 'END_PROPERTY',
    #Наша правка (v1.20.2, P24): блок обработки исключений
    'TRY': 'ENDTRY',
}
_CLOSERS = set(_OPENERS.values())
# «Шапочные» открыватели: после них в той же строке идёт имя
# (FUNCTION_BLOCK FB_Test) — перенос после них не ставится.
_HEADER_OPENERS = {'FUNCTION_BLOCK', 'PROGRAM', 'FUNCTION', 'TYPE', 'CLASS',
                   'INTERFACE', 'METHOD', 'PROPERTY', 'NAMESPACE'}
# ELSE/ELSEIF/UNTIL/OF печатаются на уровне открывшего блока.
#Наша правка (v1.20.2, P24): __CATCH/__FINALLY — на уровне __TRY
_LEVELERS = {'ELSE', 'ELSEIF', 'UNTIL', 'OF', 'THEN', 'CATCH', 'FINALLY'}
# После этих токенов начинается новая строка (полный режим).
# OF: разрыв только внутри CASE (заголовок); вне CASE (ARRAY[1..10] OF
# INT) разрыв после OF ломал объявление — отфильтровывается в цикле.
_NEWLINE_AFTER = {'SEMICOLON', 'THEN', 'DO', 'ELSE', 'OF',
                  #Наша правка (v1.20.2, P24): __FINALLY (без скобок).
                  #  __CATCH(exc) — не здесь: (exc) должен остаться в строке
                  #  __CATCH, тело отрывается после ')' (catch_paren)
                  'FINALLY'} | _CLOSERS
# Новая строка перед этими токенами (полный режим).
_NEWLINE_BEFORE = {'IF', 'ELSEIF', 'ELSE', 'FOR', 'WHILE', 'REPEAT', 'UNTIL',
                   'CASE',
                   #Наша правка (v1.20.2, P24): __CATCH/__FINALLY с новой строки
                   'CATCH', 'FINALLY'} | _CLOSERS
_NAME_TO_TYPE = {v: k for k, v in _T.items()}
# имена токенов-ключевых слов (для keywords_upper): всё, что целиком
# из заглавных букв/цифр/подчёркиваний, кроме исключённых в коде
_KW_NAME_RE = re.compile(u'^[A-Z][A-Z0-9_]*$')

# бинарные операторы: точки переноса длинных строк (текст токена, upper)
_BIN_OPS = {'+', '-', '*', '/', 'MOD', 'AND', 'OR', 'XOR', '=', '<>', '<',
            '>', '<=', '>=', '&'}
# токены, после которых длинную строку можно разорвать: перенос ПОСЛЕ
# оператора, когда сам оператор в строку влезает, а операнд — уже нет
_WRAP_AFTER_OPS = _BIN_OPS | {u':='}
# полная карта: тип -> имя. CPython: статический список symbolicNames;
# .NET (STParserNet): статический DefaultVocabulary — GetSymbolicName(i).
# Без полной карты .NET-ветка видит литералы/двоеточия как «IDENT», и
# ремонт «голых» комментариев (test_corpus_fmt) заворачивает в (* * )
# легальные строки кода вроде метки CASE «0:».
_symbolic_names = None
try:
    _symbolic_names = list(LexerCls.symbolicNames)
except AttributeError:
    try:
        _vocab = LexerCls.DefaultVocabulary
        try:
            _max_t = _vocab.getMaxTokenType()
        except AttributeError:
            _max_t = _vocab.GetMaxTokenType()
        _symbolic_names = [_vocab.GetSymbolicName(i)
                           for i in range(_max_t + 1)]
    except Exception:  # noqa: BLE001
        _symbolic_names = []
for _i, _nm in enumerate(_symbolic_names):
    if _nm and _i not in _NAME_TO_TYPE.values():
        _NAME_TO_TYPE[_i] = _nm
_OPENER_KEYWORDS = set(_OPENERS.keys()) - (set(_NEWLINE_BEFORE) | {'OF'})



# Унификация имён для импорта из других модулей пакета:
# в CPython-ветке есть только _Err, в IronPython — _ErrInt/_ErrToken;
# AntlrInputStream есть только в IronPython-ветке.
try:
    _Err
except NameError:
    _Err = _ErrInt
try:
    _ErrInt
except NameError:
    _ErrInt = _Err
try:
    _ErrToken
except NameError:
    _ErrToken = _Err
try:
    AntlrInputStream
except NameError:
    AntlrInputStream = InputStream
try:
    InputStream
except NameError:
    InputStream = AntlrInputStream
