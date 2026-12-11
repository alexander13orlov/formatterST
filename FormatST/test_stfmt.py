# -*- coding: utf-8 -*-
"""Тесты ядра форматтера stfmt (шаг 2 гибрида)."""
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stfmt  # noqa: E402

FB_SAMPLE = u"""FUNCTION_BLOCK FB_Test
VAR
        bError    : BOOL;
\t\tiCount : INT := 3;
END_VAR
IF bError THEN
  iCount := iCount + 1;
    sMsg := 'ok';
END_IF
END_FUNCTION_BLOCK
"""

BODY_SAMPLE = u"""IF bError THEN
        iCount := iCount + 1;
END_IF;
"""

failures = []


def check(name, cond, detail=u''):
    if cond:
        print('  OK   %s' % name)
    else:
        print('  FAIL %s  %s' % (name, detail))
        failures.append(name)


print('1) Парсер: валидный FB без ошибок')
check('parse_errors empty', stfmt.parse_errors(FB_SAMPLE) == [])

print('2) Парсер: невалидный код даёт ошибку')
check('parse_errors non-empty', stfmt.parse_errors(u'IF ( THEN ;') != [])

print('3) Форматирование: отступы нормализуются в 4 пробела, табы исчезают')
out, errs = stfmt.format_text(FB_SAMPLE)
check('no errors', errs == [], errs)
check('tabs gone', '\t' not in out)
check('4-space indent', u'        bError : BOOL;' in out, repr(out))

print('4) Вложенность: тело IF на 1 уровень глубже END_IF')
lines = out.split('\n')
ln_if = [i for i, l in enumerate(lines) if l.strip().startswith('IF ')]
ln_body = [i for i, l in enumerate(lines) if 'iCount := iCount + 1;' in l]
ln_end = [i for i, l in enumerate(lines) if l.strip() == 'END_IF']
check('found lines', ln_if and ln_body and ln_end, out)
if ln_if and ln_body and ln_end:
    ind_if = len(lines[ln_if[0]]) - len(lines[ln_if[0]].lstrip())
    ind_body = len(lines[ln_body[0]]) - len(lines[ln_body[0]].lstrip())
    ind_end = len(lines[ln_end[0]]) - len(lines[ln_end[0]].lstrip())
    check('body deeper than IF', ind_body == ind_if + 4,
          '%s vs %s' % (ind_body, ind_if))
    check('END_IF at IF level', ind_end == ind_if)

print('5) Ошибка парсинга -> текст не трогаем')
bad = u'IF ( THEN ;'
out, errs = stfmt.format_text(bad)
check('unchanged', out == bad)
check('error reported', len(errs) == 1)

print('6) Прагма {FMT.Disable}: блок не трогается')
with_pragma = u"""IF bError THEN
    iCount := 1;
END_IF
{FMT.Disable}
     iCount     :=     2;
{FMT.Enable}
IF bError THEN
    iCount := 3;
END_IF
"""
_pragma_st = stfmt.STSettings()
_pragma_st.keep_breaks = True
_pragma_st.single_line_if = False
out, errs = stfmt.format_text(with_pragma, settings=_pragma_st)
check('verbatim block kept', u'     iCount     :=     2;' in out, repr(out))
check('rest formatted', u'    iCount := 1;' in out and u'    iCount := 3;' in out,
      repr(out))

print('7) keep_breaks: переносы оригинала сохраняются')
out, errs = stfmt.format_text(BODY_SAMPLE, keep_breaks=True)
check('no errors', errs == [], errs)
check('IF/body/END_IF still separate lines',
      len([l for l in out.split('\n') if l.strip()]) == 3, repr(out))

print('8) Комментарии сохраняются')
with_comments = u"""FUNCTION_BLOCK FB_C
VAR
    iA : INT; // счётчик
END_VAR
(* многострочный
   комментарий *)
iA := iA + 1;
END_FUNCTION_BLOCK
"""
out, errs = stfmt.format_text(with_comments)
check('no errors', errs == [], errs)
check('line comment kept', u'// счётчик' in out, repr(out))
check('block comment kept', u'(* многострочный' in out and u'комментарий *)' in out,
      repr(out))

print('9) Round-trip: отформатированный текст снова парсится без ошибок')
out, errs = stfmt.format_text(FB_SAMPLE)
check('re-parse clean', stfmt.parse_errors(out) == [])

print('10) Перенос длинных строк (лимит 60)')
long_fb = u"""FUNCTION_BLOCK FB_Long
VAR
    iA : INT;
END_VAR
IF bError THEN
    iResult := iFirstValue + iSecondValue + iThirdValue + iFourthValue;
END_IF
SomeFunctionCall(iFirstArgument, iSecondArgument, iThirdArgument, iFourthArg);
END_FUNCTION_BLOCK
"""
out, errs = stfmt.format_text(long_fb, max_line_length=60)
check('no errors', errs == [], errs)
long_lines = [l for l in out.split('\n') if len(l) > 60]
check('all lines <= 60', long_lines == [], repr(long_lines))
check('re-parse clean', stfmt.parse_errors(out) == [])
# продолжение на уровне глубже
lines = out.split('\n')
cont = [l for l in lines if l.startswith('        iFourthValue')]
check('continuation indented deeper',
      any(l.startswith(u' ' * (4 + 8)) and l.strip().startswith(u'+')
          for l in lines), repr(out))
check('no space before (', u'SomeFunctionCall(' in out, repr(out))

print('11) Идемпотентность переноса')
out2, errs2 = stfmt.format_text(out, max_line_length=60)
check('stable', out2 == out and errs2 == [], repr(out2))

print('12) keep_breaks: авторские переносы сохраняются, длинные строки режутся')
out3, errs3 = stfmt.format_text(long_fb, keep_breaks=True, max_line_length=60)
check('no errors', errs3 == [], errs3)
# длинная строка всё равно перенесена (как в STweep: KeepExistingLineBreaks
# сохраняет авторские переносы, WrapLongLinesAt режет длинные)
check('long line wrapped', not any(
    len(l) > 60 for l in out3.split('\n')), repr(out3))
check('re-parse clean', stfmt.parse_errors(out3) == [])
out4, errs4 = stfmt.format_text(out3, keep_breaks=True, max_line_length=60)
check('stable with keep_breaks', out4 == out3 and errs4 == [], repr(out4))

print('13) Настройки по умолчанию — рабочие настройки пользователя (v1.18.2)')
st = stfmt.STSettings()
check('indent 4', st.indent_spaces == 4)
check('tabs off', st.indent_use_tabs is False)
check('wrap 170', st.max_line_length == 170)
check('keep_breaks off', st.keep_breaks is False)
check('max blank 0', st.max_blank_lines == 0)
check('blank after body 1', st.blank_after_body == 1)
check('blank after multiline 0', st.blank_after_multiline == 0)
check('keywords upper', st.keywords_upper is True)
check('space after comma', st.space_after_comma is True)
check('no space before comma', st.space_before_comma is False)
check('stack_args_min 4', st.stack_args_min == 4)
check('align on by default', st.align_assignments is True
      and st.align_eol_comments is False
      and st.align_var_declarations is True
      and st.align_invocation_params is False
      and st.align_case_assignments is True
      and st.align_case_label_stmt is True
      and st.align_var_assignments is True)
check('single_line_if off by default (v1.20.5)', st.single_line_if is False
      and st.single_stmt_on_label_line is True
      and st.break_at_stmt_boundary is True
      and st.blank_around_case_labels is True
      and st.remove_blank_in_var is True)

print('14) Регистр ключевых слов (keywords_upper)')
out, errs = stfmt.format_text(u'if berror then\nicount := 1;\nend_if')
check('no errors', errs == [], errs)
check('keywords upper', u'IF berror THEN' in out and u'END_IF' in out,
      repr(out))
check('identifiers untouched', u'berror' in out and u'icount' in out,
      repr(out))
st_lower = stfmt.STSettings()
st_lower.keywords_upper = False
out2, _ = stfmt.format_text(u'if b then\nx := 1;\nend_if',
                            settings=st_lower)
check('keywords_upper off', u'if b then' in out2, repr(out2))

print('15) Политика пустых строк (STweep-дефолты)')
src = (u'IF bError THEN\n'
       u'    iCount := 1;\n'
       u'    iCount := 2;\n'
       u'    iCount := 3;\n'
       u'END_IF\n'
       u'iCount := 4;\n')
out, errs = stfmt.format_text(src)
check('no errors', errs == [], errs)
# 3 пустые строки подряд схлопываются до 1
check('blank runs collapsed', u'\n\n\n' not in out, repr(out))
# пустая строка после END_IF (blank_after_body)
lines = out.split('\n')
check('blank after END_IF', lines[lines.index(u'END_IF') + 1] == u'',
      repr(out))

print('16) Столбик аргументов (stack_args_min)')
src = (u'FB_ManyArgs(a1, a2, a3, a4, a5, a6);\n'
       u'FB_FewArgs(a1, a2, a3);\n')
st_col = stfmt.STSettings()
st_col.keep_breaks = False
st_col.stack_args_min = 5
out, errs = stfmt.format_text(src, settings=st_col)
check('no errors', errs == [], errs)
check('many args stacked',
      u'FB_ManyArgs(\n    a1,\n' in out and u'a6);' in out, repr(out))
check('one per line', u'\n    a2,\n' in out and u'\n    a3,\n' in out, repr(out))
check('few args inline', u'FB_FewArgs(a1, a2, a3);' in out, repr(out))
# дефолт 200: ничего не перекладывает (задан явно: с v1.18.2 дефолт 4)
st200 = stfmt.STSettings()
st200.stack_args_min = 200
out2, _ = stfmt.format_text(src, settings=st200)
check('default 200 keeps inline',
      u'FB_ManyArgs(a1, a2, a3, a4, a5, a6);' in out2, repr(out2))

print('17) Выравнивание в столбики')
src = (u'iShort := 1;\n'
       u'iMuchLongerName := 2;\n'
       u'iMid := 3;\n')
st_al = stfmt.STSettings()
st_al.keep_breaks = False
st_al.align_assignments = True
out, errs = stfmt.format_text(src, settings=st_al)
check('no errors', errs == [], errs)
check('assignments aligned',
      u'iShort          := 1;' in out
      and u'iMuchLongerName := 2;' in out, repr(out))
st_eol = stfmt.STSettings()
st_eol.align_eol_comments = True
st_eol.align_assignments = False  # проверяем только комментарии
src2 = (u'iCount := 1; // счётчик\n'
        u'iTotalCount := 2; // сумма\n')
out2, _ = stfmt.format_text(src2, settings=st_eol)
check('eol comments aligned',
      u'iCount := 1;      // счётчик' in out2
      and u'iTotalCount := 2; // сумма' in out2, repr(out2))

print('18) Исправление кодировки + журнал')
moji_src = (u'// Àáâãäå, ïðèâåò ìèð\n'
            u'iCount := 1;  (* Ýòî êîììåíòàðèé *)\n')
stfmt.clear_log()
out, errs = stfmt.format_text(moji_src)
check('no errors', errs == [], errs)
check('cyrillic restored', u'Абвгде, привет мир' in out
      and u'Это комментарий' in out, repr(out))
logtxt = u'\n'.join(stfmt.get_log())
check('log has encoding entries', u'кодировка' in logtxt
      and u'строка 1' in logtxt, logtxt)
# лог пишет пары 'было' -> 'стало' через repr (%r: чтобы многострочные
# комментарии не рвали строку лога) — кракозябры в repr'е как \x-коды
check('log shows what->what', u'строка 1' in logtxt
      and u'->' in logtxt and u'\\xc0' in logtxt, logtxt)
# идемпотентность
out2, _ = stfmt.format_text(out)
check('encoding fix idempotent', out2 == out, repr(out2))

print('19) Журнал: отказ форматтера попадает в лог')
stfmt.clear_log()
bad = u'IF bError THEN\niCount := ;\nEND_IF'
out, errs = stfmt.format_text(bad)
check('unchanged', out == bad, repr(out))
check('error reported', errs != [])
check('refusal logged', any(u'не распознан' in m
                            for m in stfmt.get_log()),
      u'\n'.join(stfmt.get_log()))


def _case_slice(text):
    """Кусок текста от первой строки CASE до первого END_CASE."""
    lines = text.split(u'\n')
    for i, l in enumerate(lines):
        t = l.strip()
        if t.upper().startswith(u'CASE') and t.upper().endswith(u'OF'):
            for j in range(i, len(lines)):
                if lines[j].strip() == u'END_CASE':
                    return u'\n'.join(lines[i:j + 1])
    return u''


print('20) PLC_PRG метрологии (с объявлениями): 0 ошибок, идемпотентность')
import io as _io
import os as _os
_PLC = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)),
                     '_plcprg_full.st')
_src = _io.open(_PLC, encoding='utf-8').read()
_st = stfmt.STSettings()
_st.keep_breaks = False
_st.stmt_newline_after_label = False
_st.align_assignments = True
_st.indent_spaces = 5
_st.blank_around_case_labels = False  # регрессия «без пустых в CASE»
out, errs = stfmt.format_text(_src, settings=_st)
check('plcprg: no parse errors', errs == [], errs[:2])
out2, errs2 = stfmt.format_text(out, settings=_st)
check('plcprg: idempotent', out2 == out and errs2 == [], errs2[:2])
check('plcprg: VAR RETAIN on one line',
      any(l.strip().startswith(u'VAR RETAIN') for l in out.split(u'\n')))
check('plcprg: no blank lines inside CASE', u'\n\n' not in
      _case_slice(out), repr(_case_slice(out)))


print('21) 1.6.0: регрессии рефакторинга')
# a) упоминание END_PROGRAM в комментарии не блокирует POU без END_PROGRAM
#    (раньше: поиск подстроки «end_program» в тексте — дополнение не
#    срабатывало, секция целиком отклонялась)
src = (u'PROGRAM P\n'
       u'VAR\n'
       u'    iX : INT;\n'
       u'END_VAR\n'
       u'// здесь будет end_program\n'
       u'iX:=1;\n')
out, errs = stfmt.format_text(src)
check('END_ mention in comment: no errors', errs == [], errs)
check('END_ mention in comment: formatted', u'iX := 1;' in out
      and out != src, repr(out))
check('END_ mention in comment: idempotent',
      stfmt.format_text(out)[0] == out, repr(out))

# b) перенос длинной строки ПОСЛЕ оператора, если сам оператор в строку
#    влезает, а операнд — уже нет (раньше строка просто выходила за лимит)
st_wrap = stfmt.STSettings()
st_wrap.max_line_length = 30
src = u'x := aaaaaaaaa + bbbbbbbbb + ccccccc;\n'
out, errs = stfmt.format_text(src, settings=st_wrap)
check('wrap after op: no errors', errs == [], errs)
long_lines = [l for l in out.split('\n') if len(l) > 30]
check('wrap after op: all lines <= 30', long_lines == [], repr(long_lines))
out2, errs2 = stfmt.format_text(out, settings=st_wrap)
check('wrap after op: idempotent', out2 == out and errs2 == [], repr(out2))

# c) прагма {FormatST off} в //-комментарии (единственная форма,
#    которую примет CODESYS)
src = (u'// {FormatST off}\n'
       u'    iCount     :=     1;\n'
       u'// {FormatST on}\n'
       u'iCount := 2;\n')
out, errs = stfmt.format_text(src)
check('pragma in // comment: verbatim kept',
      u'    iCount     :=     1;' in out, repr(out))
check('pragma in // comment: rest formatted', u'iCount := 2;' in out,
      repr(out))
out2, _ = stfmt.format_text(out)
check('pragma in // comment: idempotent', out2 == out, repr(out2))

# d) текст прагмы в строковом литерале НЕ действует (раньше секция
#    ломалась: «s := '{FormatST off}';» отключала форматтер)
src = (u"s := '{FormatST off}';\n"
       u"iCount := 1;\n")
_st = stfmt.STSettings()
_st.align_assignments = False  # смысл теста — прагма, не выравнивание
out, errs = stfmt.format_text(src, settings=_st)
check('pragma in string literal: string intact',
      u"s := '{FormatST off}';" in out, repr(out))
check('pragma in string literal: rest formatted',
      u'iCount := 1;' in out, repr(out))

# e) space_around_dot: по умолчанию точка слитно, включено — с пробелами
src = u'x := a.b;\ny := rec.field2;\n'
out, errs = stfmt.format_text(src)
check('dot tight by default', errs == [] and u'a.b' in out and u'rec.field2'
      in out, repr(out) + u' ' + repr(errs))
st_dot = stfmt.STSettings()
st_dot.space_around_dot = True
out2, errs2 = stfmt.format_text(src, settings=st_dot)
check('dot spaced when enabled', errs2 == [] and u'a . b' in out2
      and u'rec . field2' in out2, repr(out2) + u' ' + repr(errs2))
out3, _ = stfmt.format_text(out2, settings=st_dot)
check('dot spaced idempotent', out3 == out2, repr(out3))

# f) space_around_comment: выключено — «//» приклеивается к коду
src = u'iCount := 1; // комментарий\n'
out, errs = stfmt.format_text(src)
check('comment space by default', u'; // комментарий' in out, repr(out))
st_cmt = stfmt.STSettings()
st_cmt.space_around_comment = False
out2, errs2 = stfmt.format_text(src, settings=st_cmt)
check('comment glued when disabled', u';// комментарий' in out2, repr(out2))
out3, _ = stfmt.format_text(out2, settings=st_cmt)
check('comment glued idempotent', out3 == out2, repr(out3))

# g) литералы не «капиализируются» keywords_upper
#    (16#1a / 3.14e10 раньше становились 16#1A / 3.14E10)
src = u'x := 16#1a;\ny := 3.14e10;\n'
out, errs = stfmt.format_text(src)
check('literals untouched by keywords_upper',
      u'16#1a' in out and u'3.14e10' in out, repr(out))

# h) мёртвые настройки из STSettings удалены
st = stfmt.STSettings()
check('dead settings removed',
      not hasattr(st, 'blank_at_start')
      and not hasattr(st, 'blank_before_multiline')
      and not hasattr(st, 'wrap_before_binop'))

# i) устаревшая прагма {FMT.Disable} теперь работает и в комментарии
src = (u'iCount := 1;\n'
       u'// {FMT.Disable}\n'
       u'   iCount     :=     2;\n'
       u'// {FMT.Enable}\n'
       u'iCount := 3;\n')
out, errs = stfmt.format_text(src)
check('legacy pragma in comment: verbatim kept',
      u'   iCount     :=     2;' in out, repr(out))
check('legacy pragma in comment: rest formatted',
      u'iCount := 1;' in out and u'iCount := 3;' in out, repr(out))

print('26) Политика пустых строк: авторские строки, минимумы, VAR')
# Тесты политики рассчитаны на прежние заводские дефолты (keep_breaks=True,
# max_blank_lines=1, remove_blank_in_var=False, single_line_if=False) —
# заданы явно, чтобы не зависеть от смены дефолтов в v1.18.2.
s26 = stfmt.STSettings()
s26.keep_breaks = True
s26.max_blank_lines = 1
s26.remove_blank_in_var = False
s26.single_line_if = False
s26.blank_after_multiline = 1
s26.blank_around_case_labels = False
s26.single_stmt_on_label_line = False
s26.break_at_stmt_boundary = False
s26.align_assignments = False
s26.align_var_assignments = False
s26.align_case_assignments = False
s26.align_case_label_stmt = False
s26.max_line_length = 150
BLANK_SRC = (
    u"FUNCTION_BLOCK FB\n"
    u"VAR\n"
    u"    a : INT;\n"
    u"    b : INT;\n"
    u"\n"
    u"    c : INT;\n"
    u"END_VAR\n"
    u"x := 1;\n"
    u"\n"
    u"\n"
    u"y := 2;\n"
    u"IF b > 0 THEN\n"
    u"    z := 3;\n"
    u"END_IF\n"
    u"w := 4;\n"
    u"END_FUNCTION_BLOCK\n"
)

# авторские пустые сохраняются (в т.ч. при keep_breaks=True),
# серии схлопываются до max_blank_lines
out, errs = stfmt.format_text(BLANK_SRC, settings=s26)
check('bl: no errors', errs == [], errs)
lines = out.split('\n')
i_a = lines.index(u'        a : INT;')
i_c = lines.index(u'        c : INT;')
check('bl: author blank in VAR kept',
      i_c == i_a + 3 and lines[i_a + 2] == u'', repr(lines[i_a:i_c + 2]))
i_x = lines.index(u'    x := 1;')
i_y = lines.index(u'    y := 2;')
check('bl: 2 author blanks collapsed to limit 1',
      i_y == i_x + 2 and lines[i_x + 1] == u'', repr(lines[i_x:i_y + 1]))

# remove_blank_in_var: в VAR убирает, в теле оставляет
s = stfmt.STSettings()
s.keep_breaks = True
s.max_blank_lines = 1
s.remove_blank_in_var = True
out, errs = stfmt.format_text(BLANK_SRC, settings=s)
lines = out.split('\n')
i_a = lines.index(u'        a : INT;')
i_c = lines.index(u'        c : INT;')
check('bl: remove_blank_in_var: no blank in VAR',
      i_c == i_a + 2, repr(lines[i_a:i_c + 2]))
i_x = lines.index(u'    x := 1;')
i_y = lines.index(u'    y := 2;')
check('bl: remove_blank_in_var: blank in body kept',
      i_y == i_x + 2, repr(lines[i_x:i_y + 1]))

# blank_after_body=2 не схлопывается лимитом max_blank_lines=1
s = stfmt.STSettings()
s.keep_breaks = True
s.single_line_if = False
s.blank_after_body = 2
out, errs = stfmt.format_text(BLANK_SRC, settings=s)
lines = out.split('\n')
i_ei = lines.index(u'    END_IF')
check('bl: blank_after_body=2 with limit 1',
      lines[i_ei + 1] == u'' and lines[i_ei + 2] == u''
      and lines[i_ei + 3] == u'    w := 4;',
      repr(lines[i_ei:i_ei + 4]))

# blank_before_body=0
s = stfmt.STSettings()
s.keep_breaks = True
s.single_line_if = False
s.blank_before_body = 0
out, errs = stfmt.format_text(BLANK_SRC, settings=s)
lines = out.split('\n')
i_if = [i for i, l in enumerate(lines) if l.strip() == u'IF b > 0 THEN'][0]
check('bl: blank_before_body=0',
      lines[i_if - 1] == u'    y := 2;', repr(lines[i_if - 2:i_if + 1]))

# blank_after_var=0
s = stfmt.STSettings()
s.keep_breaks = True
s.single_line_if = False
s.blank_after_var = 0
out, errs = stfmt.format_text(BLANK_SRC, settings=s)
lines = out.split('\n')
i_ev = lines.index(u'    END_VAR')
check('bl: blank_after_var=0',
      lines[i_ev + 1] == u'    x := 1;', repr(lines[i_ev:i_ev + 2]))

# blank_after_multiline: пустая после многострочного вызова
ML_SRC = (
    u"FUNCTION_BLOCK FB\n"
    u"VAR\n"
    u"    a : INT;\n"
    u"END_VAR\n"
    u"FB_Long( a := 1,\n"
    u"          b := 2 );\n"
    u"w := 4;\n"
    u"END_FUNCTION_BLOCK\n"
)
out, errs = stfmt.format_text(ML_SRC, settings=s26)
check('bl: ml no errors', errs == [], errs)
lines = out.split('\n')
i_end = [i for i, l in enumerate(lines) if l.strip() == u'b := 2);'][0]
check('bl: blank_after_multiline default 1',
      lines[i_end + 1] == u'' and lines[i_end + 2].strip() == u'w := 4;',
      repr(lines[i_end:i_end + 3]))
s = stfmt.STSettings()
s.keep_breaks = True
s.single_line_if = False
s.blank_after_multiline = 0
s.align_var_assignments = False
s.align_assignments = False
out, errs = stfmt.format_text(ML_SRC, settings=s)
print(u'DEBUG ML:', repr(out))
lines = out.split('\n')
i_end = [i for i, l in enumerate(lines) if l.strip() == u'b := 2);'][0]
check('bl: blank_after_multiline=0',
      lines[i_end + 1].strip() == u'w := 4;', repr(lines[i_end:i_end + 2]))

# идемпотентность с нестандартными настройками
s = stfmt.STSettings()
s.keep_breaks = True
s.single_line_if = False
s.blank_after_body = 2
s.max_blank_lines = 3
s.remove_blank_in_var = True
o1, _ = stfmt.format_text(BLANK_SRC, settings=s)
o2, _ = stfmt.format_text(o1, settings=s)
check('bl: idempotent', o1 == o2, repr(o2))

# 26.1 пустые — только между соседями на одном уровне вложенности:
# на границе выхода из блока (следующая строка уровнем ниже) пустая
# не вставляется и авторская удаляется.
NEST_SRC = (
    u"FUNCTION_BLOCK FB\n"
    u"VAR\n"
    u"    a : INT;\n"
    u"END_VAR\n"
    u"IF a > 0 THEN\n"
    u"    CASE a OF\n"
    u"        1:\n"
    u"            a := 1;\n"
    u"        2:\n"
    u"            IF a > 2 THEN\n"
    u"                a := 2;\n"
    u"            END_IF\n"
    u"    END_CASE\n"
    u"END_IF\n"
    u"a := 4;\n"
    u"END_FUNCTION_BLOCK\n"
)
out, errs = stfmt.format_text(NEST_SRC, settings=s26)
check('bl: nested no errors', errs == [], errs)
lines = out.split('\n')
i_ei1 = [i for i, l in enumerate(lines) if l.strip() == u'END_IF'][0]
i_ec = [i for i, l in enumerate(lines) if l.strip() == u'END_CASE'][0]
check('bl: nested: no blank between END_IF and outer END_CASE',
      lines[i_ei1 + 1] == u'        END_CASE', repr(lines[i_ei1:i_ei1 + 3]))
i_eif_out = [i for i, l in enumerate(lines)
             if l.strip() == u'END_IF'][1]
check('bl: nested: no blank between END_CASE and outer END_IF',
      lines[i_ec + 1] == u'    END_IF', repr(lines[i_ec:i_ec + 3]))
check('bl: nested: blank kept between sibling statements',
      lines[i_eif_out + 1] == u'' and lines[i_eif_out + 2] == u'    a := 4;',
      repr(lines[i_eif_out:i_eif_out + 4]))
o3, _ = stfmt.format_text(out, settings=s26)
check('bl: nested idempotent', o3 == out, repr(o3))

# перед вложенным оператором (после THEN) пустая не вставляется,
# между соседями на одном уровне — вставляется
NEST2_SRC = (
    u"FUNCTION_BLOCK FB\n"
    u"VAR\n"
    u"    a : INT;\n"
    u"END_VAR\n"
    u"IF a > 0 THEN\n"
    u"    IF a > 1 THEN\n"
    u"        a := 2;\n"
    u"    END_IF\n"
    u"    a := 3;\n"
    u"END_IF\n"
    u"a := 4;\n"
    u"END_FUNCTION_BLOCK\n"
)
out, errs = stfmt.format_text(NEST2_SRC, settings=s26)
check('bl: nested2 no errors', errs == [], errs)
lines = out.split('\n')
i_then = [i for i, l in enumerate(lines) if l.strip() == u'IF a > 0 THEN'][0]
check('bl: nested2: no blank after THEN before inner IF',
      lines[i_then + 1] == u'        IF a > 1 THEN',
      repr(lines[i_then:i_then + 3]))
i_ei_in = [i for i, l in enumerate(lines) if l.strip() == u'END_IF'][0]
check('bl: nested2: blank between sibling IF and assignment',
      lines[i_ei_in + 1] == u'' and lines[i_ei_in + 2] == u'        a := 3;',
      repr(lines[i_ei_in:i_ei_in + 4]))
i_ei_out = [i for i, l in enumerate(lines) if l.strip() == u'END_IF'][1]
check('bl: nested2: blank between outer END_IF and sibling',
      lines[i_ei_out + 1] == u'' and lines[i_ei_out + 2] == u'    a := 4;',
      repr(lines[i_ei_out:i_ei_out + 4]))

# авторская пустая на границе выхода из блока удаляется
NEST3_SRC = (
    u"FUNCTION_BLOCK FB\n"
    u"VAR\n"
    u"    a : INT;\n"
    u"END_VAR\n"
    u"IF a > 0 THEN\n"
    u"    a := 1;\n"
    u"\n"
    u"END_IF\n"
    u"a := 4;\n"
    u"END_FUNCTION_BLOCK\n"
)
out, errs = stfmt.format_text(NEST3_SRC, settings=s26)
lines = out.split('\n')
i_a1 = [i for i, l in enumerate(lines) if l.strip() == u'a := 1;'][0]
check('bl: author blank at block exit removed',
      lines[i_a1 + 1].strip() == u'END_IF', repr(lines[i_a1:i_a1 + 4]))

# REPEAT: первый оператор тела не считается многострочным —
# ложной пустой перед UNTIL нет; после блока (сосед) пустая есть
REP_SRC = (
    u"FUNCTION_BLOCK FB\n"
    u"VAR\n"
    u"    a : INT;\n"
    u"END_VAR\n"
    u"REPEAT\n"
    u"    a := a + 1;\n"
    u"UNTIL a > 5 END_REPEAT\n"
    u"a := 4;\n"
    u"END_FUNCTION_BLOCK\n"
)
out, errs = stfmt.format_text(REP_SRC, settings=s26)
check('bl: repeat no errors', errs == [], errs)
lines = out.split('\n')
i_inc = [i for i, l in enumerate(lines) if l.strip() == u'a := a + 1;'][0]
i_rep = [i for i, l in enumerate(lines) if u'UNTIL' in l][0]
check('bl: repeat: no blank before UNTIL',
      lines[i_inc + 1] == u'    UNTIL a > 5 END_REPEAT',
      repr(lines[i_inc:i_inc + 3]))
check('bl: repeat: blank after block before sibling',
      lines[i_rep + 1] == u'' and lines[i_rep + 2] == u'    a := 4;',
      repr(lines[i_rep:i_rep + 4]))
o4, _ = stfmt.format_text(out, settings=s26)
check('bl: repeat idempotent', o4 == out, repr(o4))

# 26.2 keep_breaks: авторские переносы сохраняются и внутри ветвей
# CASE (раньше оператор ветви принудительно разбивался на ';' —
# «сохранять авторские переносы» внутри CASE не работал). Метка —
# на своей строке, авторская раскладка ТЕЛА ветви сохраняется
# («a := 1; b := 2;» остаётся в одной строке)
KB_SRC = (
    u"FUNCTION_BLOCK FB\n"
    u"VAR\n"
    u"    a, b, c : INT;\n"
    u"    bDone : BOOL;\n"
    u"END_VAR\n"
    u"a := 1; b := 2;\n"
    u"CASE a OF\n"
    u"    0: a := 1; b := 2;\n"
    u"    42: bDone := TRUE;\n"
    u"ELSE\n"
    u"    a := 0;\n"
    u"    b := 0;\n"
    u"END_CASE;\n"
    u"END_FUNCTION_BLOCK\n"
)
s = stfmt.STSettings()
s.keep_breaks = True
out, errs = stfmt.format_text(KB_SRC, settings=s)
check('kb: keep no errors', errs == [], errs)
lines = out.split('\n')
i0 = [i for i, l in enumerate(lines) if l.strip() == u'0:'][0]
check('kb: keep: branch statements on author line kept together',
      lines[i0 + 1] == u'            a := 1; b := 2;',
      repr(lines[i0:i0 + 3]))
i42 = [i for i, l in enumerate(lines) if l.strip() == u'42:'][0]
check('kb: keep: next label on its own line',
      lines[i42] == u'        42:'
      and lines[i42 + 1] == u'            bDone := TRUE;',
      repr(lines[i42 - 1:i42 + 3]))
i_els = [i for i, l in enumerate(lines) if l.strip() == u'ELSE'][0]
check('kb: keep: author newline after ELSE kept',
      lines[i_els + 1] == u'            a := 0;',
      repr(lines[i_els - 1:i_els + 3]))
check('kb: keep: outside CASE author line kept (was working)',
      u'    a := 1; b := 2;' in lines, repr(lines))
o5, _ = stfmt.format_text(out, settings=s)
check('kb: keep idempotent', o5 == out, repr(o5))
# режим без keep_breaks не изменился: каждый оператор ветви на своей
# строке, даже если автор вел их в одну
s2 = stfmt.STSettings()
s2.keep_breaks = False
out2, errs = stfmt.format_text(KB_SRC, settings=s2)
lines2 = out2.split('\n')
j0 = [i for i, l in enumerate(lines2) if l.strip() == u'0:'][0]
check('kb: non-keep unchanged: one per line in branch',
      lines2[j0 + 1] == u'            a := 1;'
      and lines2[j0 + 2] == u'            b := 2;',
      repr(lines2[j0:j0 + 4]))

# 26.3 отступы вложенного CASE: метки/ELSE/END_CASE — относительно
# своего заголовка; после END_CASE операторы внешней ветви — на уровне
# тела ветви (раньше метки и END_CASE вложенного CASE сдвигались на
# уровень вверх). Метка `1:` — на своей строке, оператор — в теле
NC_SRC = (
    u"FUNCTION_BLOCK FB\n"
    u"VAR\n"
    u"    a, b : INT;\n"
    u"END_VAR\n"
    u"CASE a OF\n"
    u"    0:\n"
    u"        CASE b OF\n"
    u"            1: a := 1;\n"
    u"            ELSE a := 9;\n"
    u"        END_CASE\n"
    u"        a := 3;\n"
    u"    ELSE\n"
    u"        a := 2;\n"
    u"END_CASE\n"
    u"END_FUNCTION_BLOCK\n"
)
out3, errs = stfmt.format_text(NC_SRC, settings=s26)
check('nc: no errors', errs == [], errs)
lines = out3.split('\n')
i_hdr = [i for i, l in enumerate(lines) if l.strip() == u'CASE a OF'][0]
i_hdr2 = [i for i, l in enumerate(lines) if l.strip() == u'CASE b OF'][0]
i_l1 = [i for i, l in enumerate(lines) if l.strip() == u'1:'][0]
i_end2 = [i for i, l in enumerate(lines) if l.strip() == u'END_CASE'
          and i > i_hdr2][0]
i_after = [i for i, l in enumerate(lines) if l.strip() == u'a := 3;'][0]
i_els = [i for i, l in enumerate(lines) if l.strip() == u'ELSE'][0]
ind = lambda l: len(l) - len(l.lstrip())
check('nc: nested label deeper than its header',
      ind(lines[i_l1]) == ind(lines[i_hdr2]) + 4, repr(lines[i_hdr2:i_l1 + 2]))
check('nc: nested END_CASE at its header level',
      ind(lines[i_end2]) == ind(lines[i_hdr2]), repr(lines[i_hdr2:i_end2 + 1]))
check('nc: statement after nested CASE in outer branch body',
      ind(lines[i_after]) == ind(lines[i_hdr2]), repr(lines[i_end2:i_after + 1]))
check('nc: outer ELSE at label level',
      ind(lines[i_els]) == ind(lines[i_hdr]) + 4, repr(lines[i_els - 1:i_els + 2]))
o6, _ = stfmt.format_text(out3, settings=s26)
check('nc: idempotent', o6 == out3, repr(o6))

# 27. Работоспособность ВСЕХ настроек окна: каждая включается/выключается
# (или принимает два значения) и обязан менять результат — в ожидаемую
# сторону. Находятся именно те настройки, которые «ничего не делают».
def fmt_set(field, value, src):
    s = stfmt.STSettings()
    # базовая линия теста 27 — прежние дефолты (до v1.18.2), чтобы
    # проверялось именно действие включаемой настройки
    s.keep_breaks = True
    s.max_blank_lines = 1
    s.single_line_if = False
    s.single_stmt_on_label_line = False
    s.remove_blank_in_var = False
    s.blank_around_case_labels = False
    s.break_at_stmt_boundary = False
    s.align_assignments = False
    s.align_var_assignments = False
    s.align_case_assignments = False
    s.align_case_label_stmt = False
    s.max_line_length = 150
    s.stack_args_min = 200
    setattr(s, field, value)
    kw = {}
    if field == 'fix_encoding':
        # format_text по умолчанию fix_encoding=True независимо от settings
        kw = {'fix_encoding': value}
    out, errs = stfmt.format_text(src, settings=s, **kw)
    assert errs == [], (field, value, errs)
    return out

print('27) Настройки: каждая меняет результат')

# 27.1 indent_spaces
SRC = u"IF a > 0 THEN\n    b := 1;\nEND_IF\n"
check('st: indent_spaces 2 vs 4',
      u'\n  b := 1;\n' in fmt_set('indent_spaces', 2, SRC)
      and u'\n    b := 1;\n' in fmt_set('indent_spaces', 4, SRC))

# 27.2 indent_use_tabs
check('st: indent_use_tabs',
      '\t' in fmt_set('indent_use_tabs', True, SRC)
      and '\t' not in fmt_set('indent_use_tabs', False, SRC))

# 27.3 max_line_length
SRC = (u"a := f(veryLongArgumentName1, veryLongArgumentName2, "
       u"veryLongArgumentName3, veryLongArgumentName4, veryLongArgumentName5);\n")
o_long = fmt_set('max_line_length', 150, SRC)
o_short = fmt_set('max_line_length', 40, SRC)
check('st: max_line_length 150 vs 40',
      o_long.count('\n') < o_short.count('\n'), repr((o_long, o_short)))

# 27.4 keep_breaks
SRC = u"a := 1;\nb := 2; c := 3;\n"
check('st: keep_breaks True',
      u'b := 2; c := 3;' in fmt_set('keep_breaks', True, SRC))
o_nk = fmt_set('keep_breaks', False, SRC)
check('st: keep_breaks False (перепакетирование)',
      u'b := 2; c := 3;' not in o_nk
      and u'c := 3;' in [l.strip() for l in o_nk.split('\n')], repr(o_nk))

# 27.5 max_blank_lines
SRC = u"a := 1;\n\n\nb := 2;\n"
check('st: max_blank_lines 0 vs 1',
      u'\n\n' not in fmt_set('max_blank_lines', 0, SRC)
      and u'\n\n' in fmt_set('max_blank_lines', 1, SRC))

# 27.6 blank_before_body
SRC = u"a := 1;\nIF b > 0 THEN\n    c := 2;\nEND_IF\n"
check('st: blank_before_body 0 vs 1',
      u'a := 1;\n\nIF b > 0 THEN' in fmt_set('blank_before_body', 1, SRC)
      and u'a := 1;\n\nIF b > 0 THEN' not in fmt_set('blank_before_body', 0, SRC))

# 27.7 blank_after_body
SRC = u"IF b > 0 THEN\n    c := 2;\nEND_IF\na := 1;\n"
check('st: blank_after_body 0 vs 1',
      u'END_IF\n\na := 1;' in fmt_set('blank_after_body', 1, SRC)
      and u'END_IF\n\na := 1;' not in fmt_set('blank_after_body', 0, SRC))

# 27.8 blank_after_multiline
SRC = u"a := f(\n    x1, x2\n);\nb := 2;\n"
check('st: blank_after_multiline 0 vs 1',
      u');\n\nb := 2;' in fmt_set('blank_after_multiline', 1, SRC)
      and u');\n\nb := 2;' not in fmt_set('blank_after_multiline', 0, SRC))

# 27.9 blank_after_var
SRC = u"FUNCTION_BLOCK FB\nVAR\n    a : INT;\nEND_VAR\na := 1;\nEND_FUNCTION_BLOCK\n"
check('st: blank_after_var 0 vs 1',
      u'END_VAR\n\n    a := 1;' in fmt_set('blank_after_var', 1, SRC)
      and u'END_VAR\n\n    a := 1;' not in fmt_set('blank_after_var', 0, SRC))

# 27.10 blank_before_comment (новая: раньше не работала)
SRC = u"a := 1;\n// комментарий\nb := 2;\n"
check('st: blank_before_comment 0 vs 1',
      u'a := 1;\n\n// комментарий' in fmt_set('blank_before_comment', 1, SRC)
      and u'a := 1;\n// комментарий' in fmt_set('blank_before_comment', 0, SRC))

# 27.11 blank_after_comment (новая: раньше не работала)
check('st: blank_after_comment 0 vs 1',
      u'// комментарий\n\nb := 2;' in fmt_set('blank_after_comment', 1, SRC)
      and u'// комментарий\nb := 2;' in fmt_set('blank_after_comment', 0, SRC))

# 27.12 blank_*_comment не работают в теле CASE и на границе вложенности
SRC = (u"CASE a OF\n"
       u"    0:\n"
       u"        // внутри ветви\n"
       u"        b := 2;\n"
       u"END_CASE\n"
       u"b := 3;\n")
o_c = fmt_set('blank_before_comment', 1, SRC)
check('st: blank_before_comment off inside CASE branch',
      u'0:\n        // внутри ветви\n' in o_c
      or u'0:\n\n        // внутри ветви' not in o_c, repr(o_c))

# 27.13 remove_blank_in_var
SRC = u"FUNCTION_BLOCK FB\nVAR\n    a : INT;\n\n    b : INT;\nEND_VAR\nEND_FUNCTION_BLOCK\n"
o_rv = fmt_set('remove_blank_in_var', True, SRC)
o_kv = fmt_set('remove_blank_in_var', False, SRC)
check('st: remove_blank_in_var False vs True',
      u'INT;\n\n' in o_kv and u'INT;\n\n' not in o_rv, repr((o_kv, o_rv)))

# 27.14 keywords_upper
SRC = u"if a > 0 then\n    b := 1;\nend_if\n"
check('st: keywords_upper True vs False',
      u'IF' in fmt_set('keywords_upper', True, SRC)
      and u'if' in fmt_set('keywords_upper', False, SRC)
      and u'IF' not in fmt_set('keywords_upper', False, SRC))

# 27.15 space_before_comma
SRC = u"a := f(a, b);\n"
check('st: space_before_comma',
      u'a , b' in fmt_set('space_before_comma', True, SRC)
      and u'a , b' not in fmt_set('space_before_comma', False, SRC))

# 27.16 space_after_comma
check('st: space_after_comma',
      u'a, b' in fmt_set('space_after_comma', True, SRC)
      and u'a, b' not in fmt_set('space_after_comma', False, SRC))

# 27.17 space_before_semicolon
check('st: space_before_semicolon',
      u'f(a, b) ;' in fmt_set('space_before_semicolon', True, SRC)
      and u'f(a, b) ;' not in fmt_set('space_before_semicolon', False, SRC))

# 27.18 space_around_dot
SRC = u"a := obj.value;\n"
check('st: space_around_dot',
      u'obj . value' in fmt_set('space_around_dot', True, SRC)
      and u'obj . value' not in fmt_set('space_around_dot', False, SRC))

# 27.19 space_around_comment
SRC = u"a := 1; // c\n"
check('st: space_around_comment',
      u'1; // c' in fmt_set('space_around_comment', True, SRC)
      and u'1;// c' in fmt_set('space_around_comment', False, SRC))

# 27.20 space_before_colon / space_after_colon
SRC = u"FUNCTION_BLOCK FB\nVAR\n    x : INT;\nEND_VAR\nEND_FUNCTION_BLOCK\n"
check('st: space_before_colon',
      u'x: INT' in fmt_set('space_before_colon', False, SRC)
      and u'x : INT' in fmt_set('space_before_colon', True, SRC))
check('st: space_after_colon',
      u'x :INT' in fmt_set('space_after_colon', False, SRC)
      and u'x : INT' in fmt_set('space_after_colon', True, SRC))

# 27.21 stmt_newline_after_label (при выключенном keep_breaks; при
# включённом keep_breaks настройка подавляется — см. 27.32)
SRC = u"CASE a OF\n    1: b := 3;\nEND_CASE\n"
s = stfmt.STSettings()
s.keep_breaks = False
s.single_stmt_on_label_line = False
s.stmt_newline_after_label = True
o_lab, e_lab = stfmt.format_text(SRC, settings=s)
s.stmt_newline_after_label = False
o_join, e_join = stfmt.format_text(SRC, settings=s)
check('st: stmt_newline_after_label True',
      e_lab == []
      and u'1:' in [l.strip() for l in o_lab.split('\n')], repr(o_lab))
check('st: stmt_newline_after_label False (в строку)',
      e_join == [] and u'1: b := 3;' in o_join, repr(o_join))

# 27.21b single_stmt_on_label_line (keep_breaks выключен — иначе
# подавляет, см. 27.32)
SRC = (u"CASE a OF\n"
       u"    1:\n        b := 3;\n"
       u"    2:\n        b := 1;\n        b := 2;\n"
       u"END_CASE\n")
s = stfmt.STSettings()
s.keep_breaks = False
s.single_stmt_on_label_line = True
o_s1, e_s1 = stfmt.format_text(SRC, settings=s)
s.single_stmt_on_label_line = False
o_s0, e_s0 = stfmt.format_text(SRC, settings=s)
check('st: single_stmt_on_label_line True (в CASE с многострочной '
      'ветвью склеек нет — единый стиль)',
      e_s1 == [] and u'1: b := 3;' not in o_s1
      and u'1:' in [l.strip() for l in o_s1.split('\n')],
      repr(o_s1))
check('st: single_stmt_on_label_line False (операторы — с новой строки)',
      e_s0 == []
      and u'1:' in [l.strip() for l in o_s0.split('\n')], repr(o_s0))

# 27.22 stack_args_min
SRC = u"a := f(x1, x2, x3);\n"
o_stk = fmt_set('stack_args_min', 2, SRC)
o_one = fmt_set('stack_args_min', 200, SRC)
check('st: stack_args_min 2 vs 200',
      u'x1, x2, x3' in o_one
      and u'x1, x2, x3' not in o_stk
      and u'x1' in o_stk and u'x2' in o_stk and u'x3' in o_stk,
      repr((o_stk, o_one)))

# 27.23 align_assignments
SRC = u"a := 1;\nverylongname := 2;\n"
o_al = fmt_set('align_assignments', True, SRC)
o_na = fmt_set('align_assignments', False, SRC)
cols_al = [l.index(':=') for l in o_al.split('\n') if ':=' in l]
check('st: align_assignments',
      o_al != o_na and len(cols_al) == 2 and len(set(cols_al)) == 1,
      repr((o_al, o_na)))

# 27.24 align_eol_comments
SRC = u"a := 1; // one\nverylongname := 2; // two\n"
o_al = fmt_set('align_eol_comments', True, SRC)
o_na = fmt_set('align_eol_comments', False, SRC)
check('st: align_eol_comments',
      o_al != o_na, repr((o_al, o_na)))

# 27.25 align_var_declarations
SRC = u"FUNCTION_BLOCK FB\nVAR\n    a : INT;\n    verylongname : DINT;\nEND_VAR\nEND_FUNCTION_BLOCK\n"
o_al = fmt_set('align_var_declarations', True, SRC)
o_na = fmt_set('align_var_declarations', False, SRC)
check('st: align_var_declarations',
      o_al != o_na, repr((o_al, o_na)))

# 27.26 align_var_assignments (смешанная группа: ':=' не у всех;
# типы разной длины, чтобы выравнивание по ':' не выравнило ':=')
SRC = (u"FUNCTION_BLOCK FB\nVAR\n"
       u"    a : INT := 1;\n    bb : DINT;\n    cc : DINT := 2;\n"
       u"END_VAR\nEND_FUNCTION_BLOCK\n")
o_al = fmt_set('align_var_assignments', True, SRC)
o_na = fmt_set('align_var_assignments', False, SRC)
check('st: align_var_assignments',
      o_al != o_na, repr((o_al, o_na)))

# 27.27 align_invocation_params (лимит 50 заставляет разбить вызов)
SRC = u"a := fvv(argname1, argname2, argname3, argname4, argname5);\n"
s = stfmt.STSettings()
s.max_line_length = 50
s.align_invocation_params = True
o_al = stfmt.format_text(SRC, settings=s)[0]
s = stfmt.STSettings()
s.max_line_length = 50
s.align_invocation_params = False
o_na = stfmt.format_text(SRC, settings=s)[0]
check('st: align_invocation_params',
      o_al != o_na, repr((o_al, o_na)))

# 27.28 stack_array_min (инициализатор в VAR-объявлении)
SRC = u"FUNCTION_BLOCK FB\nVAR\n    arr : ARRAY[0..2] OF INT := [1, 2, 3];\nEND_VAR\nEND_FUNCTION_BLOCK\n"
o_stk = fmt_set('stack_array_min', 2, SRC)
o_one = fmt_set('stack_array_min', 0, SRC)
check('st: stack_array_min 2 vs 0',
      u'[1, 2, 3]' in o_one
      and u'[1, 2, 3]' not in o_stk, repr((o_stk, o_one)))

# 27.29 single_line_if (keep_breaks выключен — иначе подавляет, см. 27.32)
SRC = u"IF a > 0 THEN\n    b := 1;\nELSE\n    b := 2;\nEND_IF\n"
s = stfmt.STSettings()
s.keep_breaks = False
s.single_line_if = True
o_one, e_one = stfmt.format_text(SRC, settings=s)
s.single_line_if = False
o_mlt, e_mlt = stfmt.format_text(SRC, settings=s)
check('st: single_line_if',
      e_one == [] and e_mlt == []
      and u'IF a > 0 THEN b := 1; ELSE b := 2; END_IF' in o_one
      and u'IF a > 0 THEN b := 1; ELSE b := 2; END_IF' not in o_mlt,
      repr((o_one, o_mlt)))

# 27.30 fix_encoding (кракозябры cp1251->latin-1; строка собрана
# программно, чтобы литерал в исходнике теста не исказился кодировкой)
MOJI = u'значение'.encode('cp1251').decode('latin-1')
SRC = u"(* " + MOJI + u" *)\na := 1;\n"
o_fix = fmt_set('fix_encoding', True, SRC)
o_raw = fmt_set('fix_encoding', False, SRC)
check('st: fix_encoding',
      u'значение' in o_fix
      and u'значение' not in o_raw
      and MOJI in o_raw, repr((o_fix, o_raw)))

# 27.31 align_case_assignments (по ':=' в теле ветвей CASE)
SRC = (u"CASE a OF\n"
       u"    0:\n"
       u"        b := 1;\n"
       u"        verylongname := 2;\n"
       u"    1:\n"
       u"        b := 3;\n"
       u"END_CASE\n")
o_al = fmt_set('align_case_assignments', True, SRC)
o_na = fmt_set('align_case_assignments', False, SRC)
# колонки ':=': серия в ветви 0 выравнивается (21, 21), одиночное
# присваивание ветви 1 не затрагивается (10); без настройки — (10, 21, 10)
c_al = [l.index(u':=') for l in o_al.split('\n') if u':=' in l]
c_na = [l.index(u':=') for l in o_na.split('\n') if u':=' in l]
check('st: align_case_assignments',
      o_al != o_na and c_al == [21, 21, 10] and c_na == [10, 21, 10],
      repr((o_al, o_na)))
# идемпотентность: повторный прогон с той же настройкой не меняет текст
o_al2 = fmt_set('align_case_assignments', True, o_al)
check('st: align_case_assignments idempotent', o_al2 == o_al,
      repr((o_al, o_al2)))

# 27.32 keep_breaks подавляет настройки раскладки строк: метка всегда
# на своей строке (даже при выключенном «с новой строки»), авторская
# раскладка тела сохраняется; склейки single_stmt/single_line_if не
# ломают авторские переносы
# X-off («операторы в строку с меткой») при keep_breaks не действует:
# метка остаётся на своей строке, тело — как у автора
KB_XOFF = u"CASE a OF\n    1: y := 1; z := 2;\nEND_CASE\n"
s1 = stfmt.STSettings()
s1.keep_breaks = True
s1.stmt_newline_after_label = False
out51, e51 = stfmt.format_text(KB_XOFF, settings=s1)
check('27.32 keep+X-off: label stays on its own line',
      e51 == [] and u'    1:' in out51.split('\n')
      and u'    1: y := 1; z := 2;' not in out51, repr(out51))
check('27.32 keep+X-off: author body layout kept',
      u'        y := 1; z := 2;' in out51, repr(out51))
# без keep_breaks X-off действует: тело склеивается в строку с меткой
s2 = stfmt.STSettings()
s2.keep_breaks = False
s2.stmt_newline_after_label = False
out52, e52 = stfmt.format_text(KB_XOFF, settings=s2)
check('27.32 nokeep+X-off: body joined onto label line',
      e52 == [] and u'    1: y := 1; z := 2;' in out52, repr(out52))
# keep_breaks подавляет single_stmt: авторский перенос одиночного
# оператора с метки не склеивается
KB_SSO = u"CASE a OF\n    1:\n        y := 1;\nEND_CASE\n"
s3 = stfmt.STSettings()
s3.keep_breaks = True
s3.single_stmt_on_label_line = True
out53, e53 = stfmt.format_text(KB_SSO, settings=s3)
check('27.32 keep+single_stmt: author newline after label kept',
      e53 == [] and u'    1: y := 1;' not in out53
      and u'    1:' in out53.split('\n'), repr(out53))
s4 = stfmt.STSettings()
s4.keep_breaks = False
s4.single_stmt_on_label_line = True
out54, e54 = stfmt.format_text(KB_SSO, settings=s4)
check('27.32 nokeep+single_stmt: single stmt joined to label',
      e54 == [] and u'    1: y := 1;' in out54, repr(out54))
# keep_breaks подавляет single_line_if: авторский многострочный IF не
# склеивается в одну строку
KB_SLI = u"IF x THEN\n    y := 1;\nEND_IF\n"
s5 = stfmt.STSettings()
s5.keep_breaks = True
s5.single_line_if = True
out55, e55 = stfmt.format_text(KB_SLI, settings=s5)
check('27.32 keep+single_line_if: author IF stays multi-line',
      e55 == []
      and u'IF x THEN y := 1; END_IF' not in out55, repr(out55))

# 27.33 blank_around_case_labels: пустые ВОКРУГ меток CASE — перед
# первой меткой, между метками, после последней ветви (перед END_CASE);
# лимитом пустых не трогается
BLK_SRC = (u"CASE a OF\n"
           u"    1:\n"
           u"        y := 1;\n"
           u"    2:\n"
           u"        y := 2;\n"
           u"END_CASE\n")
o_b1 = fmt_set('blank_around_case_labels', True, BLK_SRC)
o_b0 = fmt_set('blank_around_case_labels', False, BLK_SRC)
lb1 = o_b1.split('\n')
lb0 = o_b0.split('\n')
i2 = [i for i, l in enumerate(lb1) if l.strip() == u'2:'][0]
i1 = [i for i, l in enumerate(lb1) if l.strip() == u'1:'][0]
ie = [i for i, l in enumerate(lb1) if l.strip() == u'END_CASE'][0]
j2 = [i for i, l in enumerate(lb0) if l.strip() == u'2:'][0]
check('27.33 on: blank before FIRST label, between labels, before END_CASE',
      lb1[i1 - 1] == u'' and lb1[i2 - 1] == u'' and lb1[ie - 1] == u''
      and lb1[i1 - 2].strip() == u'CASE a OF', repr(o_b1))
check('27.33 off: no blanks around labels',
      lb0[j2 - 1].strip() == u'y := 1;', repr(o_b0))
# идемпотентность: авторская пустая между метками не сохраняется
# (как и раньше), вставленная настройкой — остаётся одна
s_b = stfmt.STSettings()
s_b.keep_breaks = True
s_b.single_stmt_on_label_line = False
s_b.blank_around_case_labels = True
o_b2, _e = stfmt.format_text(o_b1, settings=s_b)
check('27.33 idempotent', o_b2 == o_b1, repr((o_b1, o_b2)))
# лимит «пустых подряд» не убирает вставленную (keep_breaks вкл, max=0)
s_b0 = stfmt.STSettings()
s_b0.keep_breaks = True
s_b0.single_stmt_on_label_line = False
s_b0.blank_around_case_labels = True
s_b0.max_blank_lines = 0
o_b3, _e = stfmt.format_text(BLK_SRC, settings=s_b0)
lb3 = o_b3.split('\n')
i2b = [i for i, l in enumerate(lb3) if l.strip() == u'2:'][0]
check('27.33 on+max0: forced blank survives the limit',
      lb3[i2b - 1] == u'', repr(o_b3))

# 27.34 align_case_label_stmt: операторы одиночных ветвей — в столбик
# после самой длинной метки; многострочные ветви не затрагиваются
LAL_SRC = (u"CASE cmd OF\n"
           u"    short: y := 1;\n"
           u"    verylonglabel: y := 2;\n"
           u"    mid: y := 3;\n"
           u"    multi:\n"
           u"        y := 4;\n"
           u"        z := 5;\n"
           u"END_CASE\n")
# одиночные ветви в одну строку с меткой сохраняются при keep_breaks
# только с single_stmt_on_label_line=True — ставим его в обоих прогонах
s_lx = stfmt.STSettings()
s_lx.align_case_label_stmt = True
s_lx.single_stmt_on_label_line = True
s_lx.case_uniform_labels = False   # в этом CASE есть многострочная ветвь:
                                   # без отключения 28.2 подавит склейку
o_l1, e_l1 = stfmt.format_text(LAL_SRC, settings=s_lx)
s_ly = stfmt.STSettings()
s_ly.single_stmt_on_label_line = True
s_ly.case_uniform_labels = False
s_ly.align_case_label_stmt = False   # «off»-прогон
o_l0, e_l0 = stfmt.format_text(LAL_SRC, settings=s_ly)
assert e_l1 == [] and e_l0 == []
ll1 = o_l1.split('\n')
c1 = [l.index(u'y := ') for l in ll1
      if l.strip().startswith((u'short:', u'verylonglabel:', u'mid:'))]
check('27.34 single branches aligned after longest label',
      c1 == [19, 19, 19], repr(o_l1))
check('27.34 multiline branch untouched',
      u'        y := 4;' in ll1 and u'        z := 5;' in ll1,
      repr(o_l1))
check('27.34 off: no alignment', o_l0 != o_l1, repr((o_l0, o_l1)))
s_l = stfmt.STSettings()
s_l.align_case_label_stmt = True
s_l.single_stmt_on_label_line = True
s_l.case_uniform_labels = False
o_l2, _e = stfmt.format_text(o_l1, settings=s_l)
check('27.34 idempotent', o_l2 == o_l1, repr((o_l1, o_l2)))

# 28.1 «вшитая логика» CASE: тело ветви, не влезающее на строку с меткой,
# всегда начинается со следующей строки и с отступом относительно метки
# (без настройки single_stmt_on_label_line — режим склейки ветви)
ML_SRC = (u"CASE MB_Request_.command OF\n"
          u"    control_commands.power_up:\n"
          u"        sysmem.SysMemCpy(ADR(factory_num), ADR(MB_Request_.data), 20);\n"
          u"        test_state := MB_Request_.command;\n"
          u"        xReadCsv := TRUE;\n"
          u"    control_commands.set_AI_point:\n"
          u"        sysmem.SysMemCpy(ADR(point_), ADR(MB_Request_.data), SIZEOF(point_));\n"
          u"        test_state := MB_Request_.command;\n"
          u"END_CASE\n")
s_ml = stfmt.STSettings()
s_ml.keep_breaks = False
s_ml.stmts_one_per_line = False
s_ml.stmt_newline_after_label = False
s_ml.single_stmt_on_label_line = False
o_ml, e_ml = stfmt.format_text(ML_SRC, settings=s_ml)
assert e_ml == [], e_ml
ml = o_ml.split('\n')
_ml_lbl = [i for i, l in enumerate(ml)
           if l.strip().startswith(u'control_commands.')][0]
check('28.1 label line has only the label',
      ml[_ml_lbl].strip().endswith(u':'), repr(o_ml))
check('28.1 body deeper than label and on next line',
      ml[_ml_lbl + 1].strip().startswith(u'sysmem.SysMemCpy')
      and (len(ml[_ml_lbl + 1]) - len(ml[_ml_lbl + 1].lstrip()))
      > (len(ml[_ml_lbl]) - len(ml[_ml_lbl].lstrip())), repr(o_ml))
o_ml2, _e = stfmt.format_text(o_ml, settings=s_ml)
check('28.1 idempotent', o_ml2 == o_ml, repr((o_ml, o_ml2)))

# 28.2 case_uniform_labels: если в CASE есть многострочная ветвь,
# «одиночный оператор на одной строке с меткой» в этом CASE не действует
UNI_SRC = (u"CASE cmd OF\n"
           u"    a: x := 1;\n"
           u"    control_commands.some_very_long_label_name_here_to_make_it_wrap:\n"
           u"        sysmem.SysMemCpy(ADR(factory_num), ADR(MB_Request_.data), 20);\n"
           u"        test_state := MB_Request_.command;\n"
           u"    b: y := 2;\n"
           u"END_CASE\n")
s_u1 = stfmt.STSettings()
s_u1.single_stmt_on_label_line = True
s_u1.keep_breaks = False
s_u1.case_uniform_labels = True
o_u1, e_u1 = stfmt.format_text(UNI_SRC, settings=s_u1)
assert e_u1 == [], e_u1
check('28.2 on: no glued statements in CASE with multiline branch',
      u'a: x := 1;' not in o_u1 and u'b: y := 2;' not in o_u1
      and u'    a:' in o_u1 and u'    b:' in o_u1, repr(o_u1))
s_u0 = stfmt.STSettings()
s_u0.single_stmt_on_label_line = True
s_u0.keep_breaks = False
s_u0.case_uniform_labels = False
o_u0, e_u0 = stfmt.format_text(UNI_SRC, settings=s_u0)
check('28.2 off: short labels keep glued statements',
      u'a: x := 1;' in o_u0 and u'b: y := 2;' in o_u0, repr(o_u0))
o_u2, _e = stfmt.format_text(o_u1, settings=s_u1)
check('28.2 idempotent', o_u2 == o_u1, repr((o_u1, o_u2)))

# 27.35 max_blank_lines работает только при keep_breaks: без него
# авторские пустые не сохраняются вовсе (лимит не нужен)
BL3_SRC = u"x := 1;\n\n\n\ny := 2;\n"
s_k1 = stfmt.STSettings()   # keep_breaks=True, max_blank_lines=1 (дефолты)
s_k1.keep_breaks = True     # с v1.18.2 заводской дефолт False — задаём явно
s_k1.max_blank_lines = 1    # с v1.18.2 заводской дефолт 0 — задаём явно
o_k1, e_k1 = stfmt.format_text(BL3_SRC, settings=s_k1)
check('27.35 keep+max1: run collapsed to 1',
      e_k1 == [] and o_k1 == u'x := 1;\n\ny := 2;', repr(o_k1))
s_k2 = stfmt.STSettings()
s_k2.keep_breaks = False
s_k2.max_blank_lines = 5    # без keep_breaks лимит не действует — и пустых
o_k2, e_k2 = stfmt.format_text(BL3_SRC, settings=s_k2)
check('27.35 nokeep: author blanks dropped regardless of max',
      e_k2 == [] and o_k2 == u'x := 1;\ny := 2;', repr(o_k2))

# 27.36 {attribute ...} — атрибуты объекта CODESYS: блок передаётся
# без изменений, остальное форматируется, ошибок разбора нет
ATTR_SRC = (u"{attribute 'pack_mode' := '0'}\n"
            u"FUNCTION_BLOCK FB_Attr\n"
            u"VAR\n"
            u"    \t bFlag  : BOOL;\n"
            u"    iCount : INT := 3;\n"
            u"END_VAR\n"
            u"END_FUNCTION_BLOCK\n")
o_a1, e_a1 = stfmt.format_text(ATTR_SRC)
check('27.36 attribute: no parse errors', e_a1 == [], repr((e_a1, o_a1)))
check('27.36 attribute: block intact, first line',
      o_a1.split('\n')[0] == u"{attribute 'pack_mode' := '0'}",
      repr(o_a1))
check('27.36 attribute: rest formatted',
      (u'    bFlag  : BOOL;' in o_a1 or u'    bFlag : BOOL;' in o_a1)
      and u'\t' not in o_a1, repr(o_a1))
# идемпотентность
o_a2, _e = stfmt.format_text(o_a1)
check('27.36 idempotent', o_a2 == o_a1, repr((o_a1, o_a2)))
# блок со строкой, содержащей ' внутри, и кириллицей
ATTR2_SRC = (u"{attribute 'note' := 'значение'}\n"
             u"FUNCTION_BLOCK FB_A2\n"
             u"VAR\n"
             u"    x : INT;\n"
             u"END_VAR\n"
             u"END_FUNCTION_BLOCK\n")
o_a3, e_a3 = stfmt.format_text(ATTR2_SRC)
check('27.36 attribute with cyrillic value: intact, no errors',
      e_a3 == [] and o_a3.split('\n')[0] == u"{attribute 'note' := 'значение'}",
      repr((e_a3, o_a3)))

# 27.37 stmts_one_per_line: каждый оператор на своей строке (при
# keep_breaks off). Вкл (по умолчанию): операторы из одной строки — на
# отдельных. Выкл: остаются в одной строке, пока влезает в лимит.
SOP_SRC = u"a := 1; b := 2; c := 3;\n"
s37 = stfmt.STSettings()
s37.keep_breaks = False
out37a, e37a = stfmt.format_text(SOP_SRC, settings=s37)
check('27.37 on (default): one statement per line',
      e37a == [] and out37a.split('\n') == [u'a := 1;', u'b := 2;',
                                            u'c := 3;'],
      repr(out37a))
s37b = stfmt.STSettings()
s37b.keep_breaks = False
s37b.stmts_one_per_line = False
out37b, e37b = stfmt.format_text(SOP_SRC, settings=s37b)
check('27.37 off: statements stay on one line (fits limit)',
      e37b == [] and out37b.strip() == u'a := 1; b := 2; c := 3;',
      repr(out37b))

# 27.38 операторы в теле IF ВНУТРИ ветви CASE: 'каждый оператор на
# своей строке' работает и внутри вложенных блоков (не только у прямого
# оператора ветви)
IFIN_CASE = (u"CASE x OF\n"
             u"    1:\n"
             u"        IF x > 0 THEN\n"
             u"            a := 1; b := 2; c := 3;\n"
             u"        END_IF\n"
             u"END_CASE\n")
s38 = stfmt.STSettings()
s38.keep_breaks = False
s38.single_stmt_on_label_line = False
out38, e38 = stfmt.format_text(IFIN_CASE, settings=s38)
check('27.38 semicolons break inside IF body of a CASE branch',
      e38 == []
      and u'            a := 1;' in out38.split('\n')
      and u'            b := 2;' in out38.split('\n')
      and u'            c := 3;' in out38.split('\n')
      and u'a := 1; b := 2;' not in out38, repr(out38))
# прямой одиночный оператор ветви всё так же приклеивается к метке
# (single_stmt_on_label_line)
LBL1 = (u"CASE x OF\n"
        u"    1:\n"
        u"        y := 1;\n"
        u"END_CASE\n")
s38b = stfmt.STSettings()
s38b.keep_breaks = False
s38b.single_stmt_on_label_line = True
out38b, e38b = stfmt.format_text(LBL1, settings=s38b)
check('27.38 direct single stmt still joined to label',
      e38b == [] and u'    1: y := 1;' in out38b, repr(out38b))

# 27.39 break_at_stmt_boundary: длинную строку разбивать в первую
# очередь на ГРАНИЦЕ операторов: завершённый оператор уносит на свою
# строку, следующий начинает с ОБЫЧНОГО отступа (без доп. уровня);
# без флага — перенос посередине (старое поведение). stmts_one_per_line
# выключен, чтобы операторы вообще лежали в одной строке.
BSB = u"a := 1; b := x1 + x2 + x3 + x4 + x5 + x6 + x7 + x8;\n"
s39a = stfmt.STSettings()
s39a.keep_breaks = False
s39a.max_line_length = 40
s39a.stmts_one_per_line = False
s39a.break_at_stmt_boundary = True
out39a, e39a = stfmt.format_text(BSB, settings=s39a)
check('27.39 on: completed statement moves to its own line, next at '
      'base indent',
      e39a == []
      and out39a.split('\n')[0].strip() == u'a := 1;'
      and out39a.split('\n')[1].startswith(u'b := '),
      repr(out39a))
s39b = stfmt.STSettings()
s39b.keep_breaks = False
s39b.max_line_length = 40
s39b.stmts_one_per_line = False
s39b.break_at_stmt_boundary = False
out39b, e39b = stfmt.format_text(BSB, settings=s39b)
check('27.39 off: mid-statement wrap (both stmts on first line)',
      e39b == []
      and u'a := 1;' in out39b.split('\n')[0]
      and u'b :=' in out39b.split('\n')[0],
      repr(out39b))

# 27.40 align_assignments: ':' внутри строкового литерала не обрывает
# серию присваиваний
ALN_STR = (u"action_state := 0;\n"
           u"test_state := 1;\n"
           u"string_error := concat('ошибка: код', x);\n")
s40 = stfmt.STSettings()
s40.keep_breaks = False
s40.align_assignments = True
out40, e40 = stfmt.format_text(ALN_STR, settings=s40)
ln40 = out40.split('\n')
pos = [l.find(u':=') for l in ln40]
check('27.40 colon in string literal does not break the alignment run',
      e40 == [] and pos[0] == pos[1] == pos[2], repr(out40))

# 27.41 blank_around_case_labels + ELSE: пустая после тела ELSE тоже
AROUND_ELSE = (u"CASE x OF\n"
               u"    1:\n"
               u"        y := 1;\n"
               u"    ELSE\n"
               u"        y := 2;\n"
               u"END_CASE\n")
o_ae = fmt_set('blank_around_case_labels', True, AROUND_ELSE)
lae = o_ae.split('\n')
iae = [i for i, l in enumerate(lae) if l.strip() == u'END_CASE'][0]
check('27.41 blank after ELSE body (before END_CASE)',
      lae[iae - 1] == u'' and lae[iae - 2].strip() == u'y := 2;',
      repr(o_ae))

# 27.43 blank_around_case_labels: пустая ПЕРЕД ELSE ветви CASE
# (ELSE — тоже граница ветви; раньше пустая ставилась только перед
# метками с ':', и последняя ветвь прилипала к ELSE)
BR_ELSE = (u"CASE x OF\n"
           u"    1:\n"
           u"        y := 1;\n"
           u"        z := 2;\n"
           u"    ELSE\n"
           u"        y := 2;\n"
           u"END_CASE\n")
o_be = fmt_set('blank_around_case_labels', True, BR_ELSE)
lbe = o_be.split('\n')
ibe = [i for i, l in enumerate(lbe) if l.strip() == u'ELSE'][0]
check('27.43 blank before ELSE of CASE',
      ibe > 0 and lbe[ibe - 1] == u'' and lbe[ibe - 2].strip() == u'z := 2;',
      repr(o_be))
o_be_off = fmt_set('blank_around_case_labels', False, BR_ELSE)
lbe_off = o_be_off.split('\n')
ibe_off = [i for i, l in enumerate(lbe_off) if l.strip() == u'ELSE'][0]
check('27.43 off: no blank before ELSE of CASE',
      ibe_off > 0 and lbe_off[ibe_off - 1].strip() == u'z := 2;',
      repr(o_be_off))

# 27.44 ELSE ветви IF внутри CASE: пустой перед ним быть не должно
# (ELSE принадлежит IF, а не CASE)
BR_IF_ELSE = (u"CASE x OF\n"
              u"    1:\n"
              u"        IF y THEN\n"
              u"            z := 1;\n"
              u"        ELSE\n"
              u"            z := 2;\n"
              u"        END_IF\n"
              u"END_CASE\n")
o_bie = fmt_set('blank_around_case_labels', True, BR_IF_ELSE)
l_bie = o_bie.split('\n')
i_bie = [i for i, l in enumerate(l_bie) if l.strip() == u'ELSE'][0]
check('27.44 no blank before ELSE of IF inside CASE',
      i_bie > 0 and l_bie[i_bie - 1].strip() == u'z := 1;',
      repr(o_bie))

# 27.42 stmts_one_per_line=OFF: авторские переносы ПОСЛЕ ';' сохраняются —
# операторы, которые автор развёл по строкам, не склеиваются в одну
# (склейка была ошибкой v1.16.0: при сброшенном чекбоксе все операторы
# укладывались в одну строку до max_line_length)
SOP_OFF_SRC = (u"IF b THEN\n"
               u"    a := 0;  t := 1;\n"
               u"    s := -1;\n"
               u"    e := concat('Код ошибки:', x);\n"
               u"    y := 2;\n"
               u"ELSE\n"
               u"    p := 1; \n"
               u"END_IF")
s42 = stfmt.STSettings()
s42.keep_breaks = False
s42.stmts_one_per_line = False
out42, e42 = stfmt.format_text(SOP_OFF_SRC, settings=s42)
l42 = out42.split('\n')
_exp42 = [u'IF b THEN',
          u'    a := 0; t := 1;',
          u'    s := -1;',
          u"    e := concat('Код ошибки:', x);",
          u'    y := 2;',
          u'ELSE',
          u'    p := 1;',
          u'END_IF']
check('27.42 off: author breaks after ; are kept',
      e42 == [] and l42 == _exp42,
      repr(out42))
out42b, _ = stfmt.format_text(out42, settings=s42)
check('27.42 idempotent', out42b == out42, repr(out42b))

# 29) v1.20.2: расширения CODESYS — EXTENDS с точкой, FUNCTION INTERNAL
#     (без типа), массив указателей, := THIS, __TRY/__CATCH/__FINALLY/__ENDTRY
print()
print('29) v1.20.2: EXTENDS A.B, FUNCTION INTERNAL, ARRAY OF POINTER,')
print('    := THIS, __TRY/__CATCH/__FINALLY/__ENDTRY')

src29 = (u'FUNCTION_BLOCK FB_A extends CBM.Etrig\n'
         u'VAR x : INT; END_VAR\n'
         u'x := 1;\n'
         u'END_FUNCTION_BLOCK\n')
out29, e29 = stfmt.format_text(src29)[:2]
check('29.1 extends dotted: no errors', e29 == [], e29)
check('29.1 extends dotted: upper', u'EXTENDS CBM.Etrig' in out29,
      repr(out29))
out29b, _ = stfmt.format_text(out29)[:2]
check('29.1 idempotent', out29b == out29, repr(out29b))

src29 = (u'FUNCTION INTERNAL LogError\n'
         u'VAR_INPUT str : LoggerString; END_VAR\n'
         u'str := str;\n'
         u'END_FUNCTION\n')
out29, e29 = stfmt.format_text(src29)[:2]
check('29.2 FUNCTION INTERNAL: no errors', e29 == [], e29)
out29b, _ = stfmt.format_text(out29)[:2]
check('29.2 idempotent', out29b == out29, repr(out29b))

src29 = (u'PROGRAM MainTask\n'
         u'VAR reqs : ARRAY [0..2] OF POINTER TO MyMod.Client := [ADR(a), ADR(b)];\n'
         u'END_VAR\n'
         u'END_PROGRAM\n')
out29, e29 = stfmt.format_text(src29)[:2]
check('29.3 ARRAY OF POINTER: no errors', e29 == [], e29)
out29b, _ = stfmt.format_text(out29)[:2]
check('29.3 idempotent', out29b == out29, repr(out29b))

src29 = (u'METHOD m : BOOL\n'
         u'VAR p : POINTER TO FB_A := THIS; END_VAR\n'
         u'p^.x := TRUE;\n'
         u'END_METHOD\n')
out29, e29 = stfmt.format_text(src29)[:2]
check('29.4 := THIS: no errors', e29 == [], e29)
out29b, _ = stfmt.format_text(out29)[:2]
check('29.4 idempotent', out29b == out29, repr(out29b))

src29 = (u'FUNCTION Tester : UDINT\n'
         u'VAR exc : __SYSTEM.ExceptionCode; END_VAR\n'
         u'__try\n'
         u'Tester := 1;\n'
         u'__catch(exc)\n'
         u'exc := exc;\n'
         u'__finally\n'
         u'exc := exc;\n'
         u'__endtry\n'
         u'END_FUNCTION\n')
out29, e29 = stfmt.format_text(src29)[:2]
check('29.5 __TRY: no errors', e29 == [], e29)
l29 = out29.split(u'\n')
i_try = [i for i, ln in enumerate(l29) if u'__TRY' in ln][0]
check('29.5 keywords upper',
      u'__CATCH(exc)' in out29 and u'__FINALLY' in out29
      and u'__ENDTRY' in out29, repr(out29))
check('29.5 __CATCH(exc) one line',
      any(ln.strip() == u'__CATCH(exc)' for ln in l29), repr(l29))
check('29.5 body deeper than __TRY',
      l29[i_try + 1].index(u'Tester') > l29[i_try].index(u'__TRY'),
      repr(l29[i_try:i_try + 2]))
check('29.5 __ENDTRY at __TRY level',
      l29[-2].strip() == u'__ENDTRY'
      and l29[-2].index(u'__ENDTRY') == l29[i_try].index(u'__TRY'),
      repr(l29[-2:]))
out29b, _ = stfmt.format_text(out29)[:2]
check('29.5 idempotent', out29b == out29, repr(out29b))

# 30) v1.20.3 (P27/L5): TASK как обычное слово
src30 = (u'PROGRAM Main\n'
         u'VAR\n'
         u'\ttask : INT;\n'
         u'\tmyTask : BOOL;\n'
         u'END_VAR\n'
         u'task := task + 1;\n'
         u'myTask := task > 0;\n'
         u'Task(1, 2);\n'
         u'fb.Task(3);\n'
         u'END_PROGRAM\n')
out30, e30 = stfmt.format_text(src30)[:2]
check('30.1 task as name: no errors', e30 == [], e30)
import re as _re30
check('30.1 keywords upper does not touch names',
      _re30.search(u'task\\s+: INT', out30) is not None
      and u'Task(1, 2)' in out30 and u'fb.Task(3)' in out30,
      repr(out30))
out30b, _ = stfmt.format_text(out30)[:2]
check('30.1 idempotent', out30b == out30, repr(out30b))

# 30.2 v1.20.4: запятые внутри структурных элементов массива — не перенос
src30 = (u'PROGRAM Main\n'
         u'VAR\n'
         u'\taParams : ARRAY[1..7] OF COM.PARAMETER := [\n'
         u'\t\t(udiParameterId := COM.CAA_Parameter_Constants.udiPort,\n'
         u'\t\tudiValue := 4),\n'
         u'\t\t(udiParameterId := COM.CAA_Parameter_Constants.udiBaudrate,\n'
         u'\t\tudiValue := 115200),\n'
         u'\t];\n'
         u'END_VAR\n'
         u'END_PROGRAM\n')
out30, e30 = stfmt.format_text(src30)[:2]
check('30.2 struct elements stay on one line: no errors', e30 == [], e30)
l30 = out30.split(u'\n')
check('30.2 element on one line',
      any(u'(udiParameterId := COM.CAA_Parameter_Constants.udiPort, '
          u'udiValue := 4)' in ln for ln in l30), repr(l30))
out30b, _ = stfmt.format_text(out30)[:2]
check('30.2 idempotent', out30b == out30, repr(out30b))

print()
if failures:
    print('FAILED: %d -> %s' % (len(failures), failures))
    sys.exit(1)
print('ALL TESTS PASSED')
