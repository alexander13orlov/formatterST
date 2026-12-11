# -*- coding: utf-8 -*-
# =============================================================================
# stfmt_codedys.py — конфигурация, доступ к проекту CODESYS, резервные копии
# и форматирование секций (фаза 2 разбивки format_active.py).
#   диалог выбора объектов  — stfmt_ui.py;
#   точка входа (main)      — format_active.py.
# Тело функций перенесено дословно, поведение не менялось (v1.20.0).
# =============================================================================

import datetime
import io
import os
import sys
import traceback

# --- НАСТРОЙКИ --------------------------------------------------------------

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

# Версия скрипта (показывается в заголовке окна) — единая, из пакета stfmt;
# ведётся в История_версий.md
VERSION = stfmt.VERSION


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

