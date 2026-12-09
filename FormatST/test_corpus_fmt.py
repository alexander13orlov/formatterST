# -*- coding: utf-8 -*-
"""Регресс: форматирование всего корпуса qc_st_corpus.txt.
Критерии: (а) каждый POU форматируется без ошибок парсинга,
(б) результат снова парсится чисто (round-trip)."""
import io
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stfmt  # noqa: E402

CORPUS = os.path.normpath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), '..', 'example_xml',
    'qc_st_corpus.txt'))
if not os.path.exists(CORPUS):
    print(u'Корпус %s не найден — тест пропускается '
          u'(корпус не входит в репозиторий).' % CORPUS)
    raise SystemExit(0)
SEP = re.compile(r'^===== (.+?) =====\s*$', re.M)

text = io.open(CORPUS, encoding='utf-8', errors='replace').read()
matches = list(SEP.finditer(text))
pous = []
for k, m in enumerate(matches):
    start = m.end()
    end = matches[k + 1].start() if k + 1 < len(matches) else len(text)
    pous.append((m.group(1), text[start:end]))

_ST_KEYWORDS = {'IF', 'ELSIF', 'ELSEIF', 'ELSE', 'END_IF', 'FOR', 'END_FOR',
                'DO', 'WHILE', 'END_WHILE', 'REPEAT', 'UNTIL', 'END_REPEAT',
                'CASE', 'END_CASE', 'OF', 'VAR', 'END_VAR', 'VAR_INPUT',
                'VAR_OUTPUT', 'VAR_IN_OUT', 'VAR_GLOBAL', 'STRUCT',
                'END_STRUCT', 'TYPE', 'END_TYPE', 'FUNCTION',
                'END_FUNCTION', 'FUNCTION_BLOCK', 'END_FUNCTION_BLOCK',
                'PROGRAM', 'END_PROGRAM', 'METHOD', 'END_METHOD', 'AND',
                'OR', 'XOR', 'NOT', 'MOD', 'RETAIN', 'CONSTANT', 'TRUE',
                'FALSE', 'THEN', 'TO', 'BY', 'EXIT', 'RETURN', 'AT'}


def _token_names(s):
    """Множество символьных имён токенов строки (без пробельных);
    токен, имя которого не расшифровано, считается IDENT."""
    names = set()
    for (ttype, ttext, tline, tcol, tchannel) in \
            stfmt._tokens_with_hidden(s.rstrip(u'.')):
        if ttext.strip() == u'':
            continue
        name = stfmt._NAME_TO_TYPE.get(ttype)
        names.add('IDENT' if name is None else name)
    return names


def repair_bare_comments(chunk):
    """Артefакт выгрузки QC: маркеры комментариев потеряны. Строка —
    «проза» (оборачиваем в (* *)) только если в ней нет кодовых токенов:
    ни ключевых слов, ни операторов, ни ';' (для строк с кириллицей
    дополнительно допускаются строковые литералы — в прозе слова берут в
    кавычки). ВАЖНО: строка с кириллицей может быть кодом — литерал
    "ТРМ13"; её от сокрытия спасают ':'/':='/ключевые слова в токенах.
    Строки внутри незакрытого блочного комментария не трогаем."""
    out = []
    in_comment = False
    for ln in chunk.split('\n'):
        s = ln.strip()
        if in_comment:
            if '*)' in s:
                in_comment = False
            out.append(ln)
            continue
        if not s or s.startswith('(*') or s.startswith('//') or '/*' in s:
            if s.startswith('(*') and '*)' not in s:
                in_comment = True
            out.append(ln)
            continue
        has_cyr = any(u'\u0400' <= ch <= u'\u04FF' for ch in s)
        if has_cyr and ('(*' in s or '*)' in s or '//' in s):
            out.append(ln)  # маркеры уже есть — не трогаем
            if '(*' in s and '*)' not in s:
                in_comment = True
            continue
        try:
            names = _token_names(s)
        except Exception:  # noqa: BLE001
            out.append(ln)
            continue
        # Некириллическая ветка — как было: оборачиваем, только если
        # имена всех токенов не расшифровываются (IDENT) — проза.
        # Кириллическая: допускаем ещё и IDENTIFIER/литералы — кириллические
        # слова лексуются в IDENTIFIER, и код с литералом «ТРМ13» спасают
        # кодовые токены ':=' / ':' / ключевые слова.
        if has_cyr:
            wrappable = {'IDENT', 'IDENTIFIER',
                         'STRING_LITERAL', 'WSTRING_LITERAL'}
        else:
            wrappable = {'IDENT'}
        if names and names <= wrappable:
            out.append('(* ' + s + ' *)')
        else:
            if '(*' in s and '*)' not in s:
                in_comment = True
            out.append(ln)
    return '\n'.join(out), out != chunk.split('\n')


def main():
    dump_path = None
    if len(sys.argv) > 1:
        dump_path = sys.argv[1]

    print('POU in corpus: %d' % len(pous))

    n_ok = n_changed = n_unchanged = n_fail = n_repaired = 0
    fails = []
    for name, body in pous:
        fixed, repaired = repair_bare_comments(body)
        if repaired:
            n_repaired += 1
        out, errs = stfmt.format_text(fixed)
        if errs:
            n_fail += 1
            fails.append((name, errs, fixed))
            continue
        n_ok += 1
        if out == fixed.rstrip('\n'):
            n_unchanged += 1
        else:
            n_changed += 1
        # round-trip
        out2, errs2 = stfmt.format_text(out)
        if errs2 or out2 != out:
            n_fail += 1
            fails.append((name + ' [round-trip]',
                          errs2 or ['not idempotent'], out))

    print('repaired (bare comments): %d' % n_repaired)
    print('formatted OK      : %d' % n_ok)
    print('  changed         : %d' % n_changed)
    print('  already clean   : %d' % n_unchanged)
    print('failed            : %d' % n_fail)
    if fails:
        print('\n--- first 15 failures ---')
        for name, errs, _body in fails[:15]:
            print(' *', name)
            for e in errs[:2]:
                print('    ', e)
    if dump_path:
        with io.open(dump_path, 'w', encoding='utf-8') as f:
            f.write(u'Failed POU: %d of %d\n\n'
                    % (n_fail, len(pous)))
            for name, errs, body in fails:
                f.write(u'==== %s ====\n' % name)
                f.write(u'Ошибки:\n')
                for e in errs:
                    f.write(u'  %s\n' % (e,))
                f.write(u'---\n')
                f.write(body.rstrip('\n'))
                f.write(u'\n\n')
        print('dump ->', dump_path)


if __name__ == '__main__':
    main()
