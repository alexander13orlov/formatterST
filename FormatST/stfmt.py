# -*- coding: utf-8 -*-
"""stfmt — ядро форматтера ST на ANTLR-парсере (шаг 2 гибрида).

Архитектура:
  1. Текст разбирается ANTLR-грамматикой IEC61131 (TUM). Если есть ошибки
     парсинга — текст НЕ трогается (правило STweep: «отказ от правки
     непонятного кода»).
  2. Текст пересобирается по токенам (включая комментарии из HIDDEN-канала):
     отступы — по стеку блочных ключевых слов, переносы строк — по правилам
     или как в оригинале (режим keep_breaks).

Фичи:
  - indent_spaces: ширина отступа (пробелы, табуляция заменяется);
  - keep_breaks: сохранять существующие переносы строк;
  - прагмы отключения форматтера: {FormatST off} ... {FormatST on}
    (устаревшее: {FMT.Disable} ... {FMT.Enable}); прагма учитывается,
    только находясь в комментарии («// {FormatST off}»).

Используется и из CPython (отладка правил), и из IronPython (внутри CODESYS,
с C#-сборкой STParserNet вместо gen_py).
"""
# =============================================================================
# ОГЛАВЛЕНИЕ (состояние v1.10.0; номера строк — текущего файла)
#   47–192   подключение парсера: gen_py (CPython) / STParserNet.dll (IronPython),
#            слушатели ошибок
#   193–206  логирование: log / get_log / clear_log
#   207–269  STSettings — данные настроек
#   270–416  починка кракозябр в комментариях: _cyr, _is_mojibake,
#            fix_mojibake_comments, _fix_if_moji
#   417–548  предобработка: STFormatError, _fmt_parse_errors,
#            _flatten_nested_comments, _restore_nested, _next_name,
#            _missing_end_word (недостающие END_*)
#   549–645  проверка разбора: _make_parser, _set_sll_mode, parse_errors (SLL→LL)
#   646–738  помощники по токенам: _GetTokIndex, _Tok, _GetTokType,
#            _tokens_with_hidden, _strip_comment_markers, _split_disable_regions
#   739–1653 класс Formatter — ядро токено-форматирования
#   1654–1707 format_text() — публичная точка входа
#   1708–1775 прагмы {FormatST off/on}: _comment_guard, _pragma_in_comment,
#            _split_pragma_segments
#
# Планируется разбивка на модули (после проверки v1.10.0 в работе):
# stfmt/preprocess.py, stfmt/parsing.py, stfmt/formatter.py; stfmt.py
# остаётся фасадом (STSettings, format_text, ре-экспорты) — публичный
# интерфейс не меняется.
# =============================================================================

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
    _BIN = os.path.dirname(os.path.abspath(__file__))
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
    _sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), 'gen_py'))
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
              'COMMENT', 'LINE_COMMENT', 'THEN'):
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
}
_CLOSERS = set(_OPENERS.values())
# «Шапочные» открыватели: после них в той же строке идёт имя
# (FUNCTION_BLOCK FB_Test) — перенос после них не ставится.
_HEADER_OPENERS = {'FUNCTION_BLOCK', 'PROGRAM', 'FUNCTION', 'TYPE', 'CLASS',
                   'INTERFACE', 'METHOD', 'PROPERTY', 'NAMESPACE'}
# ELSE/ELSEIF/UNTIL/OF печатаются на уровне открывшего блока.
_LEVELERS = {'ELSE', 'ELSEIF', 'UNTIL', 'OF', 'THEN'}
# После этих токенов начинается новая строка (полный режим).
# OF: разрыв только внутри CASE (заголовок); вне CASE (ARRAY[1..10] OF
# INT) разрыв после OF ломал объявление — отфильтровывается в цикле.
_NEWLINE_AFTER = {'SEMICOLON', 'THEN', 'DO', 'ELSE', 'OF'} | _CLOSERS
# Новая строка перед этими токенами (полный режим).
_NEWLINE_BEFORE = {'IF', 'ELSEIF', 'ELSE', 'FOR', 'WHILE', 'REPEAT', 'UNTIL',
                   'CASE'} | _CLOSERS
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


# --- журнал -----------------------------------------------------------------
_LOG = []


def log(msg):
    """Добавить запись в журнал форматтера."""
    _LOG.append(msg)


def get_log():
    return list(_LOG)


def clear_log():
    del _LOG[:]


# --- настройки (заводские дефолты — как у STweep 4.3.1) ---------------------
class STSettings(object):
    """Все настройки форматтера. Дефолты повторяют STweep 4.3.1."""

    def __init__(self):
        # --- отступ ---
        self.indent_spaces = 4          # IndentSize
        self.indent_use_tabs = False    # IndentStyle: Spaces
        # --- строки ---
        self.max_line_length = 150      # WrapLongLinesAt
        self.keep_breaks = True         # KeepExistingLineBreaks
        self.max_blank_lines = 1        # MaximumBlankLinesToKeep
        # --- пустые строки (BlankLineSettings) ---
        # Все blank_* — «не менее N» и только между соседями на ОДНОМ
        # уровне вложенности: на границе выхода из блока (следующая строка
        # уровнем ниже) пустая не вставляется, авторская там удаляется.
        self.blank_before_body = 1      # перед оператором с телом (IF/CASE...)
        self.blank_after_body = 1       # после оператора с телом (END_IF...)
        self.blank_after_multiline = 1  # после многострочного оператора
        self.blank_after_var = 1        # после VAR-блока (END_VAR)
        self.blank_before_comment = 0  # перед комментарием на отдельной строке
        self.blank_after_comment = 0   # после комментария на отдельной строке
        self.remove_blank_in_var = False  # убирать пустые строки внутри
                                          # VAR-блоков
        self.blank_at_end = 0  # 0 — в самый конец текста не вставлять пустую
        self.blank_around_case_labels = False  # пустые строки ВОКРУГ меток
                                               # CASE: перед первой меткой,
                                               # между метками, после последней
                                               # ветви (перед END_CASE)
        # --- регистр ---
        self.keywords_upper = True      # KeywordsToUpper
        # --- пробелы (SpacesSettings) ---
        self.space_before_comma = False
        self.space_after_comma = True
        self.space_before_semicolon = False
        self.space_around_dot = False
        self.space_around_comment = True
        self.space_before_colon = True   # пробел перед ':' (объявления)
        self.space_after_colon = True    # пробел после ':' (объявления)
        self.stmt_newline_after_label = True  # оператор ветви CASE — с новой строки
        self.single_stmt_on_label_line = False  # одиночный оператор ветви
                                              # CASE — на строке с меткой
        self.case_uniform_labels = True  # если хотя бы одна ветвь CASE
                                         # занимает больше одной строки,
                                         # «одиночный оператор на строке
                                         # с меткой» в этом CASE (только
                                         # на его уровне) не применяется
        self.stmts_one_per_line = True      # каждый оператор — на своей
                                            # строке (при выключенном
                                            # keep_breaks; при keep_breaks
                                            # действует раскладка автора)
        self.break_at_stmt_boundary = False  # длинную строку разбивать в
                                             # первую очередь на границе
                                             # операторов (после ';'); если
                                             # границ нет — как обычно
                                             # (после ','/'('/оператора)
        # --- вызовы и перенос ---
        self.stack_args_min = 200       # аргументов >= N -> каждый на своей
                                        # строке (без пустых между ними)
        # --- выравнивание в столбики (AlignSimilarCodeInColumns) ---
        self.align_assignments = False
        self.align_eol_comments = False
        self.align_var_declarations = True
        self.align_var_assignments = False
        self.align_invocation_params = False
        self.align_case_assignments = False   # подряд идущие присваивания
                                              # в ветвях CASE — в столбик по ':='
        self.align_case_label_stmt = False    # одиночная ветвь CASE «метка:
                                              # оператор» — оператор в столбик
                                              # после самой длинной метки
        # --- инициализаторы массивов ---
        self.stack_array_min = 5        # элементов массива >= N -> столбиком,
                                        # как аргументы вызова (0 = никогда)
        # --- компактный IF ---
        self.single_line_if = False     # IF с одним оператором в ветви —
                                        # в одну строку (если влезает)
        # --- кодировка ---
        self.fix_encoding = True        # исправлять кракозябры в комментариях


DEFAULT_SETTINGS = STSettings()


def _branch_single_stmt(real, start):
    """После метки CASE до следующей метки / ELSE / END_CASE ровно ОДИН
    оператор (с учётом вложенности блоков).

    real — список токенов сегмента (type, text, line_start, line_end);
    start — индекс первого токена после ':' метки. Блок-оператор
    (IF/CASE/FOR/WHILE/REPEAT) считается одним оператором до своего
    END_*; пустая ветвь или ветвь только с комментарием — не
    «один оператор» (False).
    """
    depth = 0
    stmts = 0
    seen = False
    for ttype, ttext, _ls, _le in real[start:]:
        up = ttext.upper()
        if depth == 0:
            if up in (u'ELSE', u'END_CASE'):
                break
            if ttext == u':':
                break  # следующая метка
        if up in (u'IF', u'CASE', u'FOR', u'WHILE', u'REPEAT'):
            depth += 1
            if depth == 1:
                seen = True
            continue
        if up in (u'END_IF', u'END_CASE', u'END_FOR', u'END_WHILE',
                  u'END_REPEAT'):
            depth -= 1
            if depth == 0:
                # блок-оператор учтён; хвостовая ';' после END_* —
                # не новый оператор
                stmts += 1
                seen = False
            continue
        if _NAME_TO_TYPE.get(ttype) == 'SEMICOLON':
            if depth == 0:
                if seen:
                    stmts += 1
                    seen = False
                if stmts > 1:
                    return False
            continue
        if depth == 0:
            seen = True
    return stmts == 1


def _branch_stmt_count(real, start):
    """Сколько операторов в ветви CASE от токена start до следующей
    метки / ELSE / END_CASE (блок-оператор IF/CASE/FOR/WHILE/REPEAT
    считается одним; счёт — как в _branch_single_stmt)."""
    depth = 0
    stmts = 0
    seen = False
    for ttype, ttext, _ls, _le in real[start:]:
        up = ttext.upper()
        if depth == 0:
            if up in (u'ELSE', u'END_CASE'):
                break
            if ttext == u':':
                break  # следующая метка
        if up in (u'IF', u'CASE', u'FOR', u'WHILE', u'REPEAT'):
            depth += 1
            if depth == 1:
                seen = True
            continue
        if up in (u'END_IF', u'END_CASE', u'END_FOR', u'END_WHILE',
                  u'END_REPEAT'):
            depth -= 1
            if depth == 0:
                stmts += 1
                seen = False
            continue
        if _NAME_TO_TYPE.get(ttype) == 'SEMICOLON':
            if depth == 0:
                if seen:
                    stmts += 1
                    seen = False
            continue
        if depth == 0:
            seen = True
    return stmts


# токены, которые приклеиваются к предыдущему без пробела
# (для оценки длины строки)
_GLUE_BEFORE = (u')', u',', u'.', u'..', u']', u'^', u':', u';', u'(')


def _branch_scan(real, start):
    """Оценка ветви CASE от токена start до конца ветви (следующая метка /
    ELSE / END_CASE того же CASE, вложенность блоков учитывается).

    real — список токенов (type, text, line_start, line_end).
    Возвращает (end, length, author_break): end — индекс первого токена
    ЗА ветвью; length — оценка длины текста тела одной строкой (символы,
    включая пробелы между токенами); author_break — в теле есть
    авторский перенос строки (строка токена больше конца строки
    предыдущего).
    """
    length = 0
    author_break = False
    depth = 0
    prev_end = None
    i = start
    n = len(real)
    while i < n:
        ttype, ttext, tline, tline_end = real[i]
        up = ttext.upper()
        if depth == 0 and (up in (u'ELSE', u'END_CASE')
                           or ttext == u':'
                           or (i + 1 < n and real[i + 1][1] == u':')):
            break  # начало следующей метки (её первый токен перед ':')
        if prev_end is not None and tline > prev_end:
            author_break = True
        prev_end = tline_end
        if up in (u'IF', u'CASE', u'FOR', u'WHILE', u'REPEAT'):
            depth += 1
        elif up in (u'END_IF', u'END_CASE', u'END_FOR', u'END_WHILE',
                    u'END_REPEAT'):
            if depth > 0:
                depth -= 1
        if length and ttext not in _GLUE_BEFORE:
            length += 1
        length += len(ttext)
        i += 1
    return i, length, author_break


def _case_branches_multi(real, of_idx, s, label_indent_len):
    """Есть ли в CASE (заголовок — токен of_idx) хотя бы одна ветвь,
    занимающая больше одной строки при текущих настройках: в теле есть
    авторский перенос, который будет сохранён (keep_breaks, либо
    выключен «каждый оператор на своей строке»), либо тело не влезает
    в max_line_length на строке с меткой. Для case_uniform_labels."""
    i = of_idx + 1
    n = len(real)
    depth = 0
    lbl_len = 0     # длина текста метки (токенов от конца прошлой ветви)
    while i < n:
        ttype, ttext, _ls, _le = real[i]
        up = ttext.upper()
        if depth == 0 and up == u'END_CASE':
            break
        if depth == 0 and (up == u'ELSE' or ttext == u':'):
            b_end, b_len, b_break = _branch_scan(real, i + 1)
            if (b_len and (s.stmt_newline_after_label or s.keep_breaks)
                    and _branch_stmt_count(real, i + 1) > 1):
                # в ветви несколько операторов: при stmts_one_per_line
                # каждый уйдёт на свою строку — ветвь многострочная
                # (для «Единый стиль меток CASE»)
                return True
            if b_len and ((b_break and (s.keep_breaks
                                        or not s.stmts_one_per_line))
                          or (s.max_line_length
                              and label_indent_len + lbl_len + 2 + b_len
                              > s.max_line_length)):
                return True
            i = b_end
            lbl_len = 0
            continue
        if lbl_len and ttext not in _GLUE_BEFORE:
            lbl_len += 1
        lbl_len += len(ttext)
        if up in (u'IF', u'CASE', u'FOR', u'WHILE', u'REPEAT'):
            depth += 1
        elif up in (u'END_IF', u'END_CASE', u'END_FOR', u'END_WHILE',
                    u'END_REPEAT'):
            if depth > 0:
                depth -= 1
        i += 1
    return False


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


class Formatter(object):
    def __init__(self, settings=None, indent_spaces=None, keep_breaks=None,
                 max_line_length=None):
        self.s = settings if settings is not None else STSettings()
        if indent_spaces is not None:
            self.s.indent_spaces = indent_spaces
        if keep_breaks is not None:
            self.s.keep_breaks = keep_breaks
        if max_line_length is not None:
            self.s.max_line_length = max_line_length

    def _indent(self, level):
        if self.s.indent_use_tabs:
            return u'\t' * level
        return u' ' * (level * self.s.indent_spaces)

    def _indent_len(self, level):
        """Ширина отступа в колонках для оценки длины строки: табуляция
        в редакторе CODESYS занимает indent_spaces колонок (IndentSize),
        а не один символ — иначе лимит длины при табах считается неверно."""
        return level * self.s.indent_spaces

    # -- основная точка входа ------------------------------------------------
    def format(self, text):
        text = _flatten_nested_comments(text)
        segments = _split_disable_regions(text)
        out = []
        for verbatim, lines in segments:
            chunk = '\n'.join(lines)
            if verbatim:
                out.append(chunk)
            else:
                errors = parse_errors(chunk)
                if errors:
                    log(u'ПРЕДУПРЕЖДЕНИЕ: код не распознан, оставлен без '
                        u'изменений: %s' % (errors[:2],))
                    raise STFormatError(_fmt_parse_errors(errors))
                out.append(self._format_chunk(chunk))
        return _restore_nested('\n'.join(out))

    # -- пересборка одного сегмента ------------------------------------------
    def _format_chunk(self, chunk):
        s = self.s
        toks = _tokens_with_hidden(chunk)
        real = []  # (type, text, line_start, line_end)
        for (ttype, ttext, tline, tcol, tchannel) in toks:
            name = _NAME_TO_TYPE.get(ttype)
            if name in ('WS', 'IL_WS') or (
                    name is None and ttext.strip() == u''):
                continue  # чистый WS
            real.append((ttype, ttext, tline, tline + ttext.count(u'\n')))

        stack = []      # имена открытых блоков
        pushes = []     # блоки, которые откроются ПОСЛЕ печати текущей строки
        out_lines = []
        cur = []
        # индексы токенов-меток CASE: начало метки (с учётом составных
        # имён вида control_commands.power_up) и токен ':' метки
        case_label_start = set()
        case_label_colon = set()
        for _i in range(1, len(real)):
            if real[_i][1] == u':':
                _s = _i - 1
                while _s - 2 >= 0 and real[_s - 1][1] == u'.':
                    _s -= 2
                case_label_start.add(_s)
                case_label_colon.add(_i)
        prev_line_end = None
        pending_loop = None  # FOR/WHILE в ожидании DO
        wrap_depth = [0]     # доп. отступ продолжений длинных строк
        call_depth = [0]     # глубина скобок вызовов
        call_args = [0]      # аргументов в текущем вызове верхнего уровня
        call_open_col = [None]  # колонка после '(' вызова (для выравнивания)
        stmt_first_out = [None]  # печатная строка, с которой начался
                                 # текущий оператор
        stmt_started = [False]    # с момента последней границы виден хотя бы
                                  # один токен текущего оператора
        stack_after_open = [False]  # прошлый токен — '(' столбикового вызова
        stack_floor = [0]     # минимальный доп. отступ внутри столбика аргументов
        unary_next = [False]  # прошлый токен — унарный '-'/'+'
        last_txt = [None]     # текст прошлого токена
        nospace_colon = [False]  # после ':' пробел отключён (space_after_colon)
        nospace_comma = [False]  # после ',' пробел отключён (space_after_comma)
        label_stmt = [False]  # прошлый токен — метка CASE (для комментария)
        label_line = [None]   # строка оригинала, где стоит метка
        branch_wrap = [0]     # тело ветви CASE — на уровень глубже метки
        case_hdr = []        # уровни, на которых записаны заголовки
                             # открытых CASE (для меток/ELSE/END_CASE)
        case_lbl_seen = []   # к каждому открытому CASE (параллельно
                             # case_hdr): видена ли уже хотя бы одна метка
                             # (для пустой строки между метками)
        case_join_bad = []   # к каждому открытому CASE (параллельно
                             # case_hdr): есть ли в нём многострочная
                             # ветвь (для case_uniform_labels)
        pending_else = [False]  # ELSE ветви CASE: тело глубже после его строки
        branch_join = [False]  # операторы ветви CASE пишутся в одну строку
        label_join_next = [False]  # следующий авторский перенос после
                                   # одиночной метки не сохранять (оператор
                                   # приклеить к метке)
        arr_depth = [0]       # глубина инициализаторов массивов [...]
        events = []          # метки для политики пустых строк
        forced_blanks = []   # индексы пустых строк, вставленных настройкой
                             # (blank_around_case_labels): от схлопывания
                             # и удаления на границе вложенности не зависят
        limit = s.max_line_length

        # предросчёт: вызовы, где аргументов >= stack_args_min —
        # каждую запятую такого вызова печатаем с новой строки,
        # а первый аргумент — со строки, следующей за '('
        stack_commas = set()
        stack_opens = set()
        if s.stack_args_min and s.stack_args_min < 10 ** 6:
            depth = 0
            open_idx = -1
            cnt = 0
            commas = []
            for idx, (ttype, ttext, _ls, _le) in enumerate(real):
                if ttext == u'(':
                    if depth == 0:
                        open_idx = idx
                        cnt = 0
                        commas = []
                    depth += 1
                elif ttext == u')':
                    depth -= 1
                    if depth == 0 and open_idx >= 0:
                        if cnt + 1 >= s.stack_args_min:
                            stack_commas.update(commas)
                            stack_opens.add(open_idx)
                        open_idx = -1
                elif ttext == u',' and depth == 1:
                    commas.append(idx)
                    cnt += 1

        # предросчёт: инициализаторы массивов [...] с числом элементов
        # >= stack_array_min — столбиком (как столбик аргументов)
        arr_opens = set()
        arr_commas = set()
        if s.stack_array_min and s.stack_array_min < 10 ** 6:
            bdepth = 0        # все скобки [...] — включая индексацию a[i]
            opens_stack = []  # (open_idx, commas, cnt) — открытые инициализаторы
            prev = u''
            for idx, (ttype, ttext, _ls, _le) in enumerate(real):
                if ttext == u'[':
                    bdepth += 1
                    if prev in (u':=', u',', u'[') and bdepth == 1:
                        opens_stack.append((idx, [], 0))
                elif ttext == u']':
                    if bdepth > 0:
                        bdepth -= 1
                        if bdepth == 0 and opens_stack:
                            o_idx, commas, cnt = opens_stack.pop()
                            if cnt + 1 >= s.stack_array_min:
                                arr_commas.update(commas)
                                arr_opens.add(o_idx)
                elif ttext == u',' and bdepth >= 1 and opens_stack:
                    o_idx, commas, cnt = opens_stack[-1]
                    commas.append(idx)
                    opens_stack[-1] = (o_idx, commas, cnt + 1)
                prev = ttext

        def flush(reset_wrap=True):
            if cur:
                if (s.align_invocation_params and call_depth[0] >= 1
                        and call_open_col[0] is not None):
                    indent = u' ' * call_open_col[0]
                else:
                    indent = self._indent(len(stack) + wrap_depth[0] + branch_wrap[0])
                out_lines.append(indent + u' '.join(cur))
                del cur[:]
                if pending_else[0]:
                    # ELSE ветви CASE напечатан на уровне метки — его тело
                    # начинается со следующей строки, на уровне тел ветвей
                    # (для вложенного CASE — относительно его заголовка)
                    branch_wrap[0] = (case_hdr[-1] + 2 - len(stack)
                                      - wrap_depth[0] if case_hdr else 1)
                    pending_else[0] = False
            if reset_wrap:
                wrap_depth[0] = stack_floor[0]
                call_open_col[0] = None
            nospace_colon[0] = False
            nospace_comma[0] = False
            while pushes:
                stack.append(pushes.pop(0))

        def line_len():
            # ширина отступа — в колонках (таб = indent_spaces),
            # как её видит редактор CODESYS
            ind = self._indent_len(len(stack) + wrap_depth[0]
                                   + branch_wrap[0])
            return ind + len(u' '.join(cur))

        def case_active():
            """CASE в стеке или ещё только в отложенных открытиях
            (pushes применяются при выводе строки, а проверять CASE
            нужно уже во время заголовка 'CASE x OF 1:')."""
            return u'CASE' in stack or u'CASE' in pushes

        def comment_ev(first, last):
            """События для blank_before_comment/blank_after_comment —
            только для комментария на отдельной строке и только там,
            где пустые строки вообще допускаются (не в теле CASE,
            не в VAR-блоке при remove_blank_in_var)."""
            if stack and stack[-1] == u'CASE':
                return
            if s.remove_blank_in_var and stack \
                    and stack[-1].upper().startswith(u'VAR'):
                return
            events.append((u'comment_start', first, False, None))
            events.append((u'comment_end', last, False, None))

        def pop_for(name):
            """Снимает со стека верхний блок, если он закрывается name.
            Возвращает имя снятого блока (или None)."""
            if not stack:
                return None
            top = stack[-1]
            if _OPENERS.get(top) == name:
                stack.pop()
                return top
            if name in ('ELSE', 'ELSEIF') and top == 'IF':
                stack.pop()
                return 'IF'
            # ELSE ветви CASE не снимает CASE: ELSE печатается на уровне
            # ветвей, END_CASE снимет блок сам
            if name == 'UNTIL' and top == 'REPEAT':
                stack.pop()
                return 'REPEAT'
            return None

        for idx, (ttype, ttext, tline, tline_end) in enumerate(real):
            name = _NAME_TO_TYPE.get(ttype)

            # нормализация регистра ключевых слов

            if (s.keywords_upper and name is not None
                    and name not in ('IDENTIFIER', 'COMMENT',
                                     'LINE_COMMENT', 'WS')
                    and not name.endswith(u'_LITERAL')
                    and _KW_NAME_RE.match(name)):
                ttext = ttext.upper()

            # --- сохранение авторских пустых строк ПЕРЕД комментарием
            # (комментарий — токен, и общий контроль пропуска ниже он
            # не достигает из-за continue в ветке комментариев).
            # Только при keep_breaks: без «сохранения авторских
            # переносов» авторские пустые строки не сохраняются вовсе
            # (раскладку ведёт политика пустых строк blank_*). ---
            if name in ('COMMENT', 'LINE_COMMENT') \
                    and prev_line_end is not None \
                    and tline > prev_line_end + 1 and s.max_blank_lines > 0 \
                    and s.keep_breaks \
                    and not (stack and stack[-1] == u'CASE') \
                    and not (s.remove_blank_in_var and stack
                             and stack[-1].upper().startswith(u'VAR')):
                nb = min(tline - prev_line_end - 1, s.max_blank_lines)
                flush()
                if not (out_lines and out_lines[-1].strip() == u''):
                    for _ in range(nb):
                        out_lines.append(u'')

            # --- комментарии ---
            if name in ('COMMENT', 'LINE_COMMENT'):
                same_line = (cur and prev_line_end is not None
                             and tline == prev_line_end)
                tail_after_stmt = (not cur and prev_line_end is not None
                                   and tline == prev_line_end
                                   and out_lines and out_lines[-1].strip()
                                   and not out_lines[-1].lstrip()
                                   .startswith((u'(*', u'//')))
                if tail_after_stmt:
                    # комментарий в хвосте уже напечатанной строки кода
                    # (после ';' или закрывающего слова)
                    parts = ttext.split(u'\n')
                    head = parts[0].strip()
                    if head:
                        sep = u' ' if s.space_around_comment else u''
                        out_lines[-1] += sep + head
                    ind = self._indent(len(stack) + wrap_depth[0]
                                       + branch_wrap[0])
                    for ln in parts[1:]:
                        body_ln = ln.strip()
                        out_lines.append(ind + body_ln if body_ln else u'')
                elif same_line:
                    # хвостовой комментарий — остаётся на строке кода
                    # (многострочный блок: первая строка — в хвост,
                    # остальные — отдельными строками с отступом)
                    parts = ttext.split(u'\n')
                    head = parts[0].strip()
                    if head:
                        if s.space_around_comment:
                            cur.append(head)
                        else:
                            cur[-1] += head
                    flush(reset_wrap=False)
                    ind = self._indent(len(stack) + wrap_depth[0] + branch_wrap[0])
                    for ln in parts[1:]:
                        body_ln = ln.strip()
                        out_lines.append(ind + body_ln if body_ln else u'')
                elif name == 'LINE_COMMENT':
                    # комментарий на отдельной строке
                    flush(reset_wrap=False)
                    ind = self._indent(len(stack) + wrap_depth[0] + branch_wrap[0])
                    out_lines.append(ind + ttext.strip())
                    comment_ev(len(out_lines) - 1, len(out_lines) - 1)
                else:
                    flush(reset_wrap=False)
                    ind = self._indent(len(stack) + wrap_depth[0] + branch_wrap[0])
                    first = len(out_lines)
                    for ln in ttext.split(u'\n'):
                        # снимаем старый ведущий отступ — иначе каждый
                        # проход добавляет ещё один (неидемпотентность)
                        body_ln = ln.strip()
                        out_lines.append(ind + body_ln if body_ln else u'')
                    comment_ev(first, len(out_lines) - 1)
                prev_line_end = tline_end
                continue

            # --- перенос строки перед токеном (keep_breaks: до pop_for,
            # иначе закрывающий токен снимет блок до печати тела) ---
            # «Каждый оператор на своей строке» выключен: авторский перенос
            # ПОСЛЕ ';' сохраняется — новая строка там, где автор начал
            # нового оператора (операторы, записанные автором в одну строку,
            # остаются в одной).
            prev_semi = (idx > 0
                         and _NAME_TO_TYPE.get(real[idx - 1][0]) == 'SEMICOLON')
            if cur and prev_line_end is not None and tline > prev_line_end \
                    and ((s.keep_breaks and name != 'SEMICOLON')
                         or (not s.keep_breaks and not s.stmts_one_per_line
                             and prev_semi)):
                # авторский перенос длинной строки оформляем как наш перенос:
                # иначе второй проход напечатает продолжение без доп. отступа
                # (неидемпотентность)
                if label_join_next[0]:
                    # одиночный оператор ветви CASE приклеиваем к метке:
                    # перенос после метки не сохраняем
                    pass
                elif (s.keep_breaks
                      and limit and line_len() + 1 + len(ttext) > limit):
                    flush(reset_wrap=False)
                    wrap_depth[0] += 1
                else:
                    flush()
            if label_join_next[0]:
                label_join_next[0] = False

            # --- сохранение авторских пустых строк (как в 1.2):
            # между токенами был пропуск строк — вставляем до
            # max_blank_lines. Работает ТОЛЬКО при keep_breaks=True:
            # без «сохранения авторских переносов» авторские пустые
            # строки не сохраняются вовсе (раскладку ведёт политика
            # blank_*). В теле CASE (между метками) авторские пустые
            # строки не сохраняются — между метками их быть не должно
            # (вставляет отдельная настройка blank_around_case_labels).
            if prev_line_end is not None \
                    and tline > prev_line_end + 1 and s.max_blank_lines > 0 \
                    and s.keep_breaks \
                    and not (stack and stack[-1] == u'CASE') \
                    and not (s.remove_blank_in_var and stack
                             and stack[-1].upper().startswith(u'VAR')):
                nb = min(tline - prev_line_end - 1, s.max_blank_lines)
                flush()
                if not (out_lines and out_lines[-1].strip() == u''):
                    for _ in range(nb):
                        out_lines.append(u'')

            # --- закрытия/уровни: до печати строки ---
            popped = None
            if name in _CLOSERS or name in ('ELSE', 'ELSEIF', 'UNTIL'):
                # склеенная ветвь CASE: дописываем её операторы ДО
                # закрытия/ELSE, пока уровень ещё ветви CASE
                if branch_join[0] and cur:
                    flush()
                    branch_join[0] = False
                # доливаем отложенные открытия: при однострочном IF
                # (THEN и END_IF на одной строке) flush ещё не срабатывал
                # и 'IF' лежит в pushes, а не в стеке — иначе END_IF
                # снимет пустоту и уровень останется навсегда
                while pushes:
                    stack.append(pushes.pop(0))
                popped = pop_for(name)
                # закрывающие ключевые слова всегда с чистого уровня
                prev_branch = branch_wrap[0]
                wrap_depth[0] = stack_floor[0]
                branch_wrap[0] = 0
                if name in ('ELSE', 'ELSEIF') and popped == 'IF':
                    # ELSE ветви IF остаётся на уровне своей ветви CASE
                    branch_wrap[0] = prev_branch
                elif (prev_branch and popped in ('IF', 'FOR', 'WHILE',
                                                 'REPEAT')):
                    # END_* блока, открытого внутри ветви CASE, — на уровне
                    # его opener'а (т.е. с тем же branch_wrap, что у opener'а),
                    # а не на уровне метки ветви
                    branch_wrap[0] = prev_branch
                if popped == 'CASE' and case_hdr:
                    # «Пустые строки вокруг меток CASE»: пустая ПОСЛЕ
                    # последней ветви (перед END_CASE). Ненапечатанный хвост
                    # тела (keep_breaks) выводим до пустой.
                    if s.blank_around_case_labels:
                        if cur:
                            flush()
                        if out_lines and out_lines[-1].strip() != u'':
                            out_lines.append(u'')
                            forced_blanks.append(len(out_lines) - 1)
                    # END_CASE — на уровне, где записан его заголовок;
                    # последующие операторы (тело внешней ветви) — там же.
                    # Для вложенного CASE это возвращает уровень тела
                    # внешней ветви, а не «чистый» уровень стека.
                    popped_hdr = case_hdr.pop()
                    if case_lbl_seen:
                        case_lbl_seen.pop()
                    if case_join_bad:
                        case_join_bad.pop()
                    branch_wrap[0] = (popped_hdr - len(stack)
                                      - wrap_depth[0])
                    pending_else[0] = False
                label_stmt[0] = False
                branch_join[0] = False

            # новая метка CASE: допечатать предыдущую ветвь (в режиме
            # branch_join — склеенную; в режиме keep_breaks операторы
            # ветви могут ещё не напечатаны: автор вел их в одну строку
            # с предыдущим, и flush на ';' не делался)
            if idx in case_label_start and (branch_join[0] or cur):
                flush()
            if idx in case_label_start:
                # «Пустые строки вокруг меток CASE»: перед КАЖДОЙ меткой —
                # одна пустая (в т.ч. перед первой, после «CASE ... OF»).
                # Пустая, вставленная здесь, защищена от схлопывания
                # (forced_blanks) — иначе правило «пустая на границе
                # вложенности» её тут же уберёт (метка уровнем выше тела).
                if (s.blank_around_case_labels and case_hdr
                        and out_lines and out_lines[-1].strip() != u''):
                    out_lines.append(u'')
                    forced_blanks.append(len(out_lines) - 1)
                if case_hdr:
                    case_lbl_seen[-1] = True
                branch_join[0] = False

            # --- перенос строки перед токеном ---
            if cur and not s.keep_breaks:
                nl = (name in _NEWLINE_BEFORE
                      or name in _OPENER_KEYWORDS)
                if nl:
                    flush()

            # OF в CASE: 'CASE x OF' одной строкой, тело ветвей глубже
            # (вне CASE — например 'ARRAY[1..10] OF INT' — OF обычное слово)
            if name == 'OF' and case_active():
                cur.append(ttext)
                flush()
                # предрасчёт: есть ли в этом CASE многострочная ветвь
                # (для «Единый стиль меток CASE»); отступ меток — на
                # уровень глубже строки заголовка
                case_join_bad.append(_case_branches_multi(
                    real, idx, s,
                    self._indent_len(len(stack) + wrap_depth[0] + 1)))
                # заголовок CASE закончился — метки начинаются с чистого листа
                stmt_first_out[0] = None
                stmt_started[0] = False
                prev_line_end = tline_end
                last_txt[0] = ttext
                continue

            # --- учёт аргументов вызова ---
            if ttext == u'(':
                call_depth[0] += 1
                if call_depth[0] == 1:
                    call_args[0] = 0
            elif ttext == u')':
                if call_depth[0] > 0:
                    call_depth[0] -= 1
                    if call_depth[0] == 0:
                        stack_floor[0] = 0  # столбик аргументов закрыт
            elif ttext == u',' and call_depth[0] == 1:
                call_args[0] += 1

            # столбик аргументов: первый аргумент — со строки после '('
            if stack_after_open[0]:
                stack_after_open[0] = False
                if ttext != u')':
                    flush(reset_wrap=False)
                    stack_floor[0] = 1
                    wrap_depth[0] = max(wrap_depth[0], 1)

            # --- перенос длинных строк / столбик аргументов ---
            stack_break = (ttext == u',' and idx in stack_commas)
            if cur and not stack_break:
                if limit and line_len() + 1 + len(ttext) > limit:
                    # «Перенос на границе операторов»: если в строке уже
                    # есть завершённые операторы (';'), последний сдвигаем
                    # на следующую строку — граница МЕЖДУ операторами,
                    # следующая строка с обычным отступом (без доп.
                    # уровня). Повторяем, пока в строке не останется один
                    # (текущий) оператор; дальше — обычный перенос
                    # посередине выражения (+1 уровень отступа).
                    _popped = False
                    while (s.break_at_stmt_boundary and cur
                           and not pending_else[0]
                           and limit
                           and line_len() + 1 + len(ttext) > limit):
                        bi = -1
                        for _j in range(len(cur) - 1, -1, -1):
                            if cur[_j].endswith(u';'):
                                bi = _j
                                break
                        if bi < 0:
                            break
                        seg = u' '.join(cur[:bi + 1])
                        del cur[:bi + 1]
                        out_lines.append(
                            self._indent(len(stack) + wrap_depth[0]
                                         + branch_wrap[0]) + seg)
                        wrap_depth[0] = stack_floor[0]
                        _popped = True
                    if not _popped:
                        prev_txt = cur[-1][-1] if cur else u''
                        if (prev_txt in (u',', u'(')
                                or ttext.upper() in _BIN_OPS
                                or cur[-1].upper() in _WRAP_AFTER_OPS
                                or (branch_join[0]
                                    and cur[-1].endswith(u';'))):
                            flush(reset_wrap=False)
                            wrap_depth[0] += 1

            # токен стоит в начале печатной строки (до приклеивания его к
            # строке): событие «тело начинается» печатаем только для
            # оператора, стоящего на своей строке (иначе пустая строка
            # «перед телом» встанет не туда)
            tok_at_line_start = not cur

            # '(', ')', ',', '.', '..', '[', ']', '^' приклеиваются
            # '[' — только как индекс/размерность (после имени, '.', ')', ']',
            # '['); после ':=' , ',' и '(' — инициализатор, пишем с пробелом
            if cur and ttext in (u'(', u')', u'.', u'..', u'[', u']', u'^') \
                    and name != 'SEMICOLON' \
                    and not (ttext == u'['
                             and (idx in arr_opens
                                  or cur[-1].endswith(u':=')
                                  or cur[-1].endswith(u','))) \
                    and not (ttext == u'.' and s.space_around_dot
                             and _next_name(real, idx) != u'INTEGER_LITERAL'):
                cur[-1] += ttext
            elif cur and ttext == u',':
                if s.space_before_comma:
                    cur[-1] += u' ,'
                else:
                    cur[-1] += ttext
                if not s.space_after_comma:
                    # следующий токен приклеивается без пробела
                    nospace_comma[0] = True
            elif ttext == u':':
                # двоеточие: в CASE-теле — метка (вплотную), в объявлениях —
                # по настройкам space_before_colon / space_after_colon
                if case_active():
                    # новая метка — на уровне ветвей CASE, тело глубже
                    if branch_join[0]:
                        # дописать хвост предыдущей ветви перед новой меткой
                        flush()
                        branch_join[0] = False
                    # метка — на один уровень глубже строки, где записан
                    # заголовок этого CASE (для вложенного CASE сохраняет
                    # уровень относительно своего заголовка)
                    branch_wrap[0] = (case_hdr[-1] + 1 - len(stack)
                                      - wrap_depth[0] if case_hdr else 0)
                    if cur:
                        cur[-1] += u':'
                    else:
                        cur.append(u':')
                    # Оценка ветви: займёт ли тело больше одной строки.
                    # «Вшитая логика»: если да — тело всегда начинается
                    # со следующей строки (отступ относительно метки даёт
                    # branch_wrap+1), к метке не приклеивается.
                    _b_end, _b_len, _b_break = _branch_scan(real, idx + 1)
                    _line_ind = self._indent_len(len(stack) + wrap_depth[0]
                                                 + branch_wrap[0])
                    b_multi = ((_b_break and (s.keep_breaks
                                              or not s.stmts_one_per_line))
                               or (limit and _line_ind + len(u' '.join(cur))
                                   + 1 + _b_len > limit))
                    # «Единый стиль меток CASE»: если хоть одна ветвь
                    # этого CASE многострочная, «одиночный оператор на
                    # строке с меткой» в этом CASE не применяется
                    case_bad = (case_join_bad[-1]
                                if (s.case_uniform_labels and case_join_bad)
                                else False)
                    if (s.single_stmt_on_label_line
                            and not case_bad
                            and not b_multi
                            and _branch_single_stmt(real, idx + 1)
                            and (not s.keep_breaks
                                 or len(real) <= idx + 1
                                 or real[idx + 1][2] == tline)):
                        branch_join[0] = True
                        label_join_next[0] = True
                    elif (s.stmt_newline_after_label or s.keep_breaks \
                            or b_multi or case_bad):
                        # Метка — на своей строке: «с новой строки»
                        # включено, keep_breaks, либо тело ветви не
                        # влезает на строку с меткой (вшитая логика)
                        flush()
                        # тело ветви CASE — на уровень глубже метки
                        branch_wrap[0] += 1
                        label_stmt[0] = True
                        label_line[0] = tline
                    else:
                        # «с новой строки» и keep_breaks выключены, тело
                        # однострочное: операторы ветви пишутся в одну
                        # строку (с переносом по лимиту и доп. отступом
                        # продолжения)
                        branch_join[0] = True
                elif cur and not s.space_before_colon:
                    cur[-1] += u':'
                    if not s.space_after_colon:
                        nospace_colon[0] = True
                else:
                    cur.append(u':')
                    if not s.space_after_colon:
                        nospace_colon[0] = True
            # ';' приклеивается к предыдущему токену или к прошлой строке
            elif name == 'SEMICOLON':
                if cur:
                    cur[-1] += (u' ;' if s.space_before_semicolon
                                else ttext)
                elif (out_lines and out_lines[-1].strip() != u''
                        and not out_lines[-1].rstrip().endswith((u'*)', u'*/'))):
                    out_lines[-1] += (u' ;' if s.space_before_semicolon
                                      else ttext)
                elif (out_lines and out_lines[-1].strip() != u''):
                    # ';' после блочного комментария — дописываем в конец
                    # той же строки (комментарий уже напечатан)
                    out_lines[-1] += (u' ;' if s.space_before_semicolon
                                      else ttext)
                else:
                    cur.append(ttext)
                if label_stmt[0]:
                    # конец оператора ветви CASE. В режиме keep_breaks
                    # принудительный перенос не делаем: если автор
                    # продолжил строку, следующий оператор допишется к
                    # той же строке (разрывы по авторским переносам
                    # оформит общий keep-проверка выше; перед новой
                    # меткой/ELSE/END_CASE недопечатанное cur выведут
                    # их ветки). В обычном режиме — каждый оператор
                    # ветви на своей строке.
                    label_stmt[0] = False
                    if not s.keep_breaks:
                        flush()
            else:
                if nospace_colon[0] and cur:
                    cur[-1] += ttext
                    nospace_colon[0] = False
                elif nospace_comma[0] and cur:
                    cur[-1] += ttext  # ',b' — пробел после ',' отключён
                    nospace_comma[0] = False
                elif unary_next[0] and cur:
                    cur[-1] += ttext  # '-1', '+5' — знак вплотную
                    unary_next[0] = False
                elif cur and (cur[-1].endswith(u'(')
                              or cur[-1].endswith(u'..')
                              or cur[-1].endswith(u'[')
                              or (cur[-1].endswith(u'.')
                                  and not (s.space_around_dot
                                           and cur[-1] == u'.'))):
                    cur[-1] += ttext  # без пробела после '(', '..', '[' и '.'
                else:
                    cur.append(ttext)

            # --- инициализатор массива «столбиком» (stack_array_min) ---
            # '[' после ':=' / ',' / '[' при достаточном числе элементов
            # открывает столбик: первый элемент — со следующей строки,
            # каждый ',': с новой строки; индексация a[i] не разбивается.
            if ttext == u'[' and idx in arr_opens:
                arr_depth[0] += 1
                flush(reset_wrap=False)
                stack_floor[0] = max(stack_floor[0], 1)
                wrap_depth[0] = max(wrap_depth[0], 1)
            elif ttext == u']' and arr_depth[0] > 0:
                arr_depth[0] -= 1
                if arr_depth[0] == 0:
                    stack_floor[0] = 0
            elif ttext == u',' and idx in arr_commas:
                flush(reset_wrap=False)

            # --- унарный знак: после оператора/открывающей скобки/ключевого
            # слова '-1' и '+5' пишутся вплотную (как в 1.2) ---
            if ttext in (u'-', u'+') and (
                    not cur
                    or last_txt[0] in (u'(', u'[', u',', u':=', u'=', u'<>',
                                    u'<', u'>', u'<=', u'>=', u'+', u'-',
                                    u'*', u'/', u'^', u':', u'THEN',
                                    u'RETURN', u'UNTIL', u'TO', u'BY',
                                    u'NOT', u'OF', u'ELSE', u'DO',
                                    u'ELSIF', u'WHILE', u'REPEAT', u'IF',
                                    u'CASE', u'EXIT')):
                unary_next[0] = True

            # колонка после '(' вызова верхнего уровня — для выравнивания
            if ttext == u'(' and call_depth[0] == 1:
                call_open_col[0] = line_len()
                if idx in stack_opens:
                    stack_after_open[0] = True
            elif ttext == u')' and call_depth[0] == 0:
                call_open_col[0] = None

            # столбик аргументов: после запятой — новая строка (без
            # наращивания отступа и пустых строк между аргументами)
            if stack_break:
                flush(reset_wrap=False)

            # --- учёт блоков ---
            if name == 'REPEAT':
                pushes.append('REPEAT')
            elif name == 'CASE':
                pushes.append('CASE')  # CASE нет в _OPENER_KEYWORDS
                case_lbl_seen.append(False)
                # уровень строки, где записан заголовок — для меток/ELSE/
                # END_CASE этого (в т.ч. вложенного) CASE
                case_hdr.append(len(stack) + wrap_depth[0]
                                + branch_wrap[0])
            elif name in _OPENER_KEYWORDS:
                pushes.append(name)
            if name == 'FOR' or name == 'WHILE':
                pending_loop = name
            if name == 'THEN':
                pushes.append('IF')
            elif name == 'DO':
                pushes.append(pending_loop or 'FOR')
            elif name == 'ELSE' and popped == 'IF':
                pushes.append('IF')
            elif name == 'ELSE' and popped is None and case_active():
                # ELSE ветви CASE — на уровне меток (на один уровень глубже
                # заголовка CASE, для вложенного — относительно его);
                # тело — на уровне тел ветвей (после печати ELSE pending_else
                # вернёт branch_wrap на глубину тела)
                branch_wrap[0] = (case_hdr[-1] + 1 - len(stack)
                                  - wrap_depth[0] if case_hdr else -1)
                pending_else[0] = True
                if not s.stmt_newline_after_label:
                    branch_join[0] = True  # операторы ELSE — тоже в строку

            # --- события для политики пустых строк ---
            # внутри тела CASE (между метками) пустые строки не вставляются
            no_blank = case_active() and stack and stack[-1] == u'CASE'
            # границы оператора (высказывания): он кончается ';' или
            # закрывающим словом; новый начинается после THEN/DO/ELSE/
            # ELSEIF/UNTIL и после двоеточия метки CASE
            stmt_end = name == 'SEMICOLON' or name in _CLOSERS
            if name in ('IF', 'CASE', 'FOR', 'WHILE', 'REPEAT') \
                    and stmt_first_out[0] is None:
                # заголовок блок-оператора — с этой печатной строки
                stmt_first_out[0] = len(out_lines)
                stmt_started[0] = True
            elif not stmt_started[0] and not stmt_end:
                # первый токен обычного оператора (вызов, присваивание):
                # помним печатную строку, с которой он начинается
                stmt_started[0] = True
                if stmt_first_out[0] is None:
                    stmt_first_out[0] = len(out_lines)
            if stmt_end:
                # печатная строка, где оператор кончается: если строка ещё
                # собирается — len(out_lines); если токен уже приклеен к
                # напечатанной строке (';' после блочного комментария) —
                # последняя напечатанная
                end_line = len(out_lines) if cur else max(len(out_lines) - 1, 0)
                if stmt_first_out[0] is None:
                    stmt_first_out[0] = end_line
                # многострочный: оператор занимает несколько печатных
                # строк (разбитый/перенесённый вызов, присваивание;
                # блок-операторы тоже, но для них пустая строка ставится
                # по закрывающему слову)
                multiline = end_line > stmt_first_out[0]
                if not no_blank:
                    events.append(('stmt_end', end_line, multiline,
                                   name if name in _CLOSERS else None))
                stmt_first_out[0] = None
                stmt_started[0] = False
            if name in ('THEN', 'DO', 'ELSE', 'ELSEIF', 'UNTIL', 'REPEAT') \
                    or idx in case_label_colon:
                # после заголовка/метки начинается новый оператор.
                # REPEAT: тело начинается сразу после REPEAT (нет THEN/DO),
                # иначе первый оператор тела наследует строку REPEAT и
                # выдаётся за многострочный (ложная пустая перед UNTIL).
                stmt_first_out[0] = None
                stmt_started[0] = False
            if name in ('IF', 'CASE', 'FOR', 'WHILE', 'REPEAT') \
                    and not no_blank and tok_at_line_start:
                events.append(('body_start', len(out_lines), False, False))

            # --- перенос строки после токена ---
            # (OF: только внутри CASE; вне CASE — ARRAY[1..10] OF INT)
            # SEMICOLON: «каждый оператор на своей строке»
            # (stmts_one_per_line); в «склеенной» ветви CASE (оператор
            # приклеен к метке, branch_join) перенос после ';' подавлен —
            # но только у ПРЯМОГО оператора ветви (верх стека — сам CASE):
            # внутри вложенных блоков ветви (IF/FOR/...) операторы
            # разбиваются на строки как обычно.
            nxt = real[idx + 1][1].upper() if idx + 1 < len(real) else u''
            semi_no_break = (name == 'SEMICOLON' and (
                not s.stmts_one_per_line
                or (branch_join[0] and case_active()
                    and (not stack or stack[-1] == u'CASE'))))
            if not s.keep_breaks and (
                    (name in _NEWLINE_AFTER
                     and not (name == 'OF' and not case_active())
                     and not semi_no_break)
                    or name == 'REPEAT'
                    or (name in _OPENER_KEYWORDS
                        and name not in _HEADER_OPENERS
                        and not (name.startswith(u'VAR')
                                 and nxt in (u'RETAIN', u'CONSTANT',
                                             u'PERSISTENT', u'NON_RETAIN')))):
                flush()
            # RETAIN/CONSTANT после VAR* — в ту же строку, что и VAR
            if (name in (u'RETAIN', u'CONSTANT', u'PERSISTENT', u'NON_RETAIN')
                    and last_txt[0] is not None
                    and last_txt[0].upper().startswith(u'VAR')):
                flush()

            prev_line_end = tline_end
            last_txt[0] = ttext

        flush()
        result = self._blank_lines(out_lines, events, forced_blanks)
        # keep_breaks ПОДАВЛЯЕТ склейку: авторская раскладка IF (и в строку,
        # и с переносами) остаётся как у автора
        if s.single_line_if and not s.keep_breaks:
            result = self._join_single_line_ifs(result)
        result = self._align_columns(result)
        # чистим хвост
        while result and result[-1].strip() == u'':
            result.pop()
        return u'\n'.join(result)

    # -- компактный IF --------------------------------------------------------
    _IF_SIMPLE_BLOCKING = ('IF', 'FOR', 'WHILE', 'REPEAT', 'CASE', 'VAR',
                           'END_', 'ELSE', 'ELSIF', 'UNTIL', 'THEN')

    def _join_single_line_ifs(self, lines):
        """Настройка single_line_if: IF, у которого в каждой ветви не более
        одного простого оператора, записывается одной строкой:
        «IF bError THEN iCount := 0; ELSE iCount := iCount + 1; END_IF» —
        если результат влезает в max_line_length (0 = без ограничения).
        Ветвь ELSE необязательна."""
        s = self.s
        limit = s.max_line_length or 10 ** 9
        out = list(lines)
        i = 0
        n = len(out)
        while i < n:
            head = out[i].strip()
            if not head.startswith(u'IF ') or not head.endswith(u' THEN'):
                i += 1
                continue
            indent = out[i][:len(out[i]) - len(out[i].lstrip())]
            # ветвь THEN: ровно один оператор
            j = i + 1
            if j >= n:
                i += 1
                continue
            stmt1 = out[j].strip()
            if not stmt1 or stmt1.endswith(u':') or \
                    stmt1.upper().startswith(self._IF_SIMPLE_BLOCKING):
                i += 1
                continue
            k = j + 1
            tail = out[k].strip() if k < n else u''
            parts = None
            if tail == u'END_IF' or tail.startswith(u'END_IF'):
                parts = [head, stmt1, tail]
                k += 1
            elif tail == u'ELSE':
                m = k + 1
                if m < n:
                    stmt2 = out[m].strip()
                    t2 = out[m + 1].strip() if m + 1 < n else u''
                    if stmt2 and not stmt2.upper().startswith(
                            self._IF_SIMPLE_BLOCKING) \
                            and (t2 == u'END_IF'
                                 or t2.startswith(u'END_IF')):
                        parts = [head, stmt1, tail, stmt2, t2]
                        k = m + 2
            if parts is None:
                i += 1
                continue
            # в операторах не должно быть комментариев/переносов вызовов
            joined_body = u' '.join(parts[1:-1])
            if u'(*' in joined_body or u'//' in joined_body:
                i += 1
                continue
            one = u' '.join(parts)
            if len(indent) + len(one) <= limit:
                out[i:k] = [indent + one]
                n = len(out)
                # не двигаем i: склеенная строка не IF-заголовок
            i += 1
        return out

    # -- политика пустых строк -----------------------------------------------
    def _blank_lines(self, lines, events, forced=None):
        s = self.s
        forced_set = set(forced or ())

        def _indent_of(l):
            return len(l) - len(l.lstrip())

        # 1) схлопывание авторских серий пустых строк до max_blank_lines
        #    + 1.5) удаление авторских пустых на границе выхода из блока:
        #    следующая непустая строка УРОВНЕМ НИЖЕ предыдущей — операторы
        #    вложены, пустая только расходует место (то же правило, что
        #    для вставок blank_*: только между соседями на одном уровне).
        #    idx_map: индекс строки в `lines` -> индекс в `cleaned`
        #    (None, если строка сброшена).
        n = len(lines)
        prev_nb = []
        last = -1
        for ln in lines:
            prev_nb.append(last)
            if ln.strip() != u'':
                last = len(prev_nb) - 1
        next_nb = []
        last = n
        for k in range(n - 1, -1, -1):
            next_nb.append(last)
            if lines[k].strip() != u'':
                last = k
        next_nb.reverse()

        cleaned = []
        idx_map = []
        run = 0
        for i, ln in enumerate(lines):
            if ln.strip() == u'':
                run += 1
                if i in forced_set:
                    # пустая, вставленная настройкой (между метками CASE),
                    # — не трогать ни схлопыванием, ни правилом границы
                    idx_map.append(len(cleaned))
                    cleaned.append(ln)
                    continue
                p, q = prev_nb[i], next_nb[i]
                drop_run = (p >= 0 and q < n
                            and _indent_of(lines[q]) < _indent_of(lines[p]))
                # схлопывание авторских серий — только при keep_breaks:
                # без него авторских пустых в `lines` нет (они не
                # сохраняются), а вставленные политикой пустые лимитом
                # не ограничиваются
                if drop_run or (s.keep_breaks and run > s.max_blank_lines):
                    idx_map.append(None)
                    continue
            else:
                run = 0
            idx_map.append(len(cleaned))
            cleaned.append(ln)
        # 2) досыпка гарантированных минимумов: «не менее N пустых строк
        #    до/после оператора». Вставка — только если соседняя строка
        #    (до/после пустых) НА ТОМ ЖЕ УРОВНЕ отступа: операторы идут
        #    друг за другом на одном уровне. Пустая на границе вложенности
        #    (перед END внешнего блока, после THEN в начале тела) не
        #    ставится. Авторские строки (уже ограниченные max_blank_lines
        #    и правилом 1.5) не удаляются; если их меньше N — добавляем.
        #    run_pos — индекс ПЕРВОЙ строки серии (в координатах `out`);
        #    «после строки i» и «перед строкой j» на одну и ту же серию
        #    дают одинаковый run_pos — берём наибольший счёт.
        out = list(cleaned)

        def _next_nonblank(i):
            q = i + 1
            while q < len(out) and out[q].strip() == u'':
                q += 1
            return q if q < len(out) else None

        def _prev_nonblank(i):
            q = i - 1
            while q >= 0 and out[q].strip() == u'':
                q -= 1
            return q if q >= 0 else None

        req = {}
        for kind, line_idx, multiline, closer in events:
            if not (0 <= line_idx < len(idx_map)):
                continue
            base = idx_map[line_idx]
            if base is None:
                continue
            run_pos = None
            if kind == 'stmt_end':
                if closer == u'END_VAR':
                    cnt = s.blank_after_var
                elif closer is not None:
                    cnt = s.blank_after_body
                elif multiline:
                    cnt = s.blank_after_multiline
                else:
                    cnt = 0
                if cnt > 0:
                    nxt = _next_nonblank(base)
                    if nxt is not None \
                            and _indent_of(out[nxt]) == _indent_of(out[base]):
                        run_pos = base + 1
            elif kind == 'body_start':
                cnt = s.blank_before_body
                if cnt > 0:
                    prv = _prev_nonblank(base)
                    if prv is not None \
                            and _indent_of(out[prv]) == _indent_of(out[base]):
                        r = 0
                        q = base - 1
                        while q >= 0 and out[q].strip() == u'':
                            r += 1
                            q -= 1
                        run_pos = base - r
            elif kind == 'comment_start':
                # не менее N пустых перед комментарием (на отдельной
                # строке) — только если предыдущая строка на том же
                # уровне (тот же принцип, что для body_start)
                cnt = s.blank_before_comment
                if cnt > 0:
                    prv = _prev_nonblank(base)
                    if prv is not None \
                            and _indent_of(out[prv]) == _indent_of(out[base]):
                        r = 0
                        q = base - 1
                        while q >= 0 and out[q].strip() == u'':
                            r += 1
                            q -= 1
                        run_pos = base - r
            elif kind == 'comment_end':
                # не менее N пустых после комментария — только если
                # следующая строка на том же уровне (как для stmt_end)
                cnt = s.blank_after_comment
                if cnt > 0:
                    nxt = _next_nonblank(base)
                    if nxt is not None \
                            and _indent_of(out[nxt]) == _indent_of(out[base]):
                        run_pos = base + 1
            if run_pos is not None and run_pos > 0:
                req[run_pos] = max(req.get(run_pos, 0), cnt)
        # применяем с конца, чтобы индексы не поехали
        for run_pos in sorted(req.keys(), reverse=True):
            cnt = req[run_pos]
            if s.blank_at_end == 0 and run_pos >= len(out) \
                    and all(l.strip() == u'' for l in out[run_pos:]):
                continue
            run = 0
            for l in out[run_pos:]:
                if l.strip() == u'':
                    run += 1
                else:
                    break
            need = cnt - run
            if need > 0:
                out[run_pos:run_pos] = [u''] * need
        return out

    # -- выравнивание в столбики ---------------------------------------------
    def _align_columns(self, lines):
        s = self.s

        def indent_of(ln):
            return len(ln) - len(ln.lstrip(u' '))

        def code_part(ln):
            # код без хвостового //-комментария (вне строковых литералов)
            in_str = False
            i = 0
            while i < len(ln) - 1:
                c = ln[i]
                if c == u"'":
                    in_str = not in_str
                elif not in_str and c == u'/' and ln[i + 1] == u'/':
                    return ln[:i], ln[i:]
                i += 1
            return ln, u''

        def no_str(cc):
            # код БЕЗ содержимого строковых литералов: ':' и '//' внутри
            # строки ('msg := "ошибка: смотрите";') не должны ломать
            # распознавание присваиваний/объявлений
            out = []
            in_str = False
            i = 0
            while i < len(cc):
                c = cc[i]
                if in_str:
                    if c == u"'":
                        if i + 1 < len(cc) and cc[i + 1] == u"'":
                            i += 1  # '' — экранированная кавычка
                        else:
                            in_str = False
                else:
                    if c == u"'":
                        in_str = True
                    else:
                        out.append(c)
                i += 1
            return u''.join(out)

        groups = []
        # строки внутри CASE-заголовков/ветвей не выравниваем как объявления
        in_case = [False] * len(lines)
        case_id = [0] * len(lines)   # глубина CASE для строки (0 — вне CASE)
        cdepth = 0
        for k, ln in enumerate(lines):
            t = ln.strip()
            if t.upper().startswith(u'CASE') and t.upper().endswith(u'OF'):
                cdepth += 1
            elif t.upper() == u'END_CASE' and cdepth > 0:
                cdepth -= 1
            in_case[k] = cdepth > 0
            case_id[k] = cdepth
        i = 0
        while i < len(lines):
            ln = lines[i]
            t = ln.strip()
            if not t or in_case[i]:
                i += 1
                continue
            pred = None
            cc0 = code_part(ln)[0]
            ns0 = no_str(cc0)
            if s.align_assignments and u':=' in ns0 \
                    and u':' not in ns0.replace(u':=', u''):
                pred = 'assign'
            elif s.align_var_declarations \
                    and u':' in ns0.replace(u':=', u'') \
                    and cc0.rstrip().endswith(u';') \
                    and u'(' not in ns0.split(u':')[0]:
                pred = 'decl'
            # Наша правка: хвостовые комментарии выравниваются ОТДЕЛЬНЫМ
            # вторым проходом ниже — иначе строка «объявление с := и
            # комментарием» уходила в группу eol и её ':=' не выравнивался.
            if pred is None:
                i += 1
                continue
            base_ind = indent_of(ln)
            j = i
            while j < len(lines):
                lj = lines[j]
                if not lj.strip() or indent_of(lj) != base_ind:
                    break
                cj = code_part(lj)[0] if pred == 'eol' else lj
                ok = False
                if pred == 'assign':
                    cc = no_str(code_part(lj)[0])
                    ok = (u':=' in cc
                          and u':' not in cc.replace(u':=', u''))
                elif pred == 'decl':
                    cc = no_str(code_part(lj)[0])
                    ok = (u':' in cc.replace(u':=', u'')
                          and cc.rstrip().endswith(u';')
                          and u'(' not in cc.split(u':')[0])
                else:
                    code, cmt = code_part(lj)
                    ok = bool(cmt) and bool(code.strip())
                if not ok:
                    break
                j += 1
            if j - i >= 2:
                groups.append((pred, i, j))
            i = j if j > i else i + 1

        # «Выравнивание по ':=' внутри CASE»: внутри CASE ищем серии подряд
        # идущих присваиваний в теле ветви (рядовые строки одного отступа,
        # ЛЕВАЯ часть — идентификатор с точками, без метки перед ':=':
        # меточные строки «1: ...» и «a.b: ...» не подходят и обрывают серию).
        # Вложенные CASE и END_CASE не мешают: это тоже строки внутри CASE.
        if s.align_case_assignments:
            lhs = re.compile(
                u"^[A-Za-z_][A-Za-z0-9_]*(?:\\.[A-Za-z_][A-Za-z0-9_]*)*"
                u"\\s*:=")

            def case_col(k):
                ln = lines[k]
                if not in_case[k] or not ln.strip():
                    return None
                code, _cmt = code_part(ln)
                # code_part оставляет начальные пробелы отступа
                if not lhs.match(code.lstrip()):
                    return None
                return indent_of(ln) + code.find(u':=')

            i = 0
            while i < len(lines):
                col_i = case_col(i)
                if col_i is None:
                    i += 1
                    continue
                base_ind = indent_of(lines[i])
                j = i + 1
                while j < len(lines):
                    if (not in_case[j] or not lines[j].strip()
                            or indent_of(lines[j]) != base_ind
                            or case_col(j) is None):
                        break
                    j += 1
                if j - i >= 2:
                    groups.append((u'case', i, j))
                i = j if j > i else i + 1

        # «Выравнивание оператора по метке»: одиночные ветви CASE
        # «метка: оператор;» — первый символ оператора в одной колонке
        # после самой длинной метки этого CASE (группа — метки одного
        # CASE и одного отступа: вложенные CASE имеют другой отступ и
        # не мешают; многострочные ветви «метка:» сами по себе — не
        # одиночные, в группу не входят).
        if s.align_case_label_stmt:
            lbl_re = re.compile(
                u"^([A-Za-z0-9_#][A-Za-z0-9_.#]*"
                u"(?:[.,][A-Za-z0-9_#][A-Za-z0-9_.#]*)*)"
                u"\\s*:(.*)$")
            groups_lbl = {}
            for k in range(len(lines)):
                if not in_case[k] or not lines[k].strip():
                    continue
                t = lines[k].strip()
                if t.upper().startswith((u'CASE', u'ELSE', u'END_')):
                    continue
                m = lbl_re.match(t)
                if not m:
                    continue
                label, stmt = m.group(1), m.group(2)
                # не присваивание: после ':' метки не должно быть '='
                if (u':=' in label or u'(' in label or u';' in label
                        or not stmt.strip()
                        or stmt.lstrip()[:1] == u'='):
                    continue
                groups_lbl.setdefault((case_id[k], indent_of(lines[k])),
                                      []).append(k)
            for items in groups_lbl.values():
                if len(items) < 2:
                    continue
                labels = [lbl_re.match(lines[k].strip()).group(1)
                          for k in items]
                col = (indent_of(lines[items[0]])
                       + max(len(lb) for lb in labels) + 2)  # ':' + пробел
                for k in items:
                    t = lines[k].strip()
                    colon = t.find(u':')
                    first = len(t) - len(t[colon + 1:].lstrip())
                    sp = col - (indent_of(lines[k])
                                + len(lbl_re.match(t).group(1)) + 1)
                    if sp > 1 and first < col:
                        lines[k] = (u' ' * indent_of(lines[k])
                                     + t[:colon + 1] + u' ' * sp
                                     + t[first:])

        # Наша правка: «Выравнивание хвостовых комментариев» — отдельный
        # второй проход. Строка может состоять и в группе присваиваний/
        # объявлений (выравнивание ':=' и ':'), и в группе комментариев:
        # сначала применяются группы колонок, потом комментарии
        # докладываются до общей колонки. Серии того же вида, что раньше:
        # соседние строки одного отступа, у каждой — код и //-комментарий.
        if s.align_eol_comments:
            i = 0
            while i < len(lines):
                ln = lines[i]
                if not ln.strip() or in_case[i]:
                    i += 1
                    continue
                code_i, cmt_i = code_part(ln)
                if not cmt_i or not code_i.strip():
                    i += 1
                    continue
                base_ind = indent_of(ln)
                j = i
                while j < len(lines):
                    lj = lines[j]
                    if not lj.strip() or indent_of(lj) != base_ind:
                        break
                    code_j, cmt_j = code_part(lj)
                    if not cmt_j or not code_j.strip():
                        break
                    j += 1
                if j - i >= 2:
                    groups.append((u'eol', i, j))
                i = j if j > i else i + 1

        for pred, a, b in groups:
            if pred in ('assign', u'case'):
                cols = []
                for k in range(a, b):
                    code, _ = code_part(lines[k])
                    cols.append(indent_of(lines[k]) + code.find(u':='))
                col = max(cols)
                for k in range(a, b):
                    code, cmt = code_part(lines[k])
                    pos = indent_of(lines[k]) + code.find(u':=')
                    pad = u' ' * (col - pos)
                    lines[k] = (code[:code.find(u':=')] + pad + u':='
                                + code[code.find(u':=') + 2:] + cmt)
            elif pred == 'decl':
                # объявления: двоеточие в столбик; затем ':=' — в столбик
                # по ФАКТИЧЕСКИМ позициям после выравнивания двоеточий
                def colon_pos(code):
                    c = code.replace(u':=', u'\x00')
                    p = c.find(u':')
                    return p
                # 1) выравнивание двоеточий
                cols = [indent_of(lines[k])
                        + colon_pos(code_part(lines[k])[0])
                        for k in range(a, b)]
                col = max(cols)
                padded = []
                for k in range(a, b):
                    code, cmt = code_part(lines[k])
                    p = colon_pos(code)
                    pad = u' ' * (col - (indent_of(lines[k]) + p))
                    if pad:
                        code = code[:p] + pad + code[p:]
                    padded.append((k, code, cmt))
                # 2) выравнивание ':=': по умолчанию — только если он у ВСЕХ
                # строк группы; с align_var_assignments — у кого есть, тот
                # и выравнивается
                want_assign = all(u':=' in c for _, c, _ in padded) \
                    or s.align_var_assignments
                if want_assign:
                    acols = [indent_of(lines[k]) + c.find(u':=')
                             for k, c, _ in padded if u':=' in c]
                    if acols:
                        acol = max(acols)
                        for idx, (k, c, cmt) in enumerate(padded):
                            if u':=' not in c:
                                continue
                            ap = c.find(u':=')
                            pad2 = u' ' * (acol - (indent_of(lines[k]) + ap))
                            if pad2:
                                c = c[:ap] + pad2 + c[ap:]
                            padded[idx] = (k, c, cmt)
                for k, c, cmt in padded:
                    lines[k] = c + cmt
            else:  # eol
                col = max(indent_of(lines[k]) + len(code_part(lines[k])[0])
                          for k in range(a, b))
                for k in range(a, b):
                    code, cmt = code_part(lines[k])
                    cur_col = indent_of(lines[k]) + len(code)
                    lines[k] = code + u' ' * (col - cur_col) + cmt
        return lines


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
