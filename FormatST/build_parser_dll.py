# -*- coding: utf-8 -*-
"""Сборка STParserNet.dll из gen_cs:
1) каждый сгенерированный .cs оборачивается в namespace STParserNet;
2) компиляция Roslyn csc (dotnet SDK) /nostdlib против
   mscorlib/System/System.Core из Framework64 v4.0.30319 +
   Antlr4.Runtime.Standard.dll.
Результат: <FormatST>/STParserNet.dll (старая копия в _backup_grammar_20261208).
"""
import glob
import os
import shutil
import subprocess
import sys

# Формат собирается из папки, где лежит сам скрипт (FormatST)
FMT = os.path.dirname(os.path.abspath(__file__))
GEN_CS = os.path.join(FMT, 'gen_cs')
BUILD = os.path.join(os.environ['TEMP'], 'stfmt_dllbuild')
OUT = os.path.join(FMT, 'STParserNet.dll')
FW = r'C:\Windows\Microsoft.NET\Framework64\v4.0.30319'


def _find_csc():
    """Roslyn csc: переменной CSC_EXE или из установленного dotnet SDK
    (берётся самый новый)."""
    env = os.environ.get('CSC_EXE')
    if env and os.path.exists(env):
        return env
    pat = os.path.join(
        os.environ.get('PROGRAMFILES', r'C:\Program Files'),
        'dotnet', 'sdk', '*', 'Roslyn', 'bincore', 'csc.dll')
    found = sorted(glob.glob(pat), reverse=True)
    if found:
        return found[0]
    raise SystemExit('Roslyn csc.dll не найден: установите dotnet SDK '
                     'или задайте CSC_EXE')


CSC = _find_csc()

CS_FILES = [
    'IEC61131Lexer.cs',
    'IEC61131Parser.cs',
    'IEC61131ParserBaseListener.cs',
    'IEC61131ParserBaseVisitor.cs',
    'IEC61131ParserListener.cs',
    'IEC61131ParserVisitor.cs',
]


def wrap(src, dst):
    with open(src, 'r', encoding='utf-8-sig') as f:
        body = f.read()
    with open(dst, 'w', encoding='utf-8-sig', newline='\r\n') as f:
        f.write('namespace STParserNet\r\n{\r\n')
        f.write(body.replace('\r\n', '\n').replace('\n', '\r\n'))
        if not body.endswith('\r\n'):
            f.write('\r\n')
        f.write('}\r\n')


def main():
    #Наша правка (v1.20.2): shutil вместо 'rmdir' (встроенная команда cmd,
    #  без shell она не находится — FileNotFoundError)
    if os.path.exists(BUILD):
        shutil.rmtree(BUILD)
    os.makedirs(BUILD)
    for name in CS_FILES:
        wrap(os.path.join(GEN_CS, name), os.path.join(BUILD, name))

    refs = [
        r'/reference:' + os.path.join(FW, 'mscorlib.dll'),
        r'/reference:' + os.path.join(FW, 'System.dll'),
        r'/reference:' + os.path.join(FW, 'System.Core.dll'),
        r'/reference:' + os.path.join(FMT, 'Antlr4.Runtime.Standard.dll'),
    ]
    cmd = [
        'dotnet', 'exec', CSC,
        '/nologo', '/target:library', '/out:' + OUT,
        '/nostdlib', '/nowarn:1591,0618',
    ] + refs + [os.path.join(BUILD, n) for n in CS_FILES]
    print(' '.join(cmd))
    r = subprocess.call(cmd)
    if r != 0:
        print('CSC FAILED', r)
        sys.exit(r)
    print('OK ->', OUT, os.path.getsize(OUT), 'bytes')


if __name__ == '__main__':
    main()
