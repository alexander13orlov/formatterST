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
out, errs = stfmt.format_text(with_pragma)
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

print('13) Настройки по умолчанию — как в STweep')
st = stfmt.STSettings()
check('indent 4', st.indent_spaces == 4)
check('tabs off', st.indent_use_tabs is False)
check('wrap 150', st.max_line_length == 150)
check('keep_breaks on', st.keep_breaks is True)
check('max blank 1', st.max_blank_lines == 1)
check('blank after body 1', st.blank_after_body == 1)
check('blank after multiline 1', st.blank_after_multiline == 1)
check('keywords upper', st.keywords_upper is True)
check('space after comma', st.space_after_comma is True)
check('no space before comma', st.space_before_comma is False)
check('stack_args_min 200', st.stack_args_min == 200)
check('align off by default', st.align_assignments is False
      and st.align_eol_comments is False
      and st.align_var_declarations is True
      and st.align_invocation_params is False)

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
# дефолт 200: ничего не перекладывает
out2, _ = stfmt.format_text(src)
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
check('log shows what->what', u'Àáâãäå' in logtxt
      and u'Абвгде' in logtxt, logtxt)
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
       u'iCount := 1;\n')
out, errs = stfmt.format_text(src)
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
out, errs = stfmt.format_text(BLANK_SRC)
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
s.blank_before_body = 0
out, errs = stfmt.format_text(BLANK_SRC, settings=s)
lines = out.split('\n')
i_if = [i for i, l in enumerate(lines) if l.strip() == u'IF b > 0 THEN'][0]
check('bl: blank_before_body=0',
      lines[i_if - 1] == u'    y := 2;', repr(lines[i_if - 2:i_if + 1]))

# blank_after_var=0
s = stfmt.STSettings()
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
out, errs = stfmt.format_text(ML_SRC)
check('bl: ml no errors', errs == [], errs)
lines = out.split('\n')
i_end = [i for i, l in enumerate(lines) if l.strip() == u'b := 2);'][0]
check('bl: blank_after_multiline default 1',
      lines[i_end + 1] == u'' and lines[i_end + 2].strip() == u'w := 4;',
      repr(lines[i_end:i_end + 3]))
s = stfmt.STSettings()
s.blank_after_multiline = 0
out, errs = stfmt.format_text(ML_SRC, settings=s)
lines = out.split('\n')
i_end = [i for i, l in enumerate(lines) if l.strip() == u'b := 2);'][0]
check('bl: blank_after_multiline=0',
      lines[i_end + 1].strip() == u'w := 4;', repr(lines[i_end:i_end + 2]))

# идемпотентность с нестандартными настройками
s = stfmt.STSettings()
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
out, errs = stfmt.format_text(NEST_SRC)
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
o3, _ = stfmt.format_text(out)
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
out, errs = stfmt.format_text(NEST2_SRC)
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
out, errs = stfmt.format_text(NEST3_SRC)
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
out, errs = stfmt.format_text(REP_SRC)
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
o4, _ = stfmt.format_text(out)
check('bl: repeat idempotent', o4 == out, repr(o4))

# 26.2 keep_breaks: авторские переносы сохраняются и внутри ветвей
# CASE (раньше оператор ветви принудительно разбивался на ';' —
# «сохранять авторские переносы» внутри CASE не работал)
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
# уровень вверх)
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
out3, errs = stfmt.format_text(NC_SRC)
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
o6, _ = stfmt.format_text(out3)
check('nc: idempotent', o6 == out3, repr(o6))

# 27. Работоспособность ВСЕХ настроек окна: каждая включается/выключается
# (или принимает два значения) и обязан менять результат — в ожидаемую
# сторону. Находятся именно те настройки, которые «ничего не делают».
def fmt_set(field, value, src):
    s = stfmt.STSettings()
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

# 27.21 stmt_newline_after_label
SRC = u"CASE a OF\n    1: b := 3;\nEND_CASE\n"
o_lab = fmt_set('stmt_newline_after_label', True, SRC)
o_join = fmt_set('stmt_newline_after_label', False, SRC)
check('st: stmt_newline_after_label True',
      u'1:' in [l.strip() for l in o_lab.split('\n')], repr(o_lab))
check('st: stmt_newline_after_label False (в строку)',
      u'1: b := 3;' in o_join, repr(o_join))

# 27.21b single_stmt_on_label_line
SRC = (u"CASE a OF\n"
       u"    1:\n        b := 3;\n"
       u"    2:\n        b := 1;\n        b := 2;\n"
       u"END_CASE\n")
o_s1 = fmt_set('single_stmt_on_label_line', True, SRC)
o_s0 = fmt_set('single_stmt_on_label_line', False, SRC)
check('st: single_stmt_on_label_line True (одиночный — в строку с меткой)',
      u'1: b := 3;' in o_s1
      and u'2:' in [l.strip() for l in o_s1.split('\n')],
      repr(o_s1))
check('st: single_stmt_on_label_line False (операторы — с новой строки)',
      u'1:' in [l.strip() for l in o_s0.split('\n')], repr(o_s0))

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

# 27.29 single_line_if
SRC = u"IF a > 0 THEN\n    b := 1;\nELSE\n    b := 2;\nEND_IF\n"
o_one = fmt_set('single_line_if', True, SRC)
o_mlt = fmt_set('single_line_if', False, SRC)
check('st: single_line_if',
      u'IF a > 0 THEN b := 1; ELSE b := 2; END_IF' in o_one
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

print()
if failures:
    print('FAILED: %d -> %s' % (len(failures), failures))
    sys.exit(1)
print('ALL TESTS PASSED')
