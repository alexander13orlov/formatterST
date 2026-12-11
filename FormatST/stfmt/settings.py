# -*- coding: utf-8 -*-
"""STSettings — данные настроек движка. Заводские дефолты
с v1.18.2 — рабочий набор пользователя."""
# --- настройки (заводские дефолты — как у STweep 4.3.1) ---------------------
class STSettings(object):
    """Все настройки форматтера. Дефолты повторяют STweep 4.3.1."""

    def __init__(self):
        # --- отступ ---
        self.indent_spaces = 4          # IndentSize
        self.indent_use_tabs = False    # IndentStyle: Spaces
        # --- строки ---
        self.max_line_length = 170      # WrapLongLinesAt
        self.keep_breaks = False        # KeepExistingLineBreaks
        self.max_blank_lines = 0        # MaximumBlankLinesToKeep
        # --- пустые строки (BlankLineSettings) ---
        # Все blank_* — «не менее N» и только между соседями на ОДНОМ
        # уровне вложенности: на границе выхода из блока (следующая строка
        # уровнем ниже) пустая не вставляется, авторская там удаляется.
        self.blank_before_body = 1      # перед оператором с телом (IF/CASE...)
        self.blank_after_body = 1       # после оператора с телом (END_IF...)
        self.blank_after_multiline = 0  # после многострочного оператора
        self.blank_after_var = 1        # после VAR-блока (END_VAR)
        self.blank_before_comment = 0  # перед комментарием на отдельной строке
        self.blank_after_comment = 0   # после комментария на отдельной строке
        self.remove_blank_in_var = True  # убирать пустые строки внутри
                                          # VAR-блоков
        self.blank_at_end = 0  # 0 — в самый конец текста не вставлять пустую
        self.blank_around_case_labels = True  # пустые строки ВОКРУГ меток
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
        self.single_stmt_on_label_line = True  # одиночный оператор ветви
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
        self.break_at_stmt_boundary = True  # длинную строку разбивать в
                                             # первую очередь на границе
                                             # операторов (после ';'); если
                                             # границ нет — как обычно
                                             # (после ','/'('/оператора)
        # --- вызовы и перенос ---
        self.stack_args_min = 4         # аргументов >= N -> каждый на своей
                                        # строке (без пустых между ними)
        # --- выравнивание в столбики (AlignSimilarCodeInColumns) ---
        self.align_assignments = True
        self.align_eol_comments = False
        self.align_var_declarations = True
        self.align_var_assignments = True
        self.align_invocation_params = False
        self.align_case_assignments = True   # подряд идущие присваивания
                                              # в ветвях CASE — в столбик по ':='
        self.align_case_label_stmt = True    # одиночная ветвь CASE «метка:
                                              # оператор» — оператор в столбик
                                              # после самой длинной метки
        # --- инициализаторы массивов ---
        self.stack_array_min = 5        # элементов массива >= N -> столбиком,
                                        # как аргументы вызова (0 = никогда)
        # --- компактный IF ---
        self.single_line_if = False     # IF с одним оператором в ветви —
                                        # в одну строку (если влезает);
                                        # по умолчанию выключен (v1.20.5)
        # --- кодировка ---
        self.fix_encoding = True        # исправлять кракозябры в комментариях


DEFAULT_SETTINGS = STSettings()

