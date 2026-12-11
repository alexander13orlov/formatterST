# -*- coding: utf-8 -*-
# =============================================================================
# format_active.py — форматирование отступов ST-кода в проекте CODESYS V3.5.
#
# ЧТО ДЕЛАЕТ
#   Показывает диалог со списком всех текстовых объектов проекта (POU, ФБ,
#   методы, экшены, GVL, DUT... — всё, у чего есть текстовые секции).
#   - выбор объекта + «Форматировать» -> окно закрывается и сразу
#     форматируется выбранный объект (пока окно открыто, API CODESYS не
#     отвечает; отчёт — в Сообщениях и в лог-файле);
#   - пункт «<весь проект>» -> рекурсивно форматируются ВСЕ текстовые объекты;
#   - «Закрыть» / Esc / закрытие окна — выход без форматирования.
#   - окно можно растянуть за угол (Sizable); «Настройки…» — в верхнем
#     меню; внизу — «Директория сохранений» и «Директория скрипта».
#
#   Движок форматирования живёт в stfmt.py (лежит рядом); этот файл —
#   только «обёртка»: диалог + вызовы CODESYS Scripting API.
#
# КАК ЗАПУСКАТЬ
#   Открыть проект -> Tools -> Scripting -> Script File -> format_active.py
#   Отчёт и построчная трассировка изменений — в View -> Messages
#   (категория «Сообщения скриптов»). Проект НЕ сохраняется автоматически —
#   проверьте результат и сохраните сами (Ctrl+S).
#
# ДИАЛОГ
#   - основной список — развёрнутый ListBox: «имя   [путь/в/дереве]»,
#     по пути сразу видно, где объект лежит в проекте;
#   - «Категория»: Все / POU (есть реализация) / Только объявления (GVL, DUT);
#   - «Поиск»: слова через пробел (несколько пробелов подряд = один
#     разделитель), объект подходит, если КАЖДОЕ слово есть в его тексте;
#     фраза в кавычках ("..." или '...') ищется как точная подстрока
#     с пробелами; скобки [ ] из пути тоже ищутся;
#     «<весь проект>» участвует в поиске (найдётся по «весь», «проект», «<»);
#     если совпадений нет — строка «(ничего не найдено)», выбор её безопасен;
#   - запуск с аргументами командной строки (вне Script File): аргументы =
#     имена POU, диалог не показывается.
#
# ЧТО ИМЕННО ДЕЛАЕТ ФОРМАТИРОВАНИЕ (см. format_st.py)
#   - отступ 4 пробела по вложенности IF/FOR/WHILE/REPEAT/CASE/VAR;
#   - недостающие переносы строк вставляются (код одной строкой разбивается);
#   - вызов ФБ/функции, у которого аргументов >= stack_args_min (настройка,
#     по умолчанию 200 = выключено), — каждый аргумент на своей строке,
#     включая первый (перенос сразу после '(');
#   - строковые литералы и комментарии не трогаются;
#   - пробелы по PLCopen: ':=', '=>', сравнения, арифметика — по одному
#     пробелу с обеих сторон; перед ',', ';', ')' пробелов нет, после
#     ',' — один; «ADR(x)» слитно, «IF (x...)» с пробелом; унарные
#     '+/-' вплотную («x := -1»); содержимое строк и комментариев
#     не меняется;
#   - пустые строки: авторские серии схлопываются до max_blank_lines
#     (настройка, по умолчанию 1); гарантируются минимумы: перед
#     оператором с телом, после END_*, после VAR-блока, после
#     многострочного оператора (настройки blank_*); пустые строки в
#     начале и в конце секции удаляются совсем.
#   Трассировка печатает изменённые строки с показом непечатаемых символов:
#   пробел -> «·», таб -> \t, CR -> \r, неразрывный пробел -> \u00a0 —
#   сразу видно, где таб заменён пробелами и сколько их. Отличие ТОЛЬКО
#   в концевых переводах строки заменой не считается (иначе повторный
#   запуск рапортовал бы изменения на нетронутом коде).
#
# РЕЗЕРВНАЯ КОПИЯ (Ctrl+Z изменения скрипта НЕ откатывает!)
#   Перед каждой заменой исходный текст секции дописывается в файл
#   _preformat_<дата_время>.st в каталоге настроек (там же, где
#   format_st.cfg и лог; кодировка UTF-8). Если
#   результат не понравился и проект уже сохранён — исходный текст любого
#   объекта можно вернуть из этого файла копипастой (отмечено именем
#   объекта, секцией и путём в дереве). Выключается MAKE_BACKUP.
#
# ЛОГ
#   Всё, что скрипт пишет в Сообщения CODESYS, дублируется в файл
#   format_st.log в каталоге настроек (ротация при 5 МБ в .log.1).
#   Кнопки «Директория сохранений» (этот каталог) и «Директория скрипта»
#   (каталог установки) открываются в Проводнике.
#   Отчёт каждого нажатия «Форматировать» виден и в поле «Журнал» окна.
#
# ВАЖНЫЕ ОСОБЕННОСТИ CODESYS SCRIPTING (учтены ниже)
#   1. Нет API «активное окно/выделенный объект» (3S: CDS-45354 не реализован),
#      поэтому выбор — через диалог, а не по открытой вкладке.
#   2. Скрипты идут в MTA-потоке: WinForms ShowDialog работает только из
#      STA-потока — диалог создаётся в отдельном STA-потоке.
#   3. Необработанное исключение в .NET-потоке убивает процесс CODESYS —
#      тело диалогового потока обёрнуто в try/except.
#   4. Файл движка читается с явным close(): незакрытый дескриптор блокирует
#      повторный запуск скрипта («файл используется другим процессом»).
#   5. Текст берётся/меняется через ScriptTextualObject:
#      obj.textual_declaration.text / doc.replace(new_text) — API с 3.5.6.0.
# =============================================================================
# =============================================================================
# ОГЛАВЛЕНИЕ (состояние v1.10.0; номера строк — текущего файла)
#   114–118    импорты: datetime, io, os, sys, traceback
#   119–167    константы скрипта: VERSION, MAKE_BACKUP, MAX_TRACE_LINES,
#                ALL_ITEM; место файла format_st.cfg, _HERE_DIR, sys.path
#   168–169    импорты движка (stfmt) и окна настроек (settings_dialog)
#   172–262    конфигурация: _cfg_bool, _cfg_int, _config_paths, _config_dir,
#                _log_file_path, _log_write
#   263–337    _to_text, _UI_SESSION, _echo, load_config
#   338–429    save_config (пресеты), перегруз MAKE_BACKUP из cfg
#   430–486    API CODESYS: iter_textual_objects, obj_path
#   487–1058   диалог выбора ask_pou_name: список, категория, поиск, меню,
#                журнал, кнопки (отдельный STA-поток)
#   1059–1116  сессия: _pump_session, _do_format_request, _note_formatted,
#                _print_formatted_list
#   1146–1292  резервная копия исходного текста и восстановление:
#                _backup_file_path, _backup_append, _parse_backup_file,
#                restore_from_backup
#   1293–1351  diff изменений: _split_lines, _visible, _trace_changes
#   1352–1442  _format_doc, format_one, format_all
#   1443–1504  main() — точка входа
#
# Планируется разбивка на модули (после проверки v1.9.0 в работе):
# stfmt_codedys.py (API CODESYS + бэкап/восстановление), stfmt_ui.py (диалоги);
# format_active.py остаётся точкой входа (конфигурация, сессия, main).
# =============================================================================


import datetime
import io
import os
import sys
import traceback

# --- НАСТРОЙКИ --------------------------------------------------------------

# Версия скрипта (показывается в заголовке окна); ведётся в История_версий.md
VERSION = u"1.18.1"

# Скриншот главного окна для README: если перед вызовом ask_pou_name
# сюда установлен путь к PNG (внешним скриптом), окно рендерится в файл
# без показа, и сессия сразу закрывается. Пустая строка — обычный режим.
SCREENSHOT_PATH = u""

# Сохранять исходный текст каждой изменённой секции в резервный файл
# в каталоге настроек (там же, где format_st.cfg и лог; см. ниже).
# Ctrl+Z изменения скрипта не откатывает,
# поэтому это единственная страховка ПОСЛЕ сохранения проекта.
# Переопределяется cfg: [engine] make_backup = false
MAKE_BACKUP = True

# Максимум строк трассировки «было/стало» на одну секцию (чтобы Messages
# не разбухали на большом проекте). Переопределяется cfg:
# [engine] max_trace_lines = N
MAX_TRACE_LINES = 200

# Движок — модуль stfmt.py (ANTLR4-парсер, грамматика IEC 61131-3, диалект
# CODESYS) и окно настроек settings_dialog.py; оба лежат рядом, DLL парсера
# (STParserNet.dll, Antlr4.Runtime.Standard.dll) — тоже рядом.

# Пункт списка, означающий «отформатировать всё»
ALL_ITEM = u"<весь проект>"

# --- ФАЙЛ КОНФИГУРАЦИИ (format_st.cfg) ---------------------------------------
# Простой текстовый файл в формате INI (без сторонних библиотек — IronPython).
# Приоритет: значения из cfg ПЕРЕКРЫВАЮТ константы ниже и в format_st.py.
# При каждом успешном выборе в диалоге файл ПЕРЕЗАПИСЫВАЕТСЯ текущими
# настройками (последний выбранный POU, галки, категория, поиск, окно).
# Положение: рядом со скриптом; если каталог недоступен на запись
# (Program Files требует прав администратора) — в
# %LocalAppData%\CODESYS\FormatST\format_st.cfg.
CONFIG_NAME = u"format_st.cfg"

# Секции/ключи файла:
#   [engine]  настройки форматтера — те же ключи, что и в окне настроек
#             (settings_dialog.py); читаются через settings_dialog.apply_cfg
#             в объект stfmt.STSettings. Отсюда же читаются make_backup и
#             max_trace_lines (настройки этого скрипта, см. выше).
#   [dialog]  category, search_case, search1..search10 (история поиска),
#             selected (имя POU в фокусе), left/top/width/height
# Логические: true/false (1/0, yes/no, вкл/выкл тоже понимаются).

# Каталог скриптов — в sys.path для импорта движка и окна настроек
_HERE_DIR = os.path.dirname(os.path.abspath(__file__))
if _HERE_DIR not in sys.path:
    sys.path.insert(0, _HERE_DIR)

import stfmt                     # noqa: E402  движок форматтера v1.3
import settings_dialog as _sd    # noqa: E402  окно настроек и cfg [engine]


def _cfg_bool(v, default):
    s = unicode(v).strip().lower()
    if s in (u"true", u"1", u"yes", u"on", u"вкл", u"включено", u"да"):
        return True
    if s in (u"false", u"0", u"no", u"off", u"выкл", u"выключено", u"нет"):
        return False
    return default


def _cfg_int(v, default):
    try:
        return int(unicode(v).strip())
    except Exception:
        return default


def _config_paths():
    """Кандидаты положения cfg: рядом со скриптом, затем в профиле."""
    return [
        os.path.join(os.path.dirname(os.path.abspath(__file__)), CONFIG_NAME),
        os.path.join(os.environ.get(u"LOCALAPPDATA", u""), u"CODESYS",
                     u"FormatST", CONFIG_NAME),
    ]


# --- ЛОГ-ФАЙЛ И КАТАЛОГ НАСТРОЕК ---------------------------------------------
# Весь вывод скрипта (то, что попадает в Сообщения CODESYS) дублируется
# в лог-файл format_st.log в том же каталоге, где живёт конфигурация.
# Там же складываются резервные копии _preformat_*.st.

_LOG_NAME = u"format_st.log"
_LOG_MAX_BYTES = 5 * 1024 * 1024   # ротация: больше 5 МБ -> format_st.log.1
_config_dir_cache = None


def _config_dir():
    """Каталог, где реально живёт конфигурация: каталог существующего
    format_st.cfg; если cfg ещё нет — первый каталог, доступный на запись;
    в крайнем случае — каталог скрипта."""
    global _config_dir_cache
    if _config_dir_cache:
        return _config_dir_cache
    for p in _config_paths():
        if os.path.isfile(p):
            _config_dir_cache = os.path.dirname(p)
            return _config_dir_cache
    for p in _config_paths():
        d = os.path.dirname(p)
        try:
            if d and not os.path.isdir(d):
                os.makedirs(d)
            t = os.path.join(d, u"_writetest.tmp")
            f = io.open(t, u"w")
            try:
                f.write(u"x")
            finally:
                f.close()
            os.remove(t)
            _config_dir_cache = d
            return _config_dir_cache
        except Exception:
            continue
    _config_dir_cache = os.path.dirname(os.path.abspath(__file__))
    return _config_dir_cache


def _log_file_path():
    return os.path.join(_config_dir(), _LOG_NAME)


def _log_write(msg):
    """Дописывает строку в лог; при переполнении ротация в .1."""
    try:
        p = _log_file_path()
        try:
            if os.path.isfile(p) and os.path.getsize(p) > _LOG_MAX_BYTES:
                if os.path.isfile(p + u".1"):
                    os.remove(p + u".1")
                os.rename(p, p + u".1")
        except Exception:
            pass
        stamp = datetime.datetime.now().strftime(u"%Y-%m-%d %H:%M:%S")
        f = io.open(p, u"a", encoding=u"utf-8")
        try:
            f.write(u"[%s] %s\r\n" % (stamp, msg))
        finally:
            f.close()
    except Exception:
        pass


def _to_text(a):
    try:
        return unicode(a)
    except Exception:
        try:
            return repr(a)
        except Exception:
            return u"<непечатаемый объект>"


# Текущая сессия диалога (общее состояние потоков, см. ask_pou_name) или
# None — тогда _echo пишет только в Сообщения/лог-файл.
_UI_SESSION = None


def _echo(*args):
    """Вывод в Сообщения CODESYS + дублирование в лог-файл.

    Аналог print(): принимает любое число аргументов, склеивает пробелом.
    Если открыт диалог (сессия) — строка дублируется и в поле «Журнал»
    окна (в общий список, откуда его подхватывает таймер диалога).
    """
    msg = u" ".join(_to_text(a) for a in args)
    try:
        _log_write(msg)
    except Exception:
        pass
    s = _UI_SESSION
    if s is not None:
        try:
            s[u"monitor"].Enter(s[u"lock"])
            try:
                s[u"ui_log"].append(msg)
            finally:
                s[u"monitor"].Exit(s[u"lock"])
        except Exception:
            pass
    print(msg)


def load_config():
    """Читает cfg (первый существующий из кандидатов). Возвращает
    {секция: {ключ: строка}}; при любых проблемах — пустой словарь."""
    for path in _config_paths():
        try:
            if not os.path.isfile(path):
                continue
            cfg = {}
            section = u""
            f = io.open(path, encoding=u"utf-8")
            try:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith(u"#") or line.startswith(u";"):
                        continue
                    if line.startswith(u"[") and line.endswith(u"]"):
                        section = line[1:-1].strip().lower()
                        continue
                    if u"=" not in line:
                        continue
                    k, _, v = line.partition(u"=")
                    k = k.strip().lower()
                    # inline-комментарий срезается у ВСЕХ значений:
                    # «key = true  # пояснение» должно читаться как «true»
                    v = v.split(u"#", 1)[0].strip()
                    if k:
                        cfg.setdefault(section, {})[k] = v
            finally:
                f.close()
            return cfg
        except Exception:
            continue
    return {}


def save_config(cfg):
    """Пишет cfg: сначала пробует каталог скрипта, при отказе — профиль.
    Возвращает путь файла или None при полной неудаче."""
    body = []
    dlg = cfg.get(u"dialog", {})
    body.append(u"# format_st.cfg — настройки Format ST Code (CODESYS), версия %s." % VERSION)
    body.append(u"# Секция [engine] — настройки движка; редактируются и в окне")
    body.append(u"# настроек FormatST (кнопка «Настройки…»), ключи те же.")
    body.append(u"# Файл перезаписывается скриптом при каждом «Форматировать» и")
    body.append(u"# при закрытии диалога, поэтому свои правки вносите, пока CODESYS")
    body.append(u"# закрыт, — либо они будут затёрты.")
    body.append(u"# Логические значения: true/false (1/0, yes/no тоже понимаются).")
    body.append(u"")
    body.append(u"[engine]")
    body.append(u"# полная секция [engine] пишется окном настроек (settings_dialog.py);")
    body.append(u"# здесь приведены значения, действующие при этом запуске:")
    for key in sorted(cfg.get(u"engine", {}).keys()):
        body.append(u"%s = %s" % (key, cfg[u"engine"][key]))
    body.append(u"")
    body.append(u"[dialog]")
    body.append(u"# --- дальше служебные настройки диалога, обычно менять не нужно ---")
    body.append(u"category = %s  # последняя категория фильтра (0 = Все, 1 = POU, 2 = объявления)" % dlg.get(u"category", 0))
    # история поиска: search1 — самый свежий запрос
    hist = dlg.get(u"search_hist") or []
    for i in range(10):
        q = hist[i] if i < len(hist) else u""
        line = u"search%d = %s" % (i + 1, q)
        if i == 0:
            line += u"  # история поиска: search1 — самый свежий запрос, search10 — самый старый"
        body.append(line)
    body.append(u"selected = %s  # последний выбранный объект (в фокусе при следующем запуске)" % dlg.get(u"selected", u""))
    body.append(u"left = %s  # окно диалога: X" % dlg.get(u"left", -1))
    body.append(u"top = %s  # окно диалога: Y" % dlg.get(u"top", -1))
    body.append(u"width = %s  # окно диалога: ширина" % dlg.get(u"width", 560))
    body.append(u"height = %s  # окно диалога: высота" % dlg.get(u"height", 395))
    text = u"\r\n".join(body) + u"\r\n"
    for path in _config_paths():
        try:
            d = os.path.dirname(path)
            if d and not os.path.isdir(d):
                os.makedirs(d)
            f = io.open(path, u"w", encoding=u"utf-8")
            try:
                f.write(text)
            finally:
                f.close()
            return path
        except Exception:
            continue
    return None



# Загружаем cfg: секция [dialog] нужна диалогу; [engine] применяется ниже
# к SETTINGS (плюс make_backup / max_trace_lines этого скрипта).
CFG = load_config()


# Категории фильтра списка
CAT_ALL = u"Все"
CAT_POU = u"POU (есть реализация)"
CAT_DECL = u"Только объявления (GVL, DUT...)"

# ----------------------------------------------------------------------------

_echo(u"--- format_active: скрипт запущен ---")

# --- ЗАГРУЗКА ДВИЖКА (stfmt.py, v1.3) ---------------------------------------
# Движок v1.3 — модуль stfmt: ANTLR4-парсер (грамматика IEC 61131-3,
# диалект CODESYS) + объект настроек STSettings. Все настройки движка
# живут в объекте SETTINGS (stfmt.STSettings), читаются из секции [engine]
# format_st.cfg через settings_dialog.apply_cfg.
# DLL парсера (STParserNet.dll, Antlr4.Runtime.Standard.dll) должны лежать
# рядом со stfmt.py — движок сам добавляет свой каталог в sys.path.

SETTINGS = stfmt.STSettings()   # дефолты = STweep 4.3.1
try:
    _sd.apply_cfg(SETTINGS, CFG.get(u"engine", {}))
    _echo(u"Движок stfmt загружен; настройки [engine] применены (%d ключей)."
          % len(CFG.get(u"engine", {})))
except Exception:
    _echo(u"ОШИБКА применения настроек [engine] (работаю на дефолтах):")
    traceback.print_exc()

# Настройки самого скрипта (тоже редактируются в [engine])
_eng_cfg = CFG.get(u"engine", {})
MAKE_BACKUP = _cfg_bool(_eng_cfg.get(u"make_backup"), True)
MAX_TRACE_LINES = _cfg_int(_eng_cfg.get(u"max_trace_lines"), 200)


# --- ДОСТУП К ПРОЕКТУ -------------------------------------------------------

def iter_textual_objects(project):
    """Все объекты дерева проекта, редактируемые текстом (POU, ФБ, GVL, DUT).

    Scripting API: у ScriptTextualObject есть флаги has_textual_declaration /
    has_textual_implementation и свойства textual_declaration / textual_implementation
    (объекты ScriptTextDocument с .text и .replace(new_text)).

    get_children(True) — рекурсивный обход дерева (устройства -> приложения ->
    POU и т.д.). Ошибки на отдельных объектах глушим: дерево содержит и
    неграфические узлы (задачи, связи...), им атрибутов может не быть.
    """
    result = []
    try:
        children = project.get_children(True)          # рекурсивно
    except TypeError:
        children = project.get_children(recursive=True)  # другая сигнатура
    for obj in children:
        try:
            if getattr(obj, "has_textual_declaration", False) or \
               getattr(obj, "has_textual_implementation", False):
                result.append(obj)
        except Exception:
            pass
    return result


def obj_path(obj):
    """Полный путь объекта в дереве проекта: 'Device/Application/PLC_PRG'.

    Строится подъёмом по свойству ScriptObject.parent до корня. Нужен,
    чтобы было понятно, ГДЕ в проекте лежит объект из списка.
    При проблемах возвращает пустую строку — путь не критичен.
    """
    parts = []
    try:
        cur = obj
        for _ in range(32):  # защита от зацикливания
            cur = cur.parent
            if cur is None:
                break
            try:
                if getattr(cur, "is_root", False):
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


# --- ДИАЛОГ ВЫБОРА ----------------------------------------------------------

def ask_pou_name(project, entries):
    """Диалог-сессия: выбор объектов и форматирование БЕЗ закрытия окна.

    project — объект проекта; использует ТОЛЬКО основной поток
    (_pump_session) — API проекта из диалогового потока не трогаем.
    entries — список словарей {"name", "path", "impl"} по всем текстовым
    объектам проекта (impl=True — есть реализация: POU/метод/экшен;
    False — только объявления: GVL, DUT...).

    В диалоге:
      - ComboBox категорий: Все / POU / Только объявления;
      - поле поиска: живой фильтр по подстроке имени или пути;
      - основной список: «имя   [путь/в/дереве]» — по пути видно, где объект;
      - поле «Журнал»: строки, которые main() печатает, пока окно открыто;
      - кнопка «Форматировать» (Enter): ставит запрос на прогон; окно
        остаётся ОТКРЫТЫМ, прогон стартует сразу, его делает основной
        поток (_pump_session); на время прогона кнопка заблокирована,
        прогресс — в «Журнале»;
      - «Закрыть»/Esc/X — выход из сессии (если прогон в работе — сначала
        дождётся его завершения, окно закроется в любом случае).

    Механика: окно живёт в ОТДЕЛЬНОМ STA-потоке (WinForms из MTA не
    работает) и является НЕМОДАЛЬНЫМ: Show() + цикл сообщений
    (Application.DoEvents) на диалоговом потоке. Модальное ShowDialog()
    без владельца блокировало активное окно IDE, и синхронные API-вызовы
    CODESYS ждали разблокировки (пока окно не закроют) — поэтому с v1.15.0
    окно немодальное, IDE не блокируется, API отвечает и прогон идёт с
    открытым окном. Форматирование делает ТОЛЬКО ОСНОВНОЙ поток
    (_pump_session): прогон отдельным рабочим потоком (v1.12.0–v1.13.1)
    зависал навсегда, а при закрытии окна CODESYS ждал рабочий поток и
    вешался намертво. Связь
    потоков — словарь session (общее состояние под Monitor) +
    ManualResetEvent. Всё тело диалогового потока обёрнуто в try/except
    — необработанное исключение в потоке .NET убивает процесс CODESYS
    целиком.

    Возвращает:
      (u"__RESTORE__", путь) — выбран файл резервной копии (восстановление
                               делает main() после закрытия окна);
      (u"done", None)        — сессия прошла: форматирование уже выполнено
                               в её ходе;
      None                   — окно не удалось создать / упало.
    """
    global _UI_SESSION
    box_holder = []    # сюда поток положит результат
    error_holder = []  # сюда — текст ошибки, если диалог упал
    try:
        import clr
        clr.AddReference("System.Windows.Forms")
        from System.Windows.Forms import (Form, Label, ComboBox, Button,
                                          ListBox, FormBorderStyle,
                                          FormStartPosition, CheckBox,
                                          DialogResult, ComboBoxStyle,
                                          TextBox, ScrollBars,
                                          AnchorStyles, Timer, MenuStrip,
                                          ToolStripMenuItem,
                                          MessageBox, MessageBoxButtons,
                                          MessageBoxIcon, OpenFileDialog,
                                          Application)
        # System.Drawing (Size, Font) — отдельная сборка: в IronPython
        # без AddReference импортировать её нельзя («No module named
        # Drawing»). Без неё окно всё равно должно открываться —
        # MinimumSize и шрифт журнала просто останутся стандартными.
        try:
            clr.AddReference("System.Drawing")
            from System.Drawing import Font as _DFont, Size as _DSize
        except Exception:
            _DFont = _DSize = None
        from System import Object
        import System.Threading as thr

        # --- сессия: общее состояние диалогового и основного потоков ---
        # lock    — токен Monitor (единственный мьютекс сессии);
        # request — имя объекта для прогона (u"" = «<весь проект>»);
        # state   — "idle" | "formatting" (идёт прогон);
        # done    — прогон завершён (ставит основной поток);
        # closed  — окно закрыто;
        # ui_log  — строки для поля «Журнал»: пишет _echo (основной поток),
        #           выкачивает таймер диалога;
        # confirm_first — предупреждение об изменении форматирования
        #           показываем один раз за сессию.
        lock_token = Object()
        session = {
            u"lock": lock_token,
            u"monitor": thr.Monitor,
            u"request": None,
            u"state": u"idle",
            u"done": False,
            u"closed": False,
            u"ui_log": [],
            u"confirm_first": True,
        }
        req_evt = thr.ManualResetEvent(False)   # «отформатируй request»
        _UI_SESSION = session                    # _echo -> поле «Журнал»

        def refresh(display, cat, search, case_sensitive):
            """Перезаполняет список по фильтрам категории и поиска."""
            display.Items.Clear()
            if cat == CAT_POU:
                pool = [e for e in entries if e["impl"]]
            elif cat == CAT_DECL:
                pool = [e for e in entries if not e["impl"]]
            else:
                pool = list(entries)
            s = search.strip()
            # «<весь проект>» участвует в поиске: запросы «весь», «проект»,
            # «<» покажут этот пункт
            items = [ALL_ITEM]
            for e in sorted(pool, key=lambda x: x["name"].lower()):
                item = e["name"] if not e["path"] else \
                       u"%s   [%s]" % (e["name"], e["path"])
                items.append(item)
            if s:
                # Поиск по словам по ПОЛНОМУ тексту пункта (включая скобки
                # и путь). Пробелы в запросе — разделители слов, несколько
                # пробелов подряд считаются одним. Фраза в кавычках ("..."
                # или '...') ищется как ТОЧНАЯ подстрока, включая пробелы —
                # как в поисковых системах. Пункт подходит, если выполняется
                # условие для каждого элемента запроса. Галка
                # «Регистрозависимый» отключает приведение к нижнему регистру.
                tokens = _tokenize_query(s, case_sensitive)
                if case_sensitive:
                    items = [it for it in items
                             if all(t in it for t in tokens)]
                else:
                    items = [it for it in items
                             if all(t in it.lower() for t in tokens)]
            if not items:
                items = [u"(ничего не найдено)"]
            for it in items:
                display.Items.Add(it)

        def _tokenize_query(q, case_sensitive=False):
            """Режет запрос на элементы поиска.

            Вне кавычек: слова по пробелам (несколько пробелов подряд = один).
            В кавычках ("..." или '...'): фраза целиком, с пробелами, как
            точная подстрока. Незакрытая кавычка действует до конца запроса.
            Возвращает список элементов; в нижнем регистре, если не задан
            регистрозависимый поиск.
            """
            tokens = []
            cur = u""
            quote = None
            for ch in q:
                if quote:
                    if ch == quote:
                        # кавычка закрылась — фраза готова (даже пустая
                        # фраза отбрасывается, искать пустоту бессмысленно)
                        if cur:
                            tokens.append(cur)
                        cur = u""
                        quote = None
                    else:
                        cur += ch
                elif ch in u"\"'":
                    if cur:
                        tokens.append(cur)
                        cur = u""
                    quote = ch
                elif ch in u" \t":
                    if cur:
                        tokens.append(cur)
                        cur = u""
                else:
                    cur += ch
            if cur:
                tokens.append(cur)
            if case_sensitive:
                return tokens
            return [t.lower() for t in tokens]

        def name_from_item(item):
            """Из пункта списка 'имя   [путь]' возвращает имя."""
            idx = item.find(u"   [")
            return item if idx < 0 else item[:idx]

        def run():
            try:
                cfg_dlg = CFG.get(u"dialog", {})
                form = Form()
                form.Text = u"Форматирование ST-кода v%s" % VERSION
                form.Width = _cfg_int(cfg_dlg.get(u"width"), 640)
                form.Height = _cfg_int(cfg_dlg.get(u"height"), 430)
                if _cfg_int(cfg_dlg.get(u"left"), -99999) != -99999:
                    form.StartPosition = FormStartPosition.Manual
                    form.Left = _cfg_int(cfg_dlg.get(u"left"), 100)
                    form.Top = _cfg_int(cfg_dlg.get(u"top"), 100)
                # Окно РАСШИРЯЕТСЯ ЗА УГОЛ (Sizable): меню сверху (Dock),
                # список и журнал растягиваются (Anchor), нижние кнопки
                # прижаты к НИЗУ окна (Anchor Bottom) и двигаются вместе
                # с ним; журнал растёт/сжимается между подписью «Журнал»
                # и этими кнопками. MinimumSize — чтобы не схлопнуться.
                form.FormBorderStyle = FormBorderStyle.Sizable
                form.StartPosition = FormStartPosition.CenterScreen
                form.TopMost = True          # поверх окна CODESYS
                form.MaximizeBox = False
                form.MinimizeBox = False
                if _DSize is not None:
                    form.MinimumSize = _DSize(600, 430)

                # Фактический размер клиента (с учётом MinimumSize и cfg)
                # — от него раскладываются нижняя панель (у самой нижней
                # границы окна, зазор 8px) и высота журнала (до панели;
                # минимум 3 строки). При изменении размера окна кнопки
                # и журнал двигаются/растут по Anchor.
                _cl_w = form.ClientSize.Width
                _cl_h = form.ClientSize.Height
                _bot_y = _cl_h - 8 - 28          # верх кнопок
                _log_h = _bot_y - 6 - 244        # высота журнала
                if _log_h < 52:                  # минимум 3 строки
                    _log_h = 52

                # Верхнее меню: «Настройки…» — окно настроек движка.
                menu = MenuStrip()
                item_settings = ToolStripMenuItem(Text=u"Настройки…")
                menu.Items.Add(item_settings)

                # Подсказка
                lbl = Label(Text=u"Выберите объект для форматирования:")
                lbl.SetBounds(10, 30, 400, 20)

                # Подписи над фильтрами
                lbl_cat = Label(Text=u"Категория:")
                lbl_cat.SetBounds(10, 54, 250, 16)
                lbl_search = Label(Text=u"Поиск:")
                lbl_search.SetBounds(270, 54, 120, 16)
                # Галка регистрозависимого поиска — напротив подписи «Поиск»
                chk_case = CheckBox(Text=u"Регистрозависимый")
                chk_case.SetBounds(395, 52, 150, 20)
                chk_case.Checked = _cfg_bool(cfg_dlg.get(u"search_case"), False)

                # Фильтр по категории (только выбор из готового списка)
                cat = ComboBox()
                cat.DropDownStyle = ComboBoxStyle.DropDownList
                for c in (CAT_ALL, CAT_POU, CAT_DECL):
                    cat.Items.Add(c)
                cat.SelectedIndex = 0
                cat.SetBounds(10, 72, 250, 23)
                cat.Anchor = AnchorStyles.Top | AnchorStyles.Left

                # Поле поиска: живой фильтр по подстроке имени или пути.
                # При запуске поле ПУСТОЕ; нажатие стрелки вниз показывает
                # историю последних запросов (из format_st.cfg, search1..N).
                search = ComboBox()
                search.DropDownStyle = ComboBoxStyle.DropDown
                search.SetBounds(270, 72, 270, 23)
                search.Anchor = (AnchorStyles.Top | AnchorStyles.Left
                                 | AnchorStyles.Right)
                _search_hist = []
                for _i in range(1, 11):
                    _q = cfg_dlg.get(u"search%d" % _i, u"")
                    if _q:
                        _search_hist.append(_q)
                if not _search_hist and cfg_dlg.get(u"search", u""):
                    # миграция старого формата cfg (одиночный ключ search)
                    _search_hist.append(cfg_dlg[u"search"])
                for _q in _search_hist:
                    search.Items.Add(_q)

                # Основной список объектов — ListBox, всегда развёрнут:
                # видны ВСЕ совпадения, а не только выбранный пункт
                display = ListBox()
                display.SetBounds(10, 100, _cl_w - 20, 120)
                display.Anchor = (AnchorStyles.Top | AnchorStyles.Left
                                  | AnchorStyles.Right)

                # Журнал: отчёт каждого запуска «Форматировать». Общий,
                # не чистится; строки пишет основной поток через _echo.
                lbl_log = Label(Text=u"Журнал:")
                lbl_log.SetBounds(10, 226, 200, 16)
                logbox = TextBox(Multiline=True, ReadOnly=True,
                                 ScrollBars=ScrollBars.Vertical,
                                 WordWrap=False)
                logbox.SetBounds(10, 244, _cl_w - 20, _log_h)
                logbox.Anchor = (AnchorStyles.Top | AnchorStyles.Bottom
                                 | AnchorStyles.Left | AnchorStyles.Right)
                # моноширинный шрифт: Hack -> Consolas -> Courier New
                # -> GenericMonospace (такой же, как в окне настроек)
                _mfont = _sd.mono_font(8.5) if _DFont is not None else None
                if _mfont is not None:
                    logbox.Font = _mfont

                # Нижняя панель (Anchor Bottom — прижата к нижней границе
                # окна и двигается вместе с ней):
                # [Дир. сохранений][Дир. скрипта][Восстановить…]
                #                              [Форматировать][Закрыть]
                btn_format = Button(Text=u"Форматировать")
                btn_format.SetBounds(_cl_w - 206, _bot_y, 100, 28)
                btn_format.Anchor = AnchorStyles.Bottom | AnchorStyles.Right
                cancel = Button(Text=u"Закрыть", DialogResult=DialogResult.Cancel)
                cancel.SetBounds(_cl_w - 98, _bot_y, 90, 28)
                cancel.Anchor = AnchorStyles.Bottom | AnchorStyles.Right

                # «Закрыть» (кнопка): в НЕМОДАЛЬНОМ окне
                # Button.DialogResult сам по себе ничего не закрывает
                # (работал только при ShowDialog), поэтому явный
                # обработчик; Esc работает и без него (form.CancelButton).
                def _on_close(sender, e):
                    form.Close()
                cancel.Click += _on_close

                # «Директория сохранений»: каталог, где лежат format_st.cfg,
                # резервные копии _preformat_*.st и лог (каталог настроек).
                def _open_saves_dir(sender, e):
                    try:
                        from System.Diagnostics import Process
                        d = _config_dir()
                        if os.path.isdir(d):
                            Process.Start(u"explorer.exe", d)
                        else:
                            MessageBox.Show(form,
                                u"Каталог сохранений не найден:\n%s" % d)
                    except Exception:
                        traceback.print_exc()

                btn_saves = Button(Text=u"Директория сохранений")
                btn_saves.SetBounds(10, _bot_y, 130, 28)
                btn_saves.Anchor = AnchorStyles.Bottom | AnchorStyles.Left
                btn_saves.Click += _open_saves_dir

                # «Директория скрипта»: каталог установки (…\CODESYS\
                # Script Commands или ScriptDir) — сами файлы программы.
                def _open_script_dir(sender, e):
                    try:
                        from System.Diagnostics import Process
                        Process.Start(u"explorer.exe",
                                      os.path.dirname(os.path.abspath(__file__)))
                    except Exception:
                        traceback.print_exc()

                btn_script = Button(Text=u"Директория скрипта")
                btn_script.SetBounds(145, _bot_y, 130, 28)
                btn_script.Anchor = AnchorStyles.Bottom | AnchorStyles.Left
                btn_script.Click += _open_script_dir

                # Кнопка восстановления исходного форматирования из
                # резервной копии _preformat_*.st (каталог настроек).
                restore_holder = []  # путь выбранного файла бэкапа

                def _on_restore(sender, e):
                    """Выбор файла резервной копии и закрытие диалога:
                   восстановление выполняется в основном потоке скрипта
                   (API проекта из диалогового потока не трогаем)."""
                    try:
                        dlg = OpenFileDialog()
                        dlg.Title = u"Восстановление из резервной копии"
                        dlg.Filter = (u"Резервные копии (_preformat_*.st)"
                                      u"|_preformat_*.st|Все файлы (*.st)|*.st")
                        try:
                            dlg.InitialDirectory = _config_dir()
                        except Exception:
                            pass
                        if dlg.ShowDialog(form) == DialogResult.OK:
                            restore_holder.append(unicode(dlg.FileName))
                            form.Close()
                    except Exception:
                        traceback.print_exc()

                btn_restore = Button(Text=u"Восстановить…")
                btn_restore.SetBounds(280, _bot_y, 95, 28)
                btn_restore.Anchor = AnchorStyles.Bottom | AnchorStyles.Left
                btn_restore.Click += _on_restore

                # Кнопка окна настроек движка (settings_dialog): отступ,
                # переносы, пустые строки, регистр ключевых слов, выравнивание
                # в столбики, столбик аргументов и т.д.
                def _on_settings(sender, e):
                    """Открывает окно настроек FormatST. После OK настройки
                    сохраняются в [engine] format_st.cfg и сразу применяются
                    к текущему запуску (SETTINGS)."""
                    try:
                        res = _sd.run_dialog()
                        if res and res[0] is not None:
                            # перечитываем [engine] из cfg и применяем
                            cfg2 = load_config()
                            CFG[u"engine"] = cfg2.get(u"engine", {})
                            _sd.apply_cfg(SETTINGS, CFG[u"engine"])
                            _echo(u"Настройки движка обновлены "
                                  u"(%d ключей в [engine])."
                                  % len(CFG[u"engine"]))
                    except Exception:
                        traceback.print_exc()
                        _echo(u"Окно настроек: ошибка (см. вывод скрипта)")

                item_settings.Click += _on_settings

                # «Форматировать»: ставит запрос на прогон; прогон делает
                # основной поток (_pump_session) СРАЗУ, окно НЕ закрывается
                # (немодальное — IDE не блокируется, API CODESYS отвечает).
                # На время прогона кнопка заблокирована, прогресс виден в
                # «Журнале» окна. Предупреждение об изменении исходного
                # форматирования — один раз за сессию (резервная копия
                # _preformat_*.st пишется автоматически до каждой замены).
                def _on_format(sender, e):
                    try:
                        if display.SelectedItem is None:
                            MessageBox.Show(
                                form,
                                u"Сначала выберите объект в списке "
                                u"(или «%s»).")
                            return
                        item = unicode(display.SelectedItem)
                        if item.startswith(u"(ничего не найдено"):
                            return
                        if session[u"state"] == u"formatting":
                            return
                        if session[u"confirm_first"]:
                            answer = MessageBox.Show(
                                form,
                                u"Исходное форматирование будет изменено.\n\n"
                                u"Резервная копия исходных текстов пишется "
                                u"в _preformat_*.st (каталог открывается "
                                u"кнопкой «Директория сохранений»);\n"
                                u"изменения скрипта НЕ откатываются Ctrl+Z.\n\n"
                                u"Продолжить?",
                                u"Форматирование ST-кода",
                                MessageBoxButtons.YesNo,
                                MessageBoxIcon.Warning)
                            if answer != DialogResult.Yes:
                                return
                            session[u"confirm_first"] = False
                        name = u"" if item == ALL_ITEM \
                            else name_from_item(item)
                        _echo(u"Форматирование: %s — прогон начат, "
                              u"окно остаётся открытым."
                              % (name or u"<весь проект>"))
                        thr.Monitor.Enter(lock_token)
                        try:
                            session[u"state"] = u"formatting"
                            session[u"request"] = name
                        finally:
                            thr.Monitor.Exit(lock_token)
                        req_evt.Set()
                        btn_format.Enabled = False
                        btn_format.Text = u"Форматируется…"
                    except Exception:
                        traceback.print_exc()
                btn_format.Click += _on_format

                # Таймер «Журнала» (250 мс): выкачивает строки из сессии
                # (их пишет основной поток через _echo) и подхватывает
                # завершение прогона — кнопка снова «Форматировать».
                _timer = Timer()
                _timer.Interval = 250

                def _timer_tick(sender, args):
                    try:
                        thr.Monitor.Enter(lock_token)
                        try:
                            lines = session[u"ui_log"][:]
                            del session[u"ui_log"][:]
                            finished = (session[u"state"] == u"formatting"
                                        and session[u"done"])
                        finally:
                            thr.Monitor.Exit(lock_token)
                        if lines:
                            logbox.AppendText(u"\r\n".join(lines) + u"\r\n")
                            logbox.SelectionStart = logbox.TextLength
                            logbox.ScrollToCaret()
                        if finished:
                            thr.Monitor.Enter(lock_token)
                            try:
                                session[u"state"] = u"idle"
                            finally:
                                thr.Monitor.Exit(lock_token)
                            btn_format.Enabled = True
                            btn_format.Text = u"Форматировать"
                    except Exception:
                        traceback.print_exc()

                _timer.Tick += _timer_tick

                for c in (cat, search, display, btn_format, cancel):
                    form.Controls.Add(c)
                form.Controls.Add(lbl)
                form.Controls.Add(lbl_cat)
                form.Controls.Add(lbl_search)
                form.Controls.Add(chk_case)
                form.Controls.Add(lbl_log)
                form.Controls.Add(logbox)
                form.Controls.Add(btn_saves)
                form.Controls.Add(btn_script)
                form.Controls.Add(btn_restore)
                form.Controls.Add(menu)
                form.MainMenuStrip = menu
                form.AcceptButton = btn_format   # Enter = Форматировать
                form.CancelButton = cancel       # Esc = Закрыть

                refresh(display, CAT_ALL, u"", chk_case.Checked)
                # по умолчанию подсвечен «<весь проект>»
                if display.Items.Count > 0:
                    display.SelectedIndex = 0

                # Восстановление последнего состояния из cfg: категория,
                # поиск и выбранный пункт (фокус) — до показа окна
                try:
                    cat_idx = _cfg_int(cfg_dlg.get(u"category"), 0)
                    if 0 <= cat_idx < cat.Items.Count:
                        cat.SelectedIndex = cat_idx
                    # поле поиска при запуске пустое — история в выпадающем списке
                    sel_name = cfg_dlg.get(u"selected", u"") or u""
                    if sel_name:
                        for idx in range(display.Items.Count):
                            if name_from_item(unicode(display.Items[idx])) == sel_name:
                                display.SelectedIndex = idx
                                break
                except Exception:
                    pass

                # Живая фильтрация при изменении категории или текста поиска
                def on_filter_changed(sender, args):
                    refresh(display, unicode(cat.SelectedItem),
                            unicode(search.Text), chk_case.Checked)
                    if display.Items.Count > 0:
                        display.SelectedIndex = 0
                cat.SelectedIndexChanged += on_filter_changed
                search.TextChanged += on_filter_changed
                chk_case.CheckedChanged += on_filter_changed

                if SCREENSHOT_PATH:
                    # Скриншот окна (README): отрисовать в PNG без показа,
                    # закрыть сессию, показать окно не нужно.
                    _sd.save_window_screenshot(form, SCREENSHOT_PATH)
                    thr.Monitor.Enter(lock_token)
                    try:
                        session[u"closed"] = True
                    finally:
                        thr.Monitor.Exit(lock_token)
                    return

                # Состояние диалога — снапшот на FormClosing (form
                # DISPOSE-ится в Close(), читать контролы после закрытия
                # нельзя).
                _snap = {}

                def _on_form_closing(sender, e):
                    try:
                        _sel = u""
                        if display.SelectedItem is not None:
                            item = unicode(display.SelectedItem)
                            if item == ALL_ITEM:
                                _sel = ALL_ITEM
                            elif not item.startswith(u"(ничего не найдено"):
                                _sel = name_from_item(item)
                        # история поиска: текущий запрос — наверх, без дублей
                        _cur = unicode(search.Text).strip()
                        _nh = [_cur] if _cur else []
                        for _q in _search_hist:
                            if _q.lower() != _cur.lower() and _q not in _nh:
                                _nh.append(_q)
                        _snap["category"] = cat.SelectedIndex
                        _snap["search_case"] = chk_case.Checked
                        _snap["search_hist"] = _nh[:10]
                        _snap["selected"] = _sel
                        _snap["left"] = form.Left
                        _snap["top"] = form.Top
                        _snap["width"] = form.Width
                        _snap["height"] = form.Height
                    except Exception:
                        pass
                form.FormClosing += _on_form_closing

                _timer.Start()
                form.Activate()
                # Окно НЕМОДАЛЬНОЕ: Show + цикл сообщений на диалоговом
                # потоке. IDE не блокируется (модальный ShowDialog без
                # владельца блокировал активное окно IDE, и синхронные
                # API-вызовы CODESYS ждали его разблокировки — см.
                # docstring ask_pou_name), поэтому прогон «Форматировать»
                # идёт с ОТКРЫТЫМ окном: его делает основной поток
                # (_pump_session), а это окно живёт и показывает журнал.
                form.Show()
                # Цикл сообщений. ОЖИДАНИЕ — НЕ Thread.Sleep: на STA-потоке
                # .NET/IronPython ругается RuntimeWarning («doesn't pump
                # messages»), ManualResetEvent.WaitOne делает то же самое
                # без предупреждения (проверено тестом в IronPython).
                _idle_evt = thr.ManualResetEvent(False)
                while not form.IsDisposed:
                    Application.DoEvents()
                    _idle_evt.WaitOne(100)
                # --- состояние диалога в cfg (из снапшота FormClosing) ---
                if _snap:
                    try:
                        save_config({
                            u"engine": CFG.get(u"engine", {}),
                            u"dialog": {
                                u"category": _snap["category"],
                                u"search_case": _snap["search_case"],
                                u"search_hist": _snap["search_hist"],
                                u"selected": _snap["selected"],
                                u"left": _snap["left"], u"top": _snap["top"],
                                u"width": _snap["width"],
                                u"height": _snap["height"],
                            },
                        })
                    except Exception:
                        pass
                # сигнал основному потоку: окно закрыто, можно завершать
                thr.Monitor.Enter(lock_token)
                try:
                    session[u"closed"] = True
                finally:
                    thr.Monitor.Exit(lock_token)
                if restore_holder:
                    # выбран файл бэкапа — основной поток восстановит проект
                    box_holder.append(u"__RESTORE__")
                    box_holder.append(restore_holder[0])
                else:
                    box_holder.append(u"done")   # сессия прошла
                return

            except Exception as e:
                # исключение НЕ должно выйти из потока — иначе упадёт CODESYS
                error_holder.append(u"%s: %s" % (type(e).__name__, e))
                # основной поток не должен ждать закрытия вечно
                thr.Monitor.Enter(lock_token)
                try:
                    session[u"closed"] = True
                finally:
                    thr.Monitor.Exit(lock_token)

        t = thr.Thread(thr.ThreadStart(run))
        t.SetApartmentState(thr.ApartmentState.STA)  # обязательно для ShowDialog
        t.Start()
        # Основной поток — цикл сессии: выполняет прогоны по запросам окна,
        # которое при этом остаётся открытым.
        _pump_session(project, entries, session, req_evt)
        t.Join()  # ждём закрытия окна
        _UI_SESSION = None
        if error_holder:
            _echo(u"Диалог: ошибка (%s)." % error_holder[0])
            return None
        if box_holder:
            if box_holder[0] == u"__RESTORE__":
                return (u"__RESTORE__", box_holder[1])
            return (u"done", None)
        return None
    except Exception as e:
        _echo(u"Диалог недоступен (%s)." % e)
        return None


def _pump_session(project, entries, session, req_evt):
    """Основной поток: цикл сессии, пока окно открыто.

    Прогины «Форматировать» делает ТОЛЬКО этот поток: запрос из окна
    (session["request"]) выполняется здесь СРАЗУ — окно немодальное
    (Show + pump), IDE не блокируется, и API CODESYS отвечает даже с
    открытым окном (см. «Механика» в docstring ask_pou_name). Ждёт по
    событию req_evt (тайм-аут 200 мс — чтобы успеть увидеть закрытие
    окна); выход из цикла — только по закрытию окна.
    """
    monitor = session[u"monitor"]
    while True:
        signaled = req_evt.WaitOne(200)
        if signaled:
            req_evt.Reset()
        monitor.Enter(session[u"lock"])
        try:
            req = session[u"request"]
            if req is not None:
                session[u"request"] = None
            closed = session[u"closed"]
        finally:
            monitor.Exit(session[u"lock"])
        if req is not None:
            _do_format_request(project, entries, req)
            monitor.Enter(session[u"lock"])
            try:
                session[u"done"] = True
            finally:
                monitor.Exit(session[u"lock"])
        if closed:
            break


def _do_format_request(project, entries, name):
    """Один прогон форматирования по запросу из окна.

    name == u"" — «<весь проект>». Все строки идут через _echo — они
    попадают и в Messages/лог-файл, и (пока окно открыто) в поле
    «Журнал» окна. Выполняется в основном потоке (_pump_session)
    с открытым окном.
    """
    _echo(u"Исправление ошибок кодировки: %s" %
          (u"включено" if SETTINGS.fix_encoding else u"выключено"))
    _echo(u"Максимум пустых строк подряд: %d" % SETTINGS.max_blank_lines)
    if name == u"":
        _echo(u"Форматирую весь проект.")
        total, done = format_all(project)
        _echo(u"--- Готово: объектов %d, отформатировано %d ---"
              % (total, done))
        if done:
            _echo(u"Резервная копия исходных текстов: %s"
                  % _backup_file_path(project))
    else:
        _echo(u"Выбран объект: %s" % name)
        # где объект лежит в дереве — чтобы его можно было найти в проекте
        for e in entries:
            if e[u"name"] == name and e[u"path"]:
                _echo(u"Расположение: %s" % e[u"path"])
                break
        format_one(project, name)
        _echo(u"--- Готово ---")


# --- ФОРМАТИРОВАНИЕ И ТРАССИРОВКА ------------------------------------------

# Сюда попадают имена объектов, реально изменённых при этом запуске
# (каждое имя один раз); печатается в итоговом списке в конце.
FORMATTED_OBJECTS = []


def _note_formatted(obj_name):
    if obj_name not in FORMATTED_OBJECTS:
        FORMATTED_OBJECTS.append(obj_name)


def _print_formatted_list():
    """Итоговый список отформатированных объектов (после всего отчёта)."""
    if FORMATTED_OBJECTS:
        _echo(u"Отформатированные объекты (%d):" % len(FORMATTED_OBJECTS))
        for name in FORMATTED_OBJECTS:
            _echo(u"  - %s" % name)


# --- РЕЗЕРВНАЯ КОПИЯ ИСХОДНЫХ ТЕКСТОВ ---------------------------------------

# Каталог проекта узнаётся при первой записи; метка времени — на весь запуск
BACKUP_STAMP = datetime.datetime.now().strftime(u"%Y%m%d_%H%M%S")

# Файл, куда при форматировании дописываются секции, которые движок НЕ
# смог отформатировать (ошибка разбора/исключение): заголовок с описанием
# ошибок и полный исходный текст. Лежит рядом с резервной копией
# (_preformat_*.st), один на запуск форматтера.
_NOTFMT_NAME = u"_notformatted_%s.txt" % BACKUP_STAMP


def _notformatted_file_path():
    return os.path.join(_config_dir(), _NOTFMT_NAME)


def _notformatted_append(obj, label, old_text, errors):
    """Дописывает неотформатированную секцию в _notformatted_<метка>.txt.

    errors — список строк-описаний («почему не отформатировано»).
    Ошибки записи глушим: диагностика не должна ломать форматирование.
    """
    try:
        with io.open(_notformatted_file_path(), u"a", encoding=u"utf-8",
                     newline=u"\n") as f:
            try:
                p = obj_path(obj)
            except Exception:
                p = u""
            f.write(u"// " + u"=" * 74 + u"\r\n")
            f.write(u"// Объект: %s   Секция: %s\r\n" % (obj.get_name(), label))
            if p:
                f.write(u"// Расположение: %s\r\n" % p)
            for err in errors:
                f.write(u"// Причина: %s\r\n" % err)
            f.write(u"// " + u"=" * 74 + u"\r\n")
            f.write(old_text)
            if not old_text.endswith(u"\n"):
                f.write(u"\r\n")
    except Exception as e:
        _echo(u"Не удалось записать файл неотформатированных секций: %s" % e)

_backup_dir = None       # каталог, куда пишется резервный файл


def _backup_file_path(project):
    """Путь резервного файла: <каталог настроек>/_preformat_<метка>.st.

    Каталог настроек — тот же, где лежит format_st.cfg и лог (см.
    _config_dir). Проект тут не используется, параметр оставлен для
    совместимости вызовов.
    """
    global _backup_dir
    if _backup_dir is None:
        _backup_dir = _config_dir()
    return os.path.join(_backup_dir, u"_preformat_%s.st" % BACKUP_STAMP)


def _backup_append(project, obj, label, old_text):
    """Дописывает исходный текст одной секции в резервный файл.

    Вызывается ПЕРЕД заменой: даже если скрипт упадёт посередине или
    проект будет сохранён с не понравившимся результатом, исходник
    останется в файле, и секцию можно вернуть копипастой.
    """
    if not MAKE_BACKUP:
        return
    try:
        path = _backup_file_path(project)
        # newline=u"\n" — запрет перекодировки \n -> \r\n текстовым режимом
        # (иначе каждая пара \r\n превращается в \r\r\n)
        with io.open(path, u"a", encoding=u"utf-8", newline=u"\n") as f:
            try:
                p = obj_path(obj)
            except Exception:
                p = u""
            f.write(u"// " + u"=" * 74 + u"\r\n")
            f.write(u"// Объект: %s   Секция: %s\r\n" % (obj.get_name(), label))
            if p:
                f.write(u"// Расположение: %s\r\n" % p)
            f.write(u"// " + u"=" * 74 + u"\r\n")
            f.write(old_text)
            if not old_text.endswith(u"\n"):
                f.write(u"\r\n")
    except Exception as e:
        _echo(u"Не удалось записать резервную копию: %s" % e)


def _parse_backup_file(path):
    """Разбирает файл резервных копий на секции.

    Возвращает список (имя_объекта, метка_секции, текст). Секции разделены
    строками '// ===='; заголовок '// Объект: N   Секция: L'.
    """
    sections = []
    cur = None
    # читаем байтами: старые файлы писались текстовым режимом и содержат
    # \r\r\n вместо \r\n — приводим всё к \n
    f = io.open(path, u"rb")
    try:
        data = f.read()
    finally:
        f.close()
    if isinstance(data, bytes):
        data = data.decode(u"utf-8-sig")
    data = data.replace(u"\r\r\n", u"\n").replace(u"\r\n", u"\n") \
               .replace(u"\r", u"\n")
    for line in data.split(u"\n"):
        if line.startswith(u"// ===="):
            if cur is not None and cur[2]:
                # второй разделитель (после тела) — секция закончилась;
                # первый (сразу после заголовка) — игнорируем
                sections.append(cur)
                cur = None
            continue
        if line.startswith(u"// Объект: "):
            rest = line[len(u"// Объект: "):]
            name, _, label = rest.partition(u"Секция:")
            cur = [name.strip(), label.strip(), []]
            continue
        if line.startswith(u"// Расположение:"):
            continue
        if cur is not None:
            cur[2].append(line)
    if cur is not None:
        sections.append(cur)
    out = []
    for name, label, body in sections:
        text = u"\r\n".join(body).strip(u"\r\n") + u"\r\n"
        out.append((name, label, text))
    return out


def restore_from_backup(project, path):
    """Восстанавливает исходные тексты секций из файла резервной копии.

    Перед каждой заменой ТЕКУЩИЙ текст секции дописывается в резервный
    файл запуска (_preformat_*.st) — восстановление само по себе
    обратимо. Возвращает число восстановленных секций.
    """
    try:
        sections = _parse_backup_file(path)
    except Exception as e:
        _echo(u"Не удалось прочитать файл '%s': %s" % (path, e))
        return 0
    if not sections:
        _echo(u"В файле '%s' не найдено секций (не похож на резервную "
              u"копию FormatST)." % path)
        return 0
    _echo(u"Восстановление из '%s': секций %d." % (path, len(sections)))
    restored = skipped = 0
    for name, label, text in sections:
        try:
            found = project.find(name, True)
        except Exception:
            found = None
        if not found:
            _echo(u"  Пропущен '%s' (%s): объект не найден в проекте."
                  % (name, label))
            skipped += 1
            continue
        obj = found[0]
        doc = None
        if u"реализ" in label and getattr(
                obj, u"has_textual_implementation", False):
            doc = obj.textual_implementation
        elif u"объявлен" in label and getattr(
                obj, u"has_textual_declaration", False):
            doc = obj.textual_declaration
        if doc is None:
            _echo(u"  Пропущен '%s' (%s): секция недоступна."
                  % (name, label))
            skipped += 1
            continue
        old = doc.text or u""
        if old.replace(u"\r\n", u"\n").strip() == \
                text.replace(u"\r\n", u"\n").strip():
            _echo(u"  '%s' (%s): уже совпадает с исходником." % (name, label))
            continue
        # страховка: текущий текст — в резервный файл (как при форматировании)
        _backup_append(project, obj, label, old)
        doc.replace(text)
        restored += 1
        _note_formatted(name)
        _echo(u"  '%s' (%s): восстановлено." % (name, label))
    _echo(u"Восстановлено секций: %d, пропущено: %d." % (restored, skipped))
    if restored:
        _echo(u"Текущие тексты перед заменой — в резервной копии: %s"
              % _backup_file_path(project))
    return restored


def _split_lines(text):
    """Разбиение текста на строки без учёта различий \\r\\n / \\n."""
    return text.replace(u"\r\n", u"\n").split(u"\n")


def _visible(s):
    """«Показ непечатаемых символов»: пробельные и управляющие символы
    заменяются видимыми кодами (как в редакторе):
        пробел -> ·   таб -> \\t   CR -> \\r   LF -> \\n
        U+00A0 -> \\u00a0   прочие управляющие -> \\xNN
    Обычный текст (включая кириллицу) не меняется."""
    out = []
    for ch in s:
        o = ord(ch)
        if ch == u" ":
            out.append(u"\u00b7")            # middle dot
        elif ch == u"\t":
            out.append(u"\\t")
        elif ch == u"\r":
            out.append(u"\\r")
        elif ch == u"\n":
            out.append(u"\\n")
        elif ch == u"\u00a0":
            out.append(u"\\u00a0")           # неразрывный пробел
        elif o < 32 or 0x7f <= o < 0xa0:
            out.append(u"\\x%02x" % o)
        else:
            out.append(ch)
    return u"".join(out)


def _trace_changes(old, new, header):
    """Построчная трассировка: что изменилось при форматировании.

    Печатает в Messages каждое отличие старого и нового текста:
        PLC_PRG, реализация [строка 12]:
            было : '·IF·x·THEN'
            стало: '····IF·x·THEN'
    Пробельные символы показываются кодами (_visible): сразу видно,
    где таб заменён пробелами, где лишние/концевые пробелы и сколько их.
    Номер строки — в новой нумерации. Ограничение MAX_TRACE_LINES —
    чтобы не заваливать Messages.
    """
    old_l = _split_lines(old)
    new_l = _split_lines(new)
    printed = 0
    for i in range(max(len(old_l), len(new_l))):
        o = old_l[i] if i < len(old_l) else u"<строка добавлена>"
        n = new_l[i] if i < len(new_l) else u"<строка удалена>"
        if o != n:
            if printed >= MAX_TRACE_LINES:
                _echo(u"  ... (трассировка обрезана: больше %d строк)" % MAX_TRACE_LINES)
                return
            _echo(u"  %s [строка %d] (· = пробел):" % (header, i + 1))
            _echo(u"    было : '%s'" % _visible(o))
            _echo(u"    стало: '%s'" % _visible(n))
            printed += 1


def _format_doc(doc, label, obj_name, project=None, obj=None):
    """Форматирует одну текстовую секцию (объявления или реализацию).

    doc — ScriptTextDocument: .text читает, .replace(new) записывает.
    Возвращает True, если текст изменился.
    """
    old = doc.text
    if not old or not old.strip():
        return False
    stfmt.clear_log()
    new, parse_errors = stfmt.format_text(old, settings=SETTINGS,
                                          src_name=obj_name,
                                          fix_encoding=SETTINGS.fix_encoding)
    # журнал движка (замены кодировки, отказы) — в Messages
    for line in stfmt.get_log():
        _echo(u"  [журнал] %s" % line)
    if parse_errors:
        # движок не смог разобрать код — секция остаётся без изменений
        for err in parse_errors:
            _echo(u"  %s, %s: НЕ отформатировано — %s" % (obj_name, label, err))
        # текст секции + причины — в файл неотформатированных секций
        try:
            _notformatted_append(obj, label, old, parse_errors)
        except Exception:
            pass
        return False
    if new == old:
        return False
    # Концевые переводы строки — косметика, CODESYS их сам отбрасывает:
    # если содержимое совпадает, замену не делаем (иначе повторный запуск
    # всегда рапортует «изменено»).
    if new.replace(u"\r\n", u"\n").strip(u"\n") == \
       old.replace(u"\r\n", u"\n").strip(u"\n"):
        return False
    if project is not None:
        _backup_append(project, obj, label, old)
    doc.replace(new)
    # Проект НЕ сохраняется — проверьте и сохраните вручную (Ctrl+S).
    _echo(u"%s, %s: отформатировано" % (obj_name, label))
    _note_formatted(obj_name)
    _trace_changes(old, new, u"%s, %s" % (obj_name, label))
    return True


def format_one(project, pou_name):
    """Форматирует один объект по имени. Возвращает True при изменениях."""
    found = project.find(pou_name, True)  # True — искать рекурсивно
    if not found:
        _echo(u"POU '%s' не найден в проекте." % pou_name)
        return False
    obj = found[0]
    if not (getattr(obj, "has_textual_declaration", False) or
            getattr(obj, "has_textual_implementation", False)):
        _echo(u"'%s' не имеет текстовых секций (графический язык?). Пропущен." % pou_name)
        return False
    changed = 0
    if obj.has_textual_declaration:
        if _format_doc(obj.textual_declaration, u"объявления", pou_name, project, obj):
            changed += 1
    if obj.has_textual_implementation:
        if _format_doc(obj.textual_implementation, u"реализация", pou_name, project, obj):
            changed += 1
    if changed == 0:
        _echo(u"'%s': отступы уже корректны." % pou_name)
    else:
        _echo(u"Отформатирован '%s' (изменено секций: %d)." % (pou_name, changed))
        _echo(u"Резервная копия исходных текстов: %s" % _backup_file_path(project))
    return True


def format_all(project):
    """Форматирует ВСЕ текстовые объекты проекта. Возвращает (найдено, изменено)."""
    objs = iter_textual_objects(project)
    _echo(u"Найдено текстовых объектов: %d" % len(objs))
    for o in objs:
        _echo(u"  - %s" % o.get_name())
    done = 0
    for obj in objs:
        name = obj.get_name()
        try:
            changed = 0
            if obj.has_textual_declaration:
                if _format_doc(obj.textual_declaration, u"объявления", name, project, obj):
                    changed += 1
            if obj.has_textual_implementation:
                if _format_doc(obj.textual_implementation, u"реализация", name, project, obj):
                    changed += 1
            if changed:
                done += 1
        except Exception as e:
            _echo(u"Пропущен '%s': %s" % (name, e))
            # Автогенерируемые объекты («Информация о проекте»: GetVersion,
            # GetCompany и т.п.) CODESYS менять не даёт — это не ошибка
            # форматтера, в файл неотформатированных не заносим.
            try:
                _emsg = unicode(e)
            except Exception:
                _emsg = u''
            if u'не может быть изменена' in _emsg:
                continue
            # исключение на объекте — тоже в файл неотформатированных
            try:
                for lbl, has in ((u"объявления",
                                  getattr(obj, "has_textual_declaration",
                                          False)),
                                 (u"реализация",
                                  getattr(obj, "has_textual_implementation",
                                          False))):
                    if not has:
                        continue
                    try:
                        txt = getattr(obj, "textual_" +
                                      (u"declaration" if lbl == u"объявления"
                                       else u"implementation")).text
                    except Exception:
                        txt = u""
                    _notformatted_append(obj, lbl, txt,
                                         [u"исключение при обработке: %s" % e])
            except Exception:
                pass
    return len(objs), done


# --- ТОЧКА ВХОДА ------------------------------------------------------------

def main():
    # Кнопка на панели активна всегда (у скриптовых команд CODESYS нет
    # механизма серого состояния), поэтому отсутствие проекта — штатная
    # ситуация: вежливо сообщаем и выходим.
    try:
        project = projects.primary
    except Exception as e:
        project = None
    if project is None:
        _echo(u"Нет открытого проекта — откройте проект и запустите "
              u"форматтер ещё раз.")
        return
    _echo(u"project =", project)

    # 1) аргументы командной строки имеют приоритет (запуск не через Script File)
    try:
        args = [a for a in sys.argv[1:] if a.strip()]
    except Exception:
        args = []
    if args:
        done = 0
        for name in args:
            if format_one(project, name.strip()):
                done += 1
        _echo(u"--- Готово: отформатировано POU %d из %d ---" % (done, len(args)))
        return
    # 2) диалог: имя -> один POU; <весь проект> -> всё; отмена -> ничего
    _echo(u"Собираю список текстовых объектов...")
    entries = []
    for o in iter_textual_objects(project):
        entries.append({
            u"name": o.get_name(),
            u"path": obj_path(o),
            u"impl": bool(getattr(o, "has_textual_implementation", False)),
        })
    _echo(u"Всего текстовых объектов: %d (POU с реализацией: %d)" %
          (len(entries), sum(1 for e in entries if e[u"impl"])))
    _echo(u"Открываю диалог выбора...")
    res = ask_pou_name(project, entries)
    if res is None or res[0] is None:
        _echo(u"Отменено пользователем — ничего не сделано.")
        return
    name = res[0]
    if name == u"__RESTORE__":
        restore_from_backup(project, res[1])
        return
    # Форматирование уже выполнено в ходе сессии (прогон стартовал сразу
    # после закрытия окна); отчёт — в Messages и в лог-файле.
    _echo(u"Сессия завершена.")


# Обёртка точки входа: любая ошибка печатается со стеком в Messages,
# но не должна остаться без объяснения.
try:
    main()
except Exception:
    _echo(u"ОШИБКА в format_active:")
    traceback.print_exc()
# Итоговый список изменённых объектов — в самом конце отчёта
_print_formatted_list()
# Если были неотформатированные секции (ошибки разбора/исключения) —
# показать, куда они сложены с описанием причин.
try:
    if os.path.isfile(_notformatted_file_path()):
        _echo(u"Неотформатированные секции (с причинами): %s"
              % _notformatted_file_path())
except Exception:
    pass
_echo(u"--- format_active: завершено ---")
