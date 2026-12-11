# -*- coding: utf-8 -*-
# =============================================================================
# settings_dialog.py — окно настроек форматтера FormatST v1.14 (CODESYS).
#
# ЧТО ДЕЛАЕТ
#   Диалог по образцу окна опций STweep: настройки сгруппированы, справа —
#   живой предпросмотр (исходный ST-код и результат форматирования).
#   Любое изменение контрола сразу переформатирует образец.
#
#   Пресеты (группа «Преднастройки»):
#     «По умолчанию» — настройки, с которыми открыто окно (из
#       format_st.cfg; при --defaults — заводские);
#     пользовательские — хранятся в format_st.cfg секциями [preset:Имя],
#     создаются («Сохранить пресет»), применяются, перезаписываются и
#     удаляются в окне.
#
#   «OK» пишет настройки в format_st.cfg (секция [engine], те же ключи,
#   что читает format_active), «Отмена» — ничего не меняет.
#
# КАК ЗАПУСКАТЬ
#   В CODESYS: Tools -> Scripting -> Script File -> settings_dialog.py
#   Самопроверка без CODESYS:  ipy.exe settings_dialog.py --selftest
#
# ОСОБЕННОСТИ (как в format_active.py v1.2)
#   - диалог живёт в отдельном STA-потоке (CODESYS-скрипты идут в MTA);
#   - тело потока обёрнуто в try/except (необработанное исключение в .NET-
#     потоке убивает CODESYS);
#   - конфиг читается/пишется без сторонних библиотек (IronPython).
# =============================================================================

import io
import os
import re
import sys
import traceback

try:
    unicode  # noqa: F821  IronPython 2.7
except NameError:
    unicode = str  # CPython 3 (самопроверка вне CODESYS)

VERSION = u"?"  # единая версия — из stfmt.VERSION (строка ниже, после импорта)
CONFIG_NAME = u"format_st.cfg"

# каталог этого файла
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import stfmt  # noqa: E402  (движок; DLL рядом со stfmt.py)

# Версия — единая, из пакета stfmt (заголовок окна настроек)
VERSION = getattr(stfmt, u"VERSION", VERSION)

# --- ключи конфигурации: поле STSettings -> ключ [engine] --------------------
SETTING_KEYS = [
    # (поле, ключ cfg, тип, подпись в комментарии cfg)
    (u"indent_spaces",          u"indent_spaces",          int,  u"пробелов на уровень вложенности (1..8)"),
    (u"indent_use_tabs",        u"indent_use_tabs",        bool, u"отступ табуляцией вместо пробелов"),
    (u"max_line_length",        u"max_line_length",        int,  u"резать строки длиннее (символов, 0 = не резать)"),
    (u"keep_breaks",            u"keep_breaks",            bool, u"сохранять авторские переносы строк"),
    (u"max_blank_lines",        u"max_blank_lines",        int,  u"максимум пустых строк подряд"),
    (u"blank_before_body",      u"blank_before_body",      int,  u"пустых строк перед оператором с телом (IF/CASE...)"),
    (u"blank_after_body",       u"blank_after_body",       int,  u"пустых строк после оператора с телом (END_IF...)"),
    (u"blank_after_multiline",  u"blank_after_multiline",  int,  u"пустых строк после многострочного оператора"),
    (u"blank_after_var",        u"blank_after_var",        int,  u"пустых строк после VAR-блока (END_VAR)"),
    (u"blank_before_comment",   u"blank_before_comment",   int,  u"пустых строк перед комментарием (на отдельной строке)"),
    (u"blank_after_comment",    u"blank_after_comment",    int,  u"пустых строк после комментария (на отдельной строке)"),
    (u"remove_blank_in_var",    u"remove_blank_in_var",    bool, u"убирать пустые строки внутри VAR-блоков"),
    (u"blank_around_case_labels", u"blank_around_case_labels", bool, u"пустые строки вокруг меток CASE (перед первой, между, после последней ветви)"),
    (u"stmts_one_per_line",       u"stmts_one_per_line",       bool, u"каждый оператор — на своей строке (при выключенном «сохранять авторские переносы»)"),
    (u"break_at_stmt_boundary",   u"break_at_stmt_boundary",   bool, u"длинную строку разбивать в первую очередь на границе операторов (после ';')"),
    (u"keywords_upper",         u"keywords_upper",         bool, u"ключевые слова ВЕРХНИМ регистром"),
    (u"space_before_comma",     u"space_before_comma",     bool, u"пробел перед запятой"),
    (u"space_after_comma",      u"space_after_comma",      bool, u"пробел после запятой"),
    (u"space_before_semicolon", u"space_before_semicolon", bool, u"пробел перед точкой с запятой"),
    (u"space_around_dot",       u"space_around_dot",       bool, u"пробелы вокруг точки"),
    (u"space_around_comment",   u"space_around_comment",   bool, u"пробел перед // комментарием"),
    (u"space_before_colon",     u"space_before_colon",     bool, u"пробел перед ':' в объявлениях"),
    (u"space_after_colon",      u"space_after_colon",      bool, u"пробел после ':' в объявлениях"),
    (u"stmt_newline_after_label", u"stmt_newline_after_label", bool, u"оператор ветви CASE — с новой строки после метки"),
    (u"single_stmt_on_label_line", u"single_stmt_on_label_line", bool, u"одиночный оператор ветви CASE — на строке с меткой"),
    (u"case_uniform_labels", u"case_uniform_labels", bool, u"если ветвь CASE многострочная — «одиночный оператор на строке с меткой» в этом CASE не применяется"),
    (u"single_line_if",         u"single_line_if",         bool, u"IF с одним оператором в ветви — в одну строку (если влезает)"),
    (u"stack_args_min",         u"stack_args_min",         int,  u"аргументов вызова, начиная с которого их пишут столбиком"),
    (u"align_assignments",      u"align_assignments",      bool, u"выравнивать присваивания по ':='"),
    (u"align_eol_comments",     u"align_eol_comments",     bool, u"выравнивать хвостовые комментарии"),
    (u"align_var_declarations", u"align_var_declarations", bool, u"выравнивать объявления в VAR-блоках по ':'"),
    (u"align_var_assignments",  u"align_var_assignments",  bool, u"выравнивать ':=' в VAR-блоках в столбик"),
    (u"align_invocation_params", u"align_invocation_params", bool, u"параметры многострочного вызова по колонке '('"),
    (u"align_case_assignments", u"align_case_assignments", bool, u"по ':=' в ветвях CASE (подряд идущие присваивания в теле ветви)"),
    (u"align_case_label_stmt",  u"align_case_label_stmt",  bool, u"оператор одиночной ветви CASE — в столбик после самой длинной метки"),
    (u"stack_array_min",        u"stack_array_min",        int,  u"элементов массива, начиная с которых их пишут столбиком"),
    (u"fix_encoding",           u"fix_encoding",           bool, u"исправлять кракозябры в комментариях (cp1251/Latin-1)"),
]

# --- пресеты ------------------------------------------------------------------
# Встроенный пресет один — «По умолчанию»: это настройки, с которыми открыто
# окно (снапшот default_cfg в build() — из format_st.cfg, а при --defaults
# заводские значения движка). Пользовательские пресеты хранятся в
# format_st.cfg секциями [preset:Имя] с теми же ключами, что и [engine];
# их можно создавать, применять, перезаписывать и удалять в окне настроек.

DEFAULT_PRESET = u"По умолчанию"


def preset_old_v13():
    s = stfmt.STSettings()
    s.keep_breaks = False
    s.blank_before_body = 0
    s.blank_after_body = 0
    s.blank_after_multiline = 0
    return s


def preset_v12():
    s = stfmt.STSettings()
    s.keep_breaks = False
    s.blank_before_body = 0
    s.blank_after_body = 0
    s.blank_after_multiline = 0
    s.max_blank_lines = 3
    s.keywords_upper = False
    s.align_var_declarations = True
    return s

# --- конфигурация (формат как в v1.2: INI, UTF-8) ------------------------------

def _config_paths():
    return [
        os.path.join(_HERE, CONFIG_NAME),
        os.path.join(os.environ.get(u"LOCALAPPDATA", u""), u"CODESYS",
                     u"FormatST", CONFIG_NAME),
    ]


def _cfg_dir():
    for p in _config_paths():
        if os.path.isfile(p):
            return os.path.dirname(p)
    for p in _config_paths():
        d = os.path.dirname(p)
        try:
            if d and not os.path.isdir(d):
                os.makedirs(d)
            t = os.path.join(d, u"_writetest.tmp")
            f = io.open(t, u"w")
            f.write(u"x")
            f.close()
            os.remove(t)
            return d
        except Exception:
            continue
    return _HERE


def load_engine_cfg():
    """Читает [engine] из format_st.cfg -> dict ключ -> строка."""
    for path in _config_paths():
        try:
            if not os.path.isfile(path):
                continue
            section = u""
            out = {}
            f = io.open(path, encoding="utf-8")
            try:
                # ВНИМАНИЕ: итерация по строкам IronPython ломает декодер
                # (UnicodeDecodeError), поэтому читаем целиком
                for line in f.read().splitlines():
                    line = line.strip()
                    if not line or line[0] in u"#;":
                        continue
                    if line.startswith(u"[") and line.endswith(u"]"):
                        section = line[1:-1].strip().lower()
                        continue
                    if u"=" not in line:
                        continue
                    k, _, v = line.partition(u"=")
                    v = v.split(u"#", 1)[0].strip()
                    if section == u"engine" and k.strip():
                        out[k.strip().lower()] = v
            finally:
                f.close()
            return out
        except Exception:
            continue
    return {}


def apply_cfg(settings, cfg):
    """Применяет строки cfg к объекту STSettings."""
    # миграция v1.15.0: blank_between_case_labels ->
    # blank_around_case_labels (то же поведение + пустые перед первой
    # меткой и после последней ветви)
    if u"blank_around_case_labels" not in cfg and \
            u"blank_between_case_labels" in cfg:
        cfg = dict(cfg)
        cfg[u"blank_around_case_labels"] = \
            cfg.pop(u"blank_between_case_labels")
    for field, key, conv, _lbl in SETTING_KEYS:
        if key not in cfg:
            continue
        raw = cfg[key].strip().lower()
        try:
            if conv is bool:
                setattr(settings, field,
                        raw in (u"true", u"1", u"yes", u"on", u"да", u"вкл"))
            else:
                setattr(settings, field, int(raw))
        except Exception:
            pass
    return settings


def save_engine_cfg(settings, extra=None):
    """Пишет [engine] с текущими настройками. Сохраняет остальные секции cfg
    (dialog и т.п.) как есть. Возвращает путь файла или None."""
    # читаем старый файл целиком, чтобы не потерять [dialog]
    old_lines = []
    for path in _config_paths():
        if os.path.isfile(path):
            try:
                f = io.open(path, encoding="utf-8")
                old_lines = f.read().splitlines()
                f.close()
            except Exception:
                pass
            break
    # выкидываем старую секцию [engine]
    new_lines = []
    skipping = False
    for ln in old_lines:
        if ln.strip().lower().startswith(u"[engine]"):
            skipping = True
            continue
        if skipping:
            if ln.strip().startswith(u"["):
                skipping = False
            else:
                continue
        new_lines.append(ln)
    # генерируем [engine]
    eng = []
    eng.append(u"[engine]")
    for field, key, conv, lbl in SETTING_KEYS:
        val = getattr(settings, field)
        if conv is bool:
            line = u"%s = %s" % (key, u"true" if val else u"false")
        else:
            line = u"%s = %s" % (key, val)
        if lbl:
            line += u"  # " + lbl
        eng.append(line)
    text = u"\n".join(eng) + u"\n"
    # вставляем [engine] перед первой секцией или в начало
    out = []
    inserted = False
    for ln in new_lines:
        if not inserted and ln.strip().startswith(u"["):
            out.extend(eng)
            out.append(u"")
            inserted = True
        out.append(ln)
    if not inserted:
        out.extend(eng)
    if extra:  # запас для будущих секций
        out.extend(extra)
    body = u"\n".join(out).strip(u"\n") + u"\n"
    for path in _config_paths():
        try:
            d = os.path.dirname(path)
            if d and not os.path.isdir(d):
                os.makedirs(d)
            f = io.open(path, u"w", encoding="utf-8")
            try:
                f.write(body)
            finally:
                f.close()
            return path
        except Exception:
            continue
    return None


def settings_from_cfg():
    return apply_cfg(stfmt.STSettings(), load_engine_cfg())


def mono_font(size):
    """Моноширинный шрифт для полей с кодом: Hack, затем Consolas,
    Courier New; если ни одного в системе нет — стандартная моноширинная
    шрифтовая группа Windows; если System.Drawing недоступен (самопроверка
    CPython) — None (поле останется со стандартным шрифтом)."""
    try:
        import clr
        clr.AddReference(u"System.Drawing")
        from System.Drawing import Font, FontFamily
        from System.Drawing.Text import InstalledFontCollection
    except Exception:
        return None
    try:
        have = set(f.Name for f in InstalledFontCollection().Families)
    except Exception:
        have = set()
    for name in (u"Hack", u"Consolas", u"Courier New"):
        if name in have:
            try:
                return Font(name, size)
            except Exception:
                pass
    try:
        return Font(FontFamily.GenericMonospace, size)
    except Exception:
        try:
            return Font(size)
        except Exception:
            return None


def load_presets():
    """Читает все секции [preset:Имя] из format_st.cfg -> {имя: dict}."""
    for path in _config_paths():
        if not os.path.isfile(path):
            continue
        try:
            f = io.open(path, encoding="utf-8")
            raw = f.read().splitlines()
            f.close()
        except Exception:
            continue
        presets = {}
        section = None
        out = {}
        for line in raw:
            line = line.strip()
            if not line or line[0] in u"#;":
                continue
            if line.startswith(u"[") and line.endswith(u"]"):
                if section is not None:
                    presets[section] = out
                name = line[1:-1].strip()
                if name.lower().startswith(u"preset:"):
                    section = name.split(u":", 1)[1].strip()
                    out = {}
                else:
                    section = None
                continue
            if section is not None and u"=" in line:
                k, _, v = line.partition(u"=")
                out[k.strip().lower()] = v.split(u"#", 1)[0].strip()
        if section is not None:
            presets[section] = out
        if presets:
            return presets
    return {}


def _settings_to_cfg(settings):
    """Настройки -> dict ключ -> 'значение' (как в [engine])."""
    out = {}
    for field, key, conv, _lbl in SETTING_KEYS:
        val = getattr(settings, field)
        out[key] = (u"true" if val else u"false") if conv is bool else unicode(val)
    return out


def save_presets(presets):
    """Записывает все [preset:Имя] в cfg, сохраняя остальные секции."""
    old_lines = []
    for path in _config_paths():
        if os.path.isfile(path):
            try:
                f = io.open(path, encoding="utf-8")
                old_lines = f.read().splitlines()
                f.close()
            except Exception:
                pass
            break
    out = []
    skipping = False
    for ln in old_lines:
        st = ln.strip()
        if st.lower().startswith(u"[preset:"):
            skipping = True
            continue
        if skipping:
            if st.startswith(u"["):
                skipping = False
            else:
                continue
        out.append(ln)
    for name in sorted(presets.keys()):
        out.append(u"")
        out.append(u"[preset:%s]" % name)
        for key in sorted(presets[name].keys()):
            out.append(u"%s = %s" % (key, presets[name][key]))
    body = u"\n".join(out).strip(u"\n") + u"\n"
    for path in _config_paths():
        try:
            d = os.path.dirname(path)
            if d and not os.path.isdir(d):
                os.makedirs(d)
            f = io.open(path, u"w", encoding="utf-8")
            try:
                f.write(body)
            finally:
                f.close()
            return path
        except Exception:
            continue
    return None


# --- образец для предпросмотра -------------------------------------------------

SAMPLE = (
    u"FUNCTION_BLOCK FB_Demo\n"
    u"VAR_INPUT\n"
    u"    iCount : INT := 0;              // счётчик вызовов\n"
    u"    sName : STRING := 'abc';\n"
    u"    rValue : REAL := -1.5;\n"
    u"END_VAR\n"
    u"VAR\n"
    u"    awBuf : ARRAY[1..10] OF INT;\n"
    u"END_VAR\n"
    u"IF bError THEN iCount := 0; ELSE iCount := iCount + 1; END_IF\n"
    u"IF iCount > 0 THEN awBuf[1] := ADR(sName); END_IF\n"
    u"awBuf[iCount].0 := TRUE;\n"
    u"iResult:=iFirstValue+iSecondValue+iThirdValue+iFourthValue+iFifthValue;\n"
    u"FB_Call( iFirstArgument ,iSecondArgument , iThirdArgument, iFourthArgument, iSixthArgument);\n"
    u"\n"
    u"CASE iMode OF\n"
    u"    1: sState := 'стоп';\n"
    u"    2: sState := 'пуск';\n"
    u"ELSE\n"
    u"    sState := '?';\n"
    u"END_CASE\n"
    u"CASE step OF\n"
    u"    0:\n"
    u"        xCmd := 1;\n"
    u"        yCmd := 2;\n"
    u"    5:\n"
    u"        zCmd := 3;\n"
    u"        zCmd := zCmd + 1;\n"
    u"        yCmd := 0;\n"
    u"        timer(IN := TRUE, PT := T#2s);\n"
    u"    42:\n"
    u"        bDone := TRUE;\n"
    u"    ELSE\n"
    u"        xCmd := 0;\n"
    u"        yCmd := 0;\n"
    u"END_CASE\n"
    u"END_FUNCTION_BLOCK\n"
)


def format_sample(text, settings, fix_encoding=True):
    """Форматирует образец; при ошибке парсинга возвращает исходник."""
    out, errs = stfmt.format_text(text, settings=settings,
                                  fix_encoding=fix_encoding)
    return out, errs


# --- ДИАЛОГ ---------------------------------------------------------------------

# --- скриншот окна (для README) ------------------------------------------------

def save_window_screenshot(form, path, title=None):
    """Рендерит окно в PNG (скриншоты для README).

    Окно ненадолго показывается ЗА ЭКРАНом (Left/Top = -20000), чтобы
    все контролы отрисовались по-настоящему, затем DrawToBitmap снимает
    всё окно вместе с рамкой и окно закрывается. title=None — form.Text
    без хвоста «   [движок: ...]» (там локальный путь к движку — в
    публичный скриншот не должен попасть).
    """
    from System.Drawing import Bitmap, Rectangle
    from System.Drawing.Imaging import ImageFormat
    from System.Windows.Forms import FormStartPosition
    if title is None:
        title = form.Text.split(u"   [")[0]
    orig = form.Text
    form.Text = title          # чистый заголовок в скриншоте
    form.TopMost = False       # не дёргать z-order за экраном
    form.StartPosition = FormStartPosition.Manual
    form.Left = -20000
    form.Top = -20000
    form.Show()                # немодально: не блокирует поток
    form.Activate()
    form.Refresh()             # дождаться полной перерисовки
    bmp = Bitmap(form.Width, form.Height)
    form.DrawToBitmap(bmp, Rectangle(0, 0, form.Width, form.Height))
    form.Close()
    form.Text = orig
    bmp.Save(path, ImageFormat.Png)
    bmp.Dispose()


def run_dialog(owner=None):
    """Показывает окно настроек. Возвращает (settings|None, saved_path|None):
    settings=None — отмена; saved_path не None — настройки записаны в cfg."""
    box = []
    err = []
    try:
        import clr
        clr.AddReference(u"System.Windows.Forms")
        clr.AddReference(u"System.Drawing")
        from System.Windows.Forms import (Form, Label, Button, CheckBox,
                                          TextBox, RichTextBox, Panel,
                                          NumericUpDown, GroupBox,
                                          FormBorderStyle, FormStartPosition,
                                          DialogResult, MessageBox,
                                          MessageBoxButtons, MessageBoxIcon,
                                          ScrollBars, RichTextBoxScrollBars,
                                          ToolTip, AnchorStyles)
        from System.Drawing import (Font, FontStyle, Point, Size, Color,
                                    Brushes)
        import System.Threading as thr
        from System import Decimal

        # подсказки для всех настроек (вопрос «что делает чекбокс/поле»)
        HINTS = {
            u"indent_spaces": u"Сколько пробелов приходится на один уровень вложенности (тело IF/FOR/CASE...).",
            u"indent_use_tabs": u"Отступ символами табуляции вместо пробелов.",
            u"max_line_length": u"Строки длиннее этого числа символов переносятся по границам операторов (после ',', '(', перед бинарным оператором). 0 — не переносить.",
            u"keep_breaks": u"Сохранять переносы строк, сделанные автором кода (где автор разбил строку — остаётся разбитым; где НЕ разбил — остаётся слитным). Если выключить — код переупакетуется: каждый оператор на одной строке, насколько влезает (длинные строки всё равно режутся по лимиту). Настройка про переносы, а не про пустые строки: авторские пустые строки обрабатываются настройкой «Пустых строк подряд не более». ПОДАВЛЯЕТ настройки раскладки строк: метка CASE всегда на своей строке (сливать её с несколькими операторами в одну строку некорректно), раскладка операторов в теле сохраняется как у автора, простой IF с авторскими переносами не склеивается (эти чекбоксы в окне блокируются).",
            u"max_blank_lines": u"Максимум авторских пустых строк подряд в любом месте текста; более длинные серии схлопываются. Сработает ТОЛЬКО при отмеченном «Сохранять авторские переносы» (поэтому чекбокс без него заблокирован): без «Сохранять авторские переносы» авторские пустые строки не сохраняются вовсе, и пустые строки ведёт политика «перед/после...». Авторские пустые на границе вложенности (перед END внешнего блока, перед меткой CASE) удаляются всегда. Настройки «перед/после...» гарантируют минимум в своих местах и этим лимитом не ограничиваются.",
            u"blank_around_case_labels": u"Ставить пустую строку ВОКРУГ меток CASE: перед первой меткой (после «CASE ... OF»), между метками (между концом одной ветви и следующей меткой) и после последней ветви (перед END_CASE). Пустые, вставленные этой настройкой, не удаляются схлопыванием и лимитом «Пустых строк подряд не более».",
            u"stmts_one_per_line": u"Каждый оператор — на своей строке: после ';' строка всегда заканчивается. Действует только при выключенном «Сохранять авторские переносы» (с ним раскладку ведёт автор — чекбокс блокируется). Без этой галки авторские переносы между операторами сохраняются: операторы, записанные автором в одну строку, остаются в одной (пока влезает в лимит длины), а оператор, который автор начал с новой строки, остаётся на своей.",
            u"break_at_stmt_boundary": u"Длинную строку разбивать в первую очередь на ГРАНИЦЕ операторов (после ';'): завершённый оператор целиком уходит на свою строку, следующий начинает с обычного отступа (без доп. уровня). Если в строке только один оператор и границ нет — перенос как обычно (после ',', '(', перед оператором) с доп. уровнем отступа.",
            u"align_case_label_stmt": u"Одиночные ветви CASE («метка: оператор;» — оператор на той же строке, что и метка) выравнивать по первому символу оператора: все операторы в столбик после самой длинной метки этого CASE. Многострочные ветви (метка на отдельной строке) не затрагиваются; вложенные CASE выравниваются по своим меткам.",
            u"keywords_upper": u"Печатать ключевые слова (IF, THEN, END_IF...) заглавными буквами.",
            u"single_line_if": u"IF, у которого в каждой ветви не более одного оператора, записывать одной строкой (IF b THEN x := 1; ELSE x := 2; END_IF) — если строка влезает в ограничение длины. Не действует при включённом «Сохранять авторские переносы»: авторский IF остаётся так, как его записал автор (чекбокс блокируется).",
            u"blank_before_body": u"Гарантировать не менее N пустых строк перед оператором с телом (IF, CASE, FOR, WHILE, REPEAT) — только если предыдущий оператор на том же уровне вложенности (идут друг за другом). Перед вложенным оператором (в начале тела после THEN/ELSE/метки) пустая не ставится. Если у автора их больше (в пределах «не более») — сохраняются; если меньше — форматтер добавляет недостающие.",
            u"blank_after_body": u"Гарантировать не менее N пустых строк после закрывающего оператора (END_IF, END_CASE, END_FOR, END_WHILE, END_REPEAT) — только если следующий оператор на том же уровне вложенности. Пустая на границе вложенности (перед END внешнего блока, перед меткой CASE) не ставится и авторская там удаляется: вложенные операторы не разделяются пустыми строками.",
            u"blank_after_var": u"Гарантировать не менее N пустых строк после VAR-блока (END_VAR).",
            u"blank_after_multiline": u"Гарантировать не менее N пустых строк после оператора, занимающего несколько строк (вызов или присваивание, разбитое на строки) — только если следующий оператор на том же уровне вложенности.",
            u"blank_before_comment": u"Гарантировать не менее N пустых строк перед комментарием на отдельной строке — только если предыдущая строка на том же уровне вложенности (в начале тела блока, в теле CASE и внутри VAR-блоков — не ставится).",
            u"blank_after_comment": u"Гарантировать не менее N пустых строк после комментария на отдельной строке — только если следующая строка на том же уровне вложенности (в теле CASE и внутри VAR-блоков — не ставится).",
            u"remove_blank_in_var": u"Убирать авторские пустые строки внутри VAR-блоков (объявления будут идти сплошняком). Пустые строки между самими VAR-блоками и в коде не затрагиваются.",
            u"space_after_comma": u"Пробел после запятой: «f(a, b)».",
            u"space_before_comma": u"Пробел перед запятой: «f(a , b)».",
            u"space_before_semicolon": u"Пробел перед точкой с запятой: «x := 1 ;».",
            u"space_around_dot": u"Пробелы вокруг точки доступа: «a . b» (обычно выключено).",
            u"space_around_comment": u"Пробел перед комментарием «//» в конце строки кода.",
            u"space_before_colon": u"Пробел перед ':' в объявлениях: «x : INT».",
            u"space_after_colon": u"Пробел после ':' в объявлениях: «x : INT».",
            u"stmt_newline_after_label": u"После метки ветви CASE оператор печатается с новой строки (иначе — операторы ветви в одну строку с меткой: «1: x := 1;»). Не действует при включённом «Сохранять авторские переносы»: метка всегда остаётся на своей строке, а раскладка операторов — как у автора (чекбокс блокируется).",
            u"single_stmt_on_label_line": u"Если после метки CASE идёт ровно один оператор (включая блок IF/CASE/FOR/WHILE/REPEAT) — печатать его на строке с меткой («1: x := 1;»), даже при включённом «Первый оператор после метки CASE — с новой строки». Ветви с несколькими операторами — не затрагиваются. Не действует при включённом «Сохранять авторские переносы»: авторский перенос одиночного оператора сохраняется (чекбокс блокируется).",
            u"case_uniform_labels": u"Если при текущих настройках хотя бы одна ветвь CASE занимает больше одной строки, то «Одиночный оператор на одной строке с меткой» в этом CASE (только на его уровне) не применяется: все метки остаются на своих строках — единый стиль внутри CASE. Вложенные CASE не затрагиваются.",
            u"stack_args_min": u"Число аргументов функции/ФБ, начиная с которого надо расставлять их в столбик: каждый аргумент — на своей строке, первый — со строки после '('. По умолчанию 200 — фактически никогда.",
            u"align_assignments": u"Выравнивать подряд идущие присваивания в столбик по ':='.",
            u"align_eol_comments": u"Выравнивать хвостовые комментарии '// ...' подряд идущих строк в один столбец.",
            u"align_var_declarations": u"Выравнивать объявления в VAR-блоках по двоеточию: имя : тип := значение ; — столбцами имя/тип/значение/комментарий. Действует на все виды VAR-блоков (VAR, VAR_INPUT, VAR_OUTPUT, VAR_IN_OUT, VAR_GLOBAL, VAR_TEMP, VAR_STAT, VAR_CONFIG).",
            u"align_var_assignments": u"В VAR-блоках выравнивать ':=' в отдельный столбик, даже если инициализатор есть не у всех объявлений группы (без неё — только когда у всех).",
            u"align_invocation_params": u"Параметры многострочного вызова выравнивать по колонке '(' первой строки, а не фиксированным отступом.",
            u"align_case_assignments": u"В теле ветвей CASE подряд идущие присваивания (одноимённый отступ, каждая строка — «имя := ...») выравнивать по ':=' в столбик: колонка ':=' — по самому длинному имени серии. Меточные строки («1: ...», «a.b: ...») в серию не входят; серии в разных ветвях выравниваются независимо.",
    u"stack_array_min": u"Число элементов инициализатора массива, начиная с которого надо расставлять их в столбик: первый элемент — со строки после '[', каждый последующий — после запятой. 0 — никогда не разбивать. Индексация a[i] не разбивается.",
            u"fix_encoding": u"Чинить кракозябры в комментариях (русский текст, прочитанный как Latin-1: «ïðèçíàê» → «признак»).",
        }
        HINTS[u"__src"] = u"Образец кода, на котором показывается действие всех настроек."
        HINTS[u"__out"] = u"Живой предпросмотр: результат форматирования образца с текущими настройками. Красный фон — код не разбирается."
        HINTS[u"__auto"] = (u"Автообновление: любое изменение настройки "
                            u"автоматически перестраивает предпросмотр. "
                            u"Для большого образца (например, загруженного "
                            u"модуля) отключите — тогда перестроение "
                            u"ручной кнопкой «Обновить».")

        def build():
            s = settings_from_cfg()
            if u"--defaults" in sys.argv:
                s = stfmt.STSettings()   # заводские дефолты, без cfg
            # «По умолчанию» = настройки, с которыми открыто окно:
            # снапшот до любых правок в диалоге
            default_cfg = _settings_to_cfg(s)
            controls = {}   # field -> (kind, control)

            form = Form()
            form.Text = (u"Настройки FormatST v%s   [движок: %s]"
                         % (VERSION, getattr(stfmt, u"__file__", u"?")))
            form.ClientSize = Size(1160, 986)
            form.FormBorderStyle = FormBorderStyle.Sizable
            form.StartPosition = FormStartPosition.CenterScreen
            form.TopMost = True
            form.MinimumSize = Size(1080, 942)
            # Дно окна: нижний ряд кнопок, а над ним — общая нижняя граница
            # полей «Предпросмотр» и «Ошибки». При изменении размера окно
            # двигает эти границы вместе с кнопками (якоря ниже).
            _cl_h = form.ClientSize.Height
            _btn_y = _cl_h - 36   # зазор 8 + высота кнопок 28
            _bot_lim = _btn_y - 8
            # моноширинный шрифт: Hack -> Consolas -> Courier New
            # -> GenericMonospace (см. mono_font выше)
            mono = mono_font(9.0) or Font(u"Consolas", 9.0)
            tips = ToolTip()

            # Редактор с панелью номеров строк: RichTextBox (у него есть
            # событие VScroll) + Panel слева, на которой перерисовываются
            # номера видимых строк.
            def make_gutter(tb):
                gut = Panel()
                gut.Width = 34

                def sync(*_a):
                    gut.Invalidate()

                tb.VScroll += sync
                tb.TextChanged += sync
                tb.KeyUp += sync

                def paint(sender, ea):
                    g = ea.Graphics
                    total = tb.GetLineFromCharIndex(tb.TextLength) + 1
                    first = tb.GetLineFromCharIndex(
                        tb.GetCharIndexFromPosition(Point(2, 2)))
                    n = first
                    while n < total:
                        pt = tb.GetPositionFromCharIndex(
                            tb.GetFirstCharIndexFromLine(n))
                        if pt.Y > gut.Height:
                            break
                        if pt.Y >= 0:
                            g.DrawString(unicode(n + 1), mono,
                                         Brushes.Gray, 2.0, float(pt.Y + 1))
                        n += 1

                gut.Paint += paint
                return gut

            def make_editor(with_gutter):
                tb = RichTextBox()
                tb.Multiline = True
                tb.ScrollBars = RichTextBoxScrollBars.Both
                tb.WordWrap = False
                tb.Font = mono
                tb.DetectUrls = False
                gut = make_gutter(tb) if with_gutter else None
                return tb, gut

            def group(title, x, y, w, h):
                g = GroupBox()
                g.Text = title
                g.SetBounds(x, y, w, h)
                form.Controls.Add(g)
                return g

            def add_bool(g, field, label, x, y, w):
                c = CheckBox()
                c.Text = label
                c.SetBounds(x, y, w, 22)
                c.Checked = bool(getattr(s, field))
                g.Controls.Add(c)
                controls[field] = (u"bool", c)
                if field in HINTS:
                    tips.SetToolTip(c, HINTS[field])
                return c

            def add_int(g, field, label, x, y, w, lo, hi, lw=200):
                lb = Label()
                lb.Text = label
                lb.SetBounds(x, y, lw, 20)
                lb.AutoEllipsis = True
                n = NumericUpDown()
                n.Minimum = Decimal(lo)
                n.Maximum = Decimal(hi)
                n.Value = Decimal(max(lo, min(hi, int(getattr(s, field)))))
                n.SetBounds(x + lw, y - 2, 64, 22)
                g.Controls.Add(lb)
                g.Controls.Add(n)
                controls[field] = (u"int", n)
                if field in HINTS:
                    tips.SetToolTip(lb, HINTS[field])
                    tips.SetToolTip(n, HINTS[field])
                return n

            # --- левая колонка: группы настроек ---
            # Ширина 566 (а не 560): спинки правого подстолбца
            # (x=300 + 200 + 64 = 564) не должны упираться в правую
            # границу группы, иначе «прилипают» к ней.
            # Порядок групп сверху вниз: Кодировка, Выравнивание в
            # столбики, Отступ и пробелы, Пустые строки, Операторы,
            # Групповые элементы, Преднастройки.
            LX, GW = 10, 566
            # Отступ и пробелы: всё, что связано с отступами и пробелами
            # между токенами
            g1 = group(u"Отступ и пробелы", LX, 240, GW, 172)
            add_int(g1, u"indent_spaces", u"Отступ, пробелов:", 10, 24, 210, 1, 8)
            add_bool(g1, u"indent_use_tabs", u"Отступ табуляцией", 300, 24, 250)
            add_bool(g1, u"space_after_comma", u"после запятой", 10, 52, 240)
            add_bool(g1, u"space_before_comma", u"перед запятой", 300, 52, 240)
            add_bool(g1, u"space_before_semicolon", u"перед ';'", 10, 80, 240)
            add_bool(g1, u"space_around_dot", u"вокруг точки", 300, 80, 240)
            add_bool(g1, u"space_around_comment", u"пробел перед //", 10, 108, 240)
            add_bool(g1, u"space_before_colon", u"перед ':' (объявления)", 300, 108, 250)
            add_bool(g1, u"space_after_colon", u"после ':' (объявления)", 10, 136, 240)

            # Пустые строки: всё, что добавляет/убирает пустые строки
            # и режет длинные (переносы строк и пустые строки)
            g2 = group(u"Пустые строки", LX, 418, GW, 196)
            add_int(g2, u"max_line_length", u"Резать строки длиннее:", 10, 24, 210, 0, 400)
            add_bool(g2, u"keep_breaks", u"Сохранять авторские переносы", 300, 24, 250)
            add_int(g2, u"max_blank_lines", u"Пустых строк подряд не более:", 10, 52, 210, 0, 10)
            add_bool(g2, u"remove_blank_in_var", u"убирать пустые строки внутри VAR-блоков", 300, 52, 250)
            add_int(g2, u"blank_before_body", u"перед IF/CASE/FOR/WHILE:", 10, 80, 180, 0, 3)
            add_int(g2, u"blank_after_body", u"после END_IF/END_CASE:", 300, 80, 180, 0, 3)
            add_int(g2, u"blank_after_var", u"после VAR-блока:", 10, 108, 180, 0, 3)
            add_int(g2, u"blank_after_multiline", u"после многострочного:", 300, 108, 180, 0, 3)
            add_int(g2, u"blank_before_comment", u"перед комментарием:", 10, 136, 180, 0, 3)
            add_int(g2, u"blank_after_comment", u"после комментария:", 300, 136, 180, 0, 3)
            add_bool(g2, u"blank_around_case_labels",
                     u"пустые строки вокруг меток CASE", 10, 164, 280)
            add_bool(g2, u"break_at_stmt_boundary",
                     u"перенос на границе операторов (после ';')",
                     300, 164, 260)

            g3 = group(u"Операторы", LX, 620, GW, 166)
            add_bool(g3, u"single_line_if", u"Простой IF — в одну строку", 10, 24, 200)
            add_bool(g3, u"keywords_upper", u"Ключевые слова ВЕРХНИМ регистром", 300, 24, 250)
            add_bool(g3, u"stmt_newline_after_label", u"Первый оператор после метки CASE — с новой строки", 10, 52, 540)
            add_bool(g3, u"single_stmt_on_label_line", u"Одиночный оператор на одной строке с меткой", 10, 82, 540)
            add_bool(g3, u"case_uniform_labels",
                     u"Единый стиль меток CASE (если есть многострочная ветвь)",
                     10, 110, 540)
            add_bool(g3, u"stmts_one_per_line",
                     u"Каждый оператор — на своей строке", 10, 138, 300)

            g4 = group(u"Групповые элементы", LX, 792, GW, 80)
            add_int(g4, u"stack_args_min", u"Аргументы функции в столбик, если их не менее:", 10, 24, 330, 2, 1000)
            add_int(g4, u"stack_array_min", u"Элементы массива в столбик, если их не менее:", 10, 52, 330, 0, 1000)

            RX, RW = 584, 560
            g5 = group(u"Выравнивание в столбики", LX, 94, GW, 140)
            add_bool(g5, u"align_assignments", u"Выравнивание по ':='", 10, 26, 250)
            add_bool(g5, u"align_eol_comments", u"Хвостовые комментарии //", 280, 26, 250)
            add_bool(g5, u"align_var_declarations", u"Выравнивание по ':' (объявлению) в VAR-блоках", 10, 54, 520)
            add_bool(g5, u"align_var_assignments", u"Выравнивание по ':=' в VAR-блоках", 10, 82, 260)
            add_bool(g5, u"align_case_assignments", u"Выравнивание по ':=' в ветвях CASE", 280, 82, 270)
            add_bool(g5, u"align_invocation_params", u"Параметры вызова по '('", 280, 54, 260)
            add_bool(g5, u"align_case_label_stmt",
                     u"оператор по метке (одиночные ветви CASE)", 10, 110, 320)

            g6 = group(u"Кодировка", LX, 10, GW, 78)
            add_bool(g6, u"fix_encoding", u"Исправлять кракозябры в комментариях (cp1251)", 10, 28, 510)

            # --- предпросмотр ---
            # Исходник РЕДАКТИРУЕМЫЙ: можно вставить свой код и крутить
            # настройки, глядя на результат (режим тестирования).
            lbl_src = Label()
            lbl_src.Text = u"Образец кода до автоформатирования:"
            lbl_src.SetBounds(RX, 14, 300, 18)

            def _obj_path(obj):
                """Путь объекта в дереве проекта: 'Device/App/PLC_PRG'
                (подъём по свойству parent до корня)."""
                parts = []
                try:
                    cur = obj
                    for _ in range(32):  # защита от зацикливания
                        cur = cur.parent
                        if cur is None:
                            break
                        try:
                            if getattr(cur, u"is_root", False):
                                break
                        except Exception:
                            pass
                        try:
                            parts.append(cur.get_name())
                        except Exception:
                            break
                    parts.reverse()
                    return u"/".join(parts)
                except Exception:
                    return u""

            def load_module_code(sender=None, args=None):
                """Список модулей открытого проекта -> выбор -> вставить код
                выбранного модуля (объявления + реализация) в поле исходного
                кода. По умолчанию выбран PLC_PRG, если он есть в проекте."""
                # projects внедряется CODESYS в __main__ главного скрипта,
                # в этом модуле его нет — достаём оттуда
                import sys as _sys
                _m = _sys.modules.get(u"__main__")
                projects_api = getattr(_m, u"projects", None) if _m else None
                if projects_api is None:
                    MessageBox.Show(form,
                                    u"Объект projects недоступен: скрипт "
                                    u"запущен вне CODESYS.",
                                    u"FormatST", MessageBoxButtons.OK,
                                    MessageBoxIcon.Warning)
                    return
                try:
                    proj = projects_api.primary
                except Exception:
                    proj = None
                if proj is None:
                    MessageBox.Show(form, u"Открытого проекта нет.",
                                    u"FormatST", MessageBoxButtons.OK,
                                    MessageBoxIcon.Warning)
                    return
                objs = []
                try:
                    try:
                        children = proj.get_children(True)
                    except TypeError:
                        children = proj.get_children(recursive=True)
                    for obj in children:
                        try:
                            if getattr(obj, u"has_textual_declaration", False) \
                               or getattr(obj, u"has_textual_implementation",
                                          False):
                                objs.append(obj)
                        except Exception:
                            continue
                except Exception as e:
                    MessageBox.Show(form,
                                    u"Не удалось перечислить объекты "
                                    u"проекта:\n%s" % e,
                                    u"FormatST", MessageBoxButtons.OK,
                                    MessageBoxIcon.Warning)
                    return
                if not objs:
                    MessageBox.Show(form,
                                    u"В проекте нет модулей с текстовым "
                                    u"кодом.",
                                    u"FormatST", MessageBoxButtons.OK,
                                    MessageBoxIcon.Warning)
                    return
                from System.Windows.Forms import ListBox
                sel = Form()
                sel.Text = u"Выберите модуль"
                sel.FormBorderStyle = FormBorderStyle.FixedDialog
                sel.MaximizeBox = False
                sel.MinimizeBox = False
                sel.ShowInTaskbar = False
                sel.ClientSize = Size(480, 320)
                lb = ListBox()
                lb.SetBounds(12, 28, 456, 232)
                lb.IntegralHeight = False
                default_idx = 0
                found_prg = False
                for i, obj in enumerate(objs):
                    try:
                        nm = obj.get_name()
                    except Exception:
                        nm = u"<без имени>"
                    p = _obj_path(obj)
                    lb.Items.Add(nm if not p else u"%s   [%s]" % (nm, p))
                    if nm == u"PLC_PRG" and not found_prg:
                        default_idx = i
                        found_prg = True
                lb.SelectedIndex = default_idx
                okb = Button()
                okb.Text = u"Загрузить"
                okb.SetBounds(258, 276, 110, 28)
                okb.DialogResult = DialogResult.OK
                cxb = Button()
                cxb.Text = u"Отмена"
                cxb.SetBounds(378, 276, 90, 28)
                cxb.DialogResult = DialogResult.Cancel
                sel.Controls.Add(lb)
                sel.Controls.Add(okb)
                sel.Controls.Add(cxb)
                sel.AcceptButton = okb
                sel.CancelButton = cxb
                if sel.ShowDialog(form) != DialogResult.OK:
                    return
                idx = lb.SelectedIndex
                if idx < 0:
                    return
                try:
                    obj = objs[idx]
                    parts = []
                    decl = getattr(obj, u"textual_declaration", None)
                    impl = getattr(obj, u"textual_implementation", None)
                    if decl is not None:
                        parts.append(decl.text or u"")
                    if impl is not None:
                        if parts:
                            parts.append(u"")
                        parts.append(impl.text or u"")
                    tb_src.Text = u"\n".join(parts).replace(u"\n", u"\r\n")
                    refresh_preview()
                except Exception as e:
                    MessageBox.Show(form, u"Ошибка чтения модуля:\n%s" % e,
                                    u"FormatST", MessageBoxButtons.OK,
                                    MessageBoxIcon.Warning)

            def refresh_manually(sender=None, args=None):
                refresh_preview()

            btn_load = Button()
            btn_load.Text = u"Загрузить код модуля…"
            btn_load.SetBounds(RX + RW - 170, 10, 170, 24)
            btn_load.Click += load_module_code
            tips.SetToolTip(btn_load,
                            u"Открыть список модулей открытого проекта и "
                            u"вставить код выбранного (объявления и "
                            u"реализация) в поле исходного кода. По "
                            u"умолчанию выбран PLC_PRG, если он есть.")

            tb_src, gut_src = make_editor(True)
            # правый столбец начинается с верхней границы окна; поля
            # «образец» и «предпросмотр» — одной высоты, между ними —
            # строка заголовка предпросмотра; под предпросмотром —
            # «Нераспарсенный синтаксис» (4 строки, прижато к низу)
            gut_src.SetBounds(RX, 36, 34, 364)
            tb_src.SetBounds(RX + 34, 36, RW - 34, 364)
            tb_src.Text = SAMPLE.replace(u"\n", u"\r\n")
            tips.SetToolTip(tb_src, HINTS[u"__src"])

            lbl_out = Label()
            lbl_out.Text = u"Предпросмотр:"
            lbl_out.SetBounds(RX, 408, 150, 18)
            btn_fmt = Button()
            btn_fmt.Text = u"Обновить"
            btn_fmt.SetBounds(RX + RW - 120, 404, 120, 24)
            btn_fmt.Click += refresh_manually
            tips.SetToolTip(btn_fmt,
                            u"Переформатировать текущий текст исходного кода "
                            u"с настройками (после правки кода вручную).")
            # «Автообновление»: переключение перестроения предпросмотра при
            # каждом изменении настройки (по умолчанию вкл; для большого
            # образца вызывает торможение — тогда кнопкой вручную).
            # Стоит сразу ЛЕВО от кнопки «Обновить» (не по центру столбца —
            # при сужении окна не теряется из виду).
            ck_auto = CheckBox()
            ck_auto.Text = u"Автообновление"
            ck_auto.Checked = True
            ck_auto.SetBounds(RX + RW - 120 - 8 - 140, 408, 140, 20)
            # чекбокс поверх метки «Предпросмотр:» (та добавляется раньше и
            # без этого при сужении окна заезжает под непрозрачный фон метки)
            tb_out, gut_out = make_editor(True)
            tb_out.ReadOnly = True
            # ReadOnly по умолчанию подставляет серый фон
            # (SystemColors.Control) — явно держим белый, как у исходника
            tb_out.BackColor = Color.White
            gut_out.SetBounds(RX, 434, 34, 364)
            tb_out.SetBounds(RX + 34, 434, RW - 34, 364)
            tips.SetToolTip(tb_out, HINTS[u"__out"])
            # Поле «Нераспарсенный синтаксис»: под предпросмотром в правом
            # столбце, фиксированная высота 4 строки, прижато к нижней
            # границе; весь текст можно скопировать (кнопка «Скопировать
            # сообщение об ошибке в буфер» в левом углу нижнего ряда).
            # Росту окна уступает предпросмотр (якоря ниже).
            tb_errs, _ = make_editor(False)
            tb_errs.ReadOnly = True
            tb_errs.BackColor = Color.White  # см. tb_out: ReadOnly = серый
            tb_errs.SetBounds(RX, _bot_lim - 64, RW, 64)
            tb_errs.ForeColor = Color.Firebrick
            lbl_errs = Label()
            lbl_errs.Text = u"Нераспарсенный синтаксис:"
            lbl_errs.SetBounds(RX, _bot_lim - 86, 300, 18)

            def on_copy_errs(sender, args):
                try:
                    from System.Windows.Forms import Clipboard
                    if tb_errs.Text:
                        Clipboard.SetText(tb_errs.Text)
                except Exception:
                    traceback.print_exc()
            btn_copy = Button()
            btn_copy.Text = u"Скопировать сообщение об ошибке в буфер"
            # левый угол нижнего ряда (вместе с OK/Отменой)
            btn_copy.SetBounds(10, _btn_y, 270, 28)
            btn_copy.Enabled = False
            btn_copy.Click += on_copy_errs

            def current_settings():
                s2 = stfmt.STSettings()
                for field, (kind, c) in controls.items():
                    if kind == u"bool":
                        setattr(s2, field, bool(c.Checked))
                    else:
                        try:
                            setattr(s2, field, int(c.Value))
                        except Exception:
                            pass
                return s2

            def refresh_preview(*_a):
                try:
                    s2 = current_settings()
                    src = tb_src.Text.replace(u"\r\n", u"\n")
                    out, errs = format_sample(src, s2)
                    tb_out.Text = out.replace(u"\n", u"\r\n")
                    # фон не красим: красным подсвечиваются ТОЛЬКО строки
                    # с ошибками (см. _mark_errors)
                    tb_src.BackColor = Color.White
                    if errs:
                        rows = []
                        for _e in errs:
                            _s = _e if isinstance(_e, unicode) else unicode(_e)
                            if isinstance(_e, tuple) and len(_e) >= 3:
                                rows.append(u"строка %s, поз. %s: %s"
                                            % (_e[0], _e[1], _e[2]))
                                continue
                            # строки вида 'Ошибок разбора: 3. строка 17,
                            # столбец 11: ... | строка 53, ...' — режем на
                            # отдельные строки для читаемости
                            _s = re.sub(u"^Ошибок разбора:\\s*\\d+\\.\\s*",
                                        u"", _s)
                            for _part in _s.split(u" | "):
                                if _part:
                                    rows.append(_part)
                        tb_errs.Text = (u"Ошибок разбора: %d\r\n%s"
                                        % (len(errs), u"\r\n".join(rows)))
                    else:
                        tb_errs.Text = u""
                    btn_copy.Enabled = bool(errs)
                    _mark_errors(tb_src, errs)
                    _mark_errors(tb_out, errs)
                    tips.SetToolTip(tb_out, (u"Красным выделены строки с "
                                             u"ошибками разбора; полный "
                                             u"текст — в поле слева")
                                    if errs else HINTS[u"__out"])
                except Exception as e:
                    tb_errs.Text = u"%s: %s" % (type(e).__name__, e)
                    btn_copy.Enabled = True

            def _mark_errors(tb, errs):
                """Подсвечивает красным ТОЛЬКО строки с ошибками разбора.

                Ошибки приходят либо кортежами (line, col, msg), либо одной
                строкой 'Ошибок разбора: N. строка 17, столбец 11: ... | ...'
                — номера строк вытаскиваются регуляркой.
                """
                try:
                    tb.SelectAll()
                    tb.SelectionBackColor = Color.White
                    tb.SelectionLength = 0
                    lines = tb.Lines
                    bad = set()
                    for e in errs or []:
                        if isinstance(e, tuple):
                            try:
                                bad.add(int(e[0]))
                            except Exception:
                                pass
                            continue
                        s = e if isinstance(e, unicode) else unicode(e)
                        for m in re.finditer(u"строка\\s+(\\d+)", s):
                            bad.add(int(m.group(1)))
                    for line in bad:
                        if 1 <= line <= len(lines):
                            start = tb.GetFirstCharIndexFromLine(line - 1)
                            tb.Select(start, len(lines[line - 1]))
                            tb.SelectionBackColor = Color.Tomato
                    tb.Select(0, 0)
                except Exception:
                    pass

            tips.SetToolTip(ck_auto, HINTS[u"__auto"])

            def on_auto_changed(*_a):
                # возвращение «Автообновления» — сразу показать актуальный
                # результат накопленных изменений
                if ck_auto.Checked:
                    refresh_preview()
            ck_auto.CheckedChanged += on_auto_changed

            def on_setting_changed(*_a):
                if ck_auto.Checked:
                    refresh_preview()

            # Зависимости между настройками: «Сохранять авторские переносы»
            # подавляет настройки раскладки строк — авторская компоновка
            # (оператор на строке с меткой / с переносом, IF в строку /
            # с переносами, операторы в одной строке) не ломается,
            # поэтому эти чекбоксы блокируются, пока «Сохранять авторские
            # переносы» включён.
            cb_keep = controls[u"keep_breaks"][1]
            cb_suppressed = (u"stmt_newline_after_label",
                             u"single_stmt_on_label_line",
                             u"single_line_if",
                             u"stmts_one_per_line")

            # «Пустых строк подряд не более» имеет смысл только вместе с
            # «Сохранять авторские переносы» (лимит — на авторских пустых;
            # без keep_breaks авторские пустые не сохраняются вовсе),
            # поэтому спинка блокируется, пока keep_breaks выключен.
            num_blank = controls[u"max_blank_lines"][1]

            def sync_deps(*_a):
                for key in cb_suppressed:
                    controls[key][1].Enabled = not cb_keep.Checked
                num_blank.Enabled = cb_keep.Checked

            for field, (kind, c) in controls.items():
                if kind == u"bool":
                    c.CheckedChanged += on_setting_changed
                else:
                    c.ValueChanged += on_setting_changed
            cb_keep.CheckedChanged += sync_deps
            sync_deps()   # начальное состояние (Checked ставили до хэндлеров)

            # --- пресеты (группа «Преднастройки») ---
            # «По умолчанию» — снапшот настроек, с которыми открыто окно
            # (default_cfg); пользовательские пресеты хранятся в cfg
            # секциями [preset:Имя]: можно создать (вписать имя,
            # «Сохранить пресет»), применить (выбором из списка),
            # перезаписать и удалить.
            g7 = group(u"Преднастройки", LX, 850, GW, 90)
            lbl_pre = Label()
            lbl_pre.Text = u"Пресет:"
            lbl_pre.SetBounds(10, 26, 60, 20)
            g7.Controls.Add(lbl_pre)
            from System.Windows.Forms import ComboBox, ComboBoxStyle
            presets = load_presets()

            def refresh_preset_list(keep=None):
                cb_pre.Items.Clear()
                cb_pre.Items.Add(DEFAULT_PRESET)
                for name in sorted(presets.keys()):
                    cb_pre.Items.Add(name)
                if keep is not None:
                    cb_pre.Text = keep

            def apply_preset(name):
                if name == DEFAULT_PRESET:
                    # «По умолчанию» = настройки, с которыми открыто окно
                    p = apply_cfg(stfmt.STSettings(), default_cfg)
                elif name in presets:
                    p = apply_cfg(stfmt.STSettings(), presets[name])
                else:
                    return False
                for field, (kind, c) in controls.items():
                    val = getattr(p, field)
                    if kind == u"bool":
                        c.Checked = bool(val)
                    else:
                        c.Value = Decimal(int(val))
                return True

            cb_pre = ComboBox()
            cb_pre.DropDownStyle = ComboBoxStyle.DropDown
            refresh_preset_list()
            cb_pre.SetBounds(70, 22, 190, 23)
            g7.Controls.Add(cb_pre)

            def on_preset(sender, args):
                if cb_pre.SelectedItem is not None:
                    apply_preset(unicode(cb_pre.SelectedItem))
            cb_pre.SelectedIndexChanged += on_preset

            btn_psave = Button()
            btn_psave.Text = u"Сохранить пресет"
            btn_psave.SetBounds(268, 21, 145, 25)
            g7.Controls.Add(btn_psave)

            def on_psave(sender, args):
                try:
                    name = unicode(cb_pre.Text).strip()
                    if not name:
                        MessageBox.Show(form,
                                        u"Впишите имя пресета в поле «Пресет».",
                                        u"FormatST", MessageBoxButtons.OK,
                                        MessageBoxIcon.Warning)
                        return
                    if name == DEFAULT_PRESET:
                        MessageBox.Show(form,
                                        u"Пресет «%s» встроенный — его нельзя "
                                        u"перезаписать. Впишите другое имя."
                                        % DEFAULT_PRESET,
                                        u"FormatST", MessageBoxButtons.OK,
                                        MessageBoxIcon.Warning)
                        return
                    presets[name] = _settings_to_cfg(current_settings())
                    save_presets(presets)
                    refresh_preset_list(keep=name)
                except Exception:
                    traceback.print_exc()
            btn_psave.Click += on_psave

            btn_pdel = Button()
            btn_pdel.Text = u"Удалить пресет"
            btn_pdel.SetBounds(70, 52, 145, 25)
            g7.Controls.Add(btn_pdel)

            def on_pdel(sender, args):
                try:
                    name = unicode(cb_pre.Text).strip()
                    if name not in presets:
                        MessageBox.Show(form,
                                        u"«%s» — не пользовательский пресет."
                                        % (name or u"(пусто)"),
                                        u"FormatST", MessageBoxButtons.OK,
                                        MessageBoxIcon.Warning)
                        return
                    del presets[name]
                    save_presets(presets)
                    refresh_preset_list()
                except Exception:
                    traceback.print_exc()
            btn_pdel.Click += on_pdel

            # --- кнопки ---
            def on_ok(sender, args):
                try:
                    s2 = current_settings()
                    path = save_engine_cfg(s2)
                    box.append(s2)
                    box.append(path)
                    if path:
                        MessageBox.Show(
                            form,
                            u"Настройки сохранены:\n%s" % path,
                            u"FormatST", MessageBoxButtons.OK,
                            MessageBoxIcon.Information)
                    form.DialogResult = DialogResult.OK
                    form.Close()
                except Exception:
                    traceback.print_exc()
            ok = Button()
            ok.Text = u"OK"
            ok.SetBounds(930, _btn_y, 110, 28)
            ok.Click += on_ok
            cancel = Button()
            cancel.Text = u"Отмена"
            cancel.DialogResult = DialogResult.Cancel
            cancel.SetBounds(1050, _btn_y, 100, 28)

            for c in (g1, g2, g3, g4, g5, g6, g7, lbl_src, gut_src,
                      tb_src, lbl_out, gut_out, tb_out, tb_errs, lbl_errs,
                      btn_copy, btn_load, btn_fmt, ck_auto, ok, cancel):
                form.Controls.Add(c)
            ck_auto.BringToFront()  # см. комментарий у SetBounds ck_auto
            # при изменении размера окна поля правого столбца растут по
            # ширине; росту по высоте уступает предпросмотр, а
            # «Нераспарсенный синтаксис» (4 строки) прижат к нижней
            # границе над кнопками нижнего ряда
            _AR = AnchorStyles.Top | AnchorStyles.Left | AnchorStyles.Right
            tb_src.Anchor = _AR
            tb_out.Anchor = _AR | AnchorStyles.Bottom
            tb_errs.Anchor = (AnchorStyles.Bottom | AnchorStyles.Left
                              | AnchorStyles.Right)
            lbl_errs.Anchor = AnchorStyles.Bottom | AnchorStyles.Left
            ck_auto.Anchor = AnchorStyles.Top | AnchorStyles.Right
            _ATR = AnchorStyles.Top | AnchorStyles.Right
            btn_load.Anchor = _ATR
            btn_fmt.Anchor = _ATR
            _ARB = AnchorStyles.Bottom | AnchorStyles.Right
            ok.Anchor = _ARB
            cancel.Anchor = _ARB
            btn_copy.Anchor = AnchorStyles.Bottom | AnchorStyles.Left
            form.CancelButton = cancel
            # AcceptButton НЕ ставится: Enter в поле исходного кода должен
            # давать перевод строки, а не нажимать «OK» (см. История 1.4.0).
            refresh_preview()
            return form

        def run():
            try:
                form = build()
                if u"--screenshot" in sys.argv:
                    # скриншот для README: отрисовать в PNG и выйти
                    _i = sys.argv.index(u"--screenshot")
                    save_window_screenshot(form, sys.argv[_i + 1])
                elif u"--no-show" not in sys.argv:
                    form.ShowDialog()
            except Exception as e:
                err.append(u"%s: %s" % (type(e).__name__, e))

        t = thr.Thread(thr.ThreadStart(run))
        t.SetApartmentState(thr.ApartmentState.STA)
        t.Start()
        t.Join()
        if err:
            raise RuntimeError(err[0])
        if box:
            return (box[0], box[1] if len(box) > 1 else None)
        return (None, None)
    except Exception as e:
        print(u"Окно настроек недоступно: %s" % e)
        traceback.print_exc()
        return (None, None)


# --- самопроверка (без показа окна) ------------------------------------------

def selftest():
    global _config_paths
    ok = True

    def check(name, cond):
        print((u"ok   " if cond else u"FAIL ") + name)
        return cond

    # 1. дефолты = STweep
    s = stfmt.STSettings()
    ok &= check(u"defaults: keep_breaks", s.keep_breaks is True)
    ok &= check(u"defaults: max_line_length 150", s.max_line_length == 150)

    # 2. пресеты (встроенные функции + пользовательский round-trip)
    p13 = preset_old_v13()
    ok &= check(u"preset v1.3: no keep_breaks", p13.keep_breaks is False)
    p12 = preset_v12()
    ok &= check(u"preset v1.2: max_blank 3", p12.max_blank_lines == 3)
    test_cfg = os.path.join(_HERE, u"_test_format_st.cfg")
    paths_backup = _config_paths
    try:
        def _test_paths():
            return [test_cfg]
        _config_paths = _test_paths
        presets = {}
        presets[u"Мой"] = _settings_to_cfg(preset_v12())
        save_presets(presets)
        loaded = load_presets()
        ok &= check(u"preset round-trip", u"Мой" in loaded
                    and loaded[u"Мой"].get(u"max_blank_lines") == u"3")
        p = apply_cfg(stfmt.STSettings(), loaded[u"Мой"])
        ok &= check(u"preset apply", p.max_blank_lines == 3
                    and p.align_var_declarations is True)
        del presets[u"Мой"]
        save_presets(presets)
        ok &= check(u"preset delete", load_presets() == {})
    except Exception as e:
        ok &= check(u"preset round-trip (exception: %s)" % e, False)
    finally:
        _config_paths = paths_backup
        if os.path.isfile(test_cfg):
            os.remove(test_cfg)

    # 3. образец форматируется без ошибок
    out, errs = format_sample(SAMPLE, s)
    ok &= check(u"sample formats clean", errs == [])
    ok &= check(u"sample changed", out != SAMPLE)

    # 4. cfg round-trip
    test_cfg = os.path.join(_HERE, u"_test_format_st.cfg")
    paths_backup = _config_paths
    try:
        # временно подменяем пути конфига на тестовый файл
        def _test_paths():
            return [test_cfg]
        _config_paths = _test_paths
        s2 = preset_old_v13()
        s2.indent_spaces = 6
        path = save_engine_cfg(s2)
        ok &= check(u"cfg saved", path == test_cfg and os.path.isfile(test_cfg))
        loaded = load_engine_cfg()
        s3 = apply_cfg(stfmt.STSettings(), loaded)
        ok &= check(u"cfg round-trip indent", s3.indent_spaces == 6)
        ok &= check(u"cfg round-trip keep_breaks", s3.keep_breaks is False)
        ok &= check(u"cfg round-trip stack_args", s3.stack_args_min == 200)
        # [dialog] не теряется
        tf = io.open(test_cfg, u"w", encoding="utf-8")
        tf.write(u"[dialog]\nsearch = x\n")
        tf.close()
        save_engine_cfg(s2)
        loaded = load_engine_cfg()
        ok &= check(u"cfg keeps [engine] after rewrite", u"keep_breaks" in loaded)
        tf = io.open(test_cfg, encoding="utf-8")
        try:
            text = tf.read()
        finally:
            tf.close()
        ok &= check(u"cfg keeps [dialog]", u"[dialog]" in text)
    finally:
        _config_paths = paths_backup
        if os.path.isfile(test_cfg):
            os.remove(test_cfg)

    print(u"SELFTEST %s" % (u"PASSED" if ok else u"FAILED"))
    return ok


if __name__ == u"__main__":
    if u"--selftest" in sys.argv:
        sys.exit(0 if selftest() else 1)
    res = run_dialog()
    if res[0] is None:
        print(u"Настройки не изменены.")
    else:
        print(u"Окно настроек закрыто.")
