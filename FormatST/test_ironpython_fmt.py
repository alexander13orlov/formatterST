# -*- coding: utf-8 -*-
"""Проверка stfmt под IronPython 2.7 (clr + STParserNet.dll).

Запуск:  IronPython\net45\ipy.exe test_ironpython_fmt.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import stfmt

def _old():
    """Базовая линия прежних заводских дефолтов (до v1.18.2)."""
    s = stfmt.STSettings()
    s.keep_breaks = True
    s.max_blank_lines = 1
    s.single_line_if = False
    s.single_stmt_on_label_line = False
    s.blank_around_case_labels = False
    s.remove_blank_in_var = False
    s.break_at_stmt_boundary = False
    s.align_assignments = False
    s.align_var_assignments = False
    s.align_case_assignments = False
    s.align_case_label_stmt = False
    s.max_line_length = 150
    s.stack_args_min = 200
    return s

FAILS = []
N = [0]


def check(name, got, want):
    N[0] += 1
    if got != want:
        FAILS.append('%s\n  got : %r\n  want: %r' % (name, got, want))
        print('FAIL %s' % name)
    else:
        print('ok   %s' % name)


# 1. обычное форматирование
got = stfmt.format_text(
    u'IF bError THEN\niCount:=iCount+1;\nEND_IF\n', settings=_old())
check('indent', got[0],
      u'IF bError THEN\n    iCount := iCount + 1;\nEND_IF')
check('no errors', got[1], [])

# 2. вложенность + отступ
# (с 1.4.0: оператор после метки CASE — с новой строки,
#  внутри CASE пустых строк нет; настройки stmt_newline_after_label;
#  с 1.10.0: пустые только между соседями на одном уровне —
#  на границе вложенности (DO/END_FOR) их нет; ELSE — на уровне меток)
got = stfmt.format_text(
    u'FOR i:=1 TO 10 DO\nCASE x OF\n1: y:=1;\nELSE y:=2;\nEND_CASE;\nEND_FOR\n',
    settings=_old())
check('nested', got[0],
      u'FOR i := 1 TO 10 DO\n'
      u'    CASE x OF\n'
      u'        1:\n'
      u'            y := 1;\n'
      u'        ELSE y := 2;\n'
      u'    END_CASE;\n'
      u'END_FOR')

# 3. ошибка парсинга = не трогаем
bad = u'IF bError THEN\niCount := ;\n'
got = stfmt.format_text(bad)
check('refuse broken', got[0], bad)
check('refuse has errors', len(got[1]) > 0, True)

# 4. keep_breaks
got = stfmt.format_text(
    u'a := 1;\nb := 2;\n', keep_breaks=True)
check('keep_breaks', got[0], u'a := 1;\nb := 2;')

# 5. прагма Disable/Enable
got = stfmt.format_text(
    u'a:=1;\n{FMT.Disable}\nb   :=   2;\n{FMT.Enable}\nc:=3;\n')
check('pragma', got[0],
      u'a := 1;\n{FMT.Disable}\nb   :=   2;\n{FMT.Enable}\nc := 3;')

# 6. комментарии сохраняются (один пробел перед «//»: space_around_comment)
got = stfmt.format_text(
    u'(* шапка *)\na := 1; // хвост\n')
check('comments', got[0],
      u'(* шапка *)\na := 1; // хвост')

# 7. вложенные блочные комментарии
got = stfmt.format_text(
    u'(* a (* b *) c *)\nx := 1;\n')
check('nested comment', got[0],
      u'(* a (* b *) c *)\nx := 1;')

# 8. битовый доступ и пустой выходной параметр (диалект CODESYS)
check('bit access',
      stfmt.parse_errors(u'rdouts.0 := 1;'), [])
check('empty out param',
      stfmt.parse_errors(u'FB1(done=> , x:=1);'), [])

# 9. идемпотентность
src = u'IF a THEN\n\tb := 2;\nEND_IF\n'
once = stfmt.format_text(src)[0]
check('idempotent', stfmt.format_text(once)[0], once)

# 10. перенос длинной строки
long_ = u'x := ' + u' + '.join(u'aaaa%d' % i for i in range(30)) + u';'
got = stfmt.format_text(long_, max_line_length=60)[0]
check('wrap multiline', '\n' in got, True)
check('wrap no errors', stfmt.parse_errors(got), [])

print()
if FAILS:
    print('%d/%d FAILED' % (len(FAILS), N[0]))
    for f in FAILS:
        print(f)
    sys.exit(1)
print('ALL %d IRONPYTHON TESTS PASSED' % N[0])
