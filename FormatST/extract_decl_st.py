# -*- coding: utf-8 -*-
"""Генератор корпуса деклараций из QC-выгрузок (PLCopen XML).

В qc_st_corpus.txt только тела (body): в QC-XML декларации хранятся не
текстом ST, а моделью <interface> (PLCopen). Здесь модель переводится
обратно в ST (VAR / VAR_INPUT / ... / END_VAR) и пишется в
qc_decl_corpus.txt секциями как в основном корпусе.
"""
import glob
import os
import sys
import xml.etree.ElementTree as ET

# Путь к папке QC-выгрузок (xml/*.xml) и файл вывода — через параметры:
#   python extract_decl_st.py <XMLDIR> [OUT]
# по умолчанию — ../example_xml (корпус лежит рядом с репозиторием).
_HERE = os.path.dirname(os.path.abspath(__file__))
XMLDIR = sys.argv[1] if len(sys.argv) > 1 else os.path.normpath(
    os.path.join(_HERE, '..', 'example_xml', 'qc', 'xml'))
OUT = sys.argv[2] if len(sys.argv) > 2 else os.path.normpath(
    os.path.join(_HERE, '..', 'example_xml', 'qc_decl_corpus.txt'))

SIMPLE = {'bool', 'byte', 'word', 'dword', 'dint', 'udint', 'sint', 'usint',
          'int', 'uint', 'real', 'lreal', 'time', 'date', 'time_of_day',
          'date_and_time', 'lword', 'lint', 'ulint', 'byte'}

SECTIONS = {
    'inputVars': u'VAR_INPUT',
    'outputVars': u'VAR_OUTPUT',
    'inOutVars': u'VAR_IN_OUT',
    'tempVars': u'VAR_TEMP',
    'externalVars': u'VAR_EXTERNAL',
    'globalVars': u'VAR_GLOBAL',
    'persistentVars': u'VAR PERSISTENT',
}


def localname(el):
    return el.tag.split('}')[-1].lower()


def type_st(tel):
    """ST-текст типа из элемента <type> (PLCopen). None — не знаем."""
    ch = None
    for c in tel:
        ch = c
        break
    if ch is None:
        return None
    n = localname(ch)
    if n in SIMPLE:
        return n.upper()
    if n == 'string':
        ln = ch.get('length')
        return u'STRING(%s)' % ln if ln else u'STRING'
    if n == 'wstring':
        ln = ch.get('length')
        return u'WSTRING(%s)' % ln if ln else u'WSTRING'
    if n == 'derived':
        return ch.get('name')
    if n == 'pointer':
        base = None
        for c in ch:
            if localname(c) == 'basetype':
                base = type_st(c)
        if base:
            return u'POINTER TO ' + base
        return None
    if n == 'array':
        dims = []
        base = None
        for c in ch:
            ln = localname(c)
            if ln == 'dimension':
                dims.append(u'%s..%s' % (c.get('lower', u'0'),
                                         c.get('upper', u'0')))
            elif ln == 'basetype':
                base = type_st(c)
        if base and dims:
            return u'ARRAY[%s] OF %s' % (u', '.join(dims), base)
        return None
    return None


def init_st(varel):
    for c in varel:
        if localname(c) != 'initialvalue':
            continue
        v = None
        for x in c:
            v = x
            break
        if v is None:
            return None
        n = localname(v)
        if n == 'simplevalue':
            return v.get('value')
        return None  # arrayValue/structValue пока не восстанавливаем
    return None


out = []
total_vars = 0
total_secs = 0
skipped = 0
files = sorted(glob.glob(os.path.join(XMLDIR, '*.xml')))
for fp in files:
    proj = os.path.splitext(os.path.basename(fp))[0]
    try:
        root = ET.parse(fp).getroot()
    except Exception:
        continue
    for pou in root.iter():
        if pou.tag.split('}')[-1] != 'pou':
            continue
        name = pou.get('name', '?')
        ptype = pou.get('pouType', '?')
        for el in pou:
            if el.tag.split('}')[-1] != 'interface':
                continue
            for sec in el:
                sn = sec.tag.split('}')[-1]
                if sn == 'documentation' or sn == 'addData':
                    continue
                if sn == 'returnType':
                    continue  # RETURN-тип — не блок объявлений
                if sn == 'localVars':
                    kw = u'VAR'
                    if sec.get('constant', u'').lower() == u'true':
                        kw = u'VAR CONSTANT'
                    elif sec.get('retain', u'').lower() == u'true':
                        kw = u'VAR RETAIN'
                elif sn in SECTIONS:
                    kw = SECTIONS[sn]
                else:
                    continue
                lines = [kw]
                n_in_sec = 0
                for var in sec:
                    if localname(var) != 'variable':
                        continue
                    vname = var.get('name', u'?')
                    t = None
                    for c in var:
                        if localname(c) == 'type':
                            t = c
                    tst = type_st(t) if t is not None else None
                    if not tst:
                        skipped += 1
                        continue
                    init = init_st(var)
                    line = u'    %s : %s' % (vname, tst)
                    if init is not None:
                        line += u' := ' + init
                    line += u';'
                    lines.append(line)
                    n_in_sec += 1
                    total_vars += 1
                lines.append(u'END_VAR')
                if n_in_sec:
                    out.append(u'===== %s || %s (%s) (decl) ====='
                               % (proj, name, ptype))
                    out.extend(lines)
                    out.append(u'')
                    total_secs += 1
with open(OUT, 'w', encoding='utf-8') as f:
    f.write(u'\n'.join(out))
print('files=%d decl_blocks=%d vars=%d skipped_types=%d size=%d'
      % (len(files), total_secs, total_vars, skipped, os.path.getsize(OUT)))

