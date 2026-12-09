import io
import re
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stfmt

CORPUS = os.path.normpath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), '..', 'example_xml',
    'qc_decl_corpus.txt'))
if not os.path.exists(CORPUS):
    print('Корпус %s не найден — тест пропускается '
          '(корпус не входит в репозиторий).' % CORPUS)
    raise SystemExit(0)
text = io.open(CORPUS, encoding='utf-8').read()
SEP = re.compile(r'^===== (.+?) =====\s*$', re.M)
matches = list(SEP.finditer(text))
bad = 0
for k, m in enumerate(matches):
    end = matches[k + 1].start() if k + 1 < len(matches) else len(text)
    chunk = text[m.end():end]
    out, errs = stfmt.format_text(chunk)
    if errs:
        ln = int(re.search(u'строка (\\d+)', errs[0]).group(1))
        lines = chunk.splitlines()
        print('=====', m.group(1), errs[0][:80])
        for j in range(max(0, ln - 3), min(len(lines), ln + 1)):
            print('   %s' % lines[j])
        bad += 1
print('FAILED: %d' % bad)




