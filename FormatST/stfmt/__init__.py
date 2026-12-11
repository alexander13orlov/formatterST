# -*- coding: utf-8 -*-
"""stfmt — ядро форматтера ST на ANTLR-парсере (пакет).

До 1.18.2 это был один модуль stfmt.py; разбивка на подмодули — чисто
структурная, публичный интерфейс не менялся:

  Текст разбирается ANTLR-грамматикой IEC61131 (TUM). Если есть ошибки
  парсинга — текст НЕ трогается (правило STweep: «отказ от правки
  непонятного кода»). Текст пересобирается по токенам (включая
  комментарии из HIDDEN-канала): отступы — по стеку блочных ключевых
  слов, переносы строк — по правилам или как в оригинале (keep_breaks).

Подмодули:
  parser_backend  подключение парсера gen_py (CPython) / STParserNet.dll (IronPython),
                  карты типов токенов и блочных слов
  log             журнал (Сообщения CODESYS / format_st.log)
  settings        STSettings — настройки движка
  mojibake        починка кракозябр в комментариях
  preprocess      вложенные (* *) комментарии, недостающие END_*
  parsing         проверка разбора (SLL -> LL), сообщения об ошибках
  tokutil         доступ к токенам (.NET/Python), сегменты {FMT.Disable}
  formatter       класс Formatter — ядро форматирования
  format_text     публичная точка входа

Используется и из CPython (отладка правил), и из IronPython (внутри
CODESYS, с C#-сборкой STParserNet вместо gen_py).
"""
# Единая версия FormatST — единственный источник; отсюда её берут
# stfmt_codedys.py (заголовок главного окна) и settings_dialog.py
# (заголовок окна настроек). Ведётся в История_версий.md.
VERSION = u"1.20.2"

from stfmt.parser_backend import (  # noqa: F401
    _BIN_OPS, _CLOSERS, _EOF, _Err, _ErrInt, _ErrToken, _HEADER_OPENERS,
    _IS_IRONPYTHON, _KW_NAME_RE, _LEVELERS, _NAME_TO_TYPE, _NEWLINE_AFTER,
    _NEWLINE_BEFORE, _OPENERS, _OPENER_KEYWORDS, _T, _WRAP_AFTER_OPS,
    LexerCls, ParserCls,
)
from stfmt.log import log, get_log, clear_log, _LOG  # noqa: F401
from stfmt.settings import STSettings, DEFAULT_SETTINGS  # noqa: F401
from stfmt.mojibake import fix_mojibake_comments  # noqa: F401
from stfmt.preprocess import (  # noqa: F401
    _flatten_nested_comments, _missing_end_word, _restore_nested,
)
from stfmt.parsing import (  # noqa: F401
    STFormatError, _fmt_parse_errors, _reserved_hint, parse_errors,
)
from stfmt.tokutil import (  # noqa: F401
    _GetTokIndex, _GetTokType, _Tok, _split_disable_regions,
    _strip_comment_markers, _tokens_with_hidden,
)
from stfmt.formatter import Formatter  # noqa: F401
from stfmt.format_text import format_text  # noqa: F401

__all__ = [
    'STSettings', 'DEFAULT_SETTINGS', 'format_text', 'parse_errors',
    'STFormatError', 'fix_mojibake_comments', 'Formatter',
    'log', 'get_log', 'clear_log',
]
