# -*- coding: utf-8 -*-
"""dump_not_formatted.py — разовая диагностика: файлы НЕотформатированных
объектов проекта.

ЧТО ДЕЛАЕТ
    Проходит ВСЕ текстовые объекты открытого проекта (как «весь проект»
    в format_active), для каждого прогоняет движок stfmt С ТЕКУЩИМИ
    настройками (cfg [engine]) и НЕ меняет ничего в проекте. Объекты,
    которые прогон НЕ изменил, получает файл в выбранный каталог:

        <Имя>.txt — заголовок (имя, расположение в дереве, ПОЧЕМУ не
                    отформатировано: по каждой секции — ошибка разбора с
                    деталями / «изменений не потребовалось» / «пусто»)
                    и полный исходный текст секций.

    Итоговая таблица — 00_dump_summary.txt в том же каталоге + в Messages.

ЗАПУСК
    CODESYS: Tools - Scripting - Scripts - dump_not_formatted.py
    (лежит рядом с format_active.py; проект должен быть открыт).
    НИЧЕГО в проекте не пишет и не сохраняет.
"""
import datetime
import io
import os
import sys
import traceback

_HERE_DIR = os.path.dirname(os.path.abspath(__file__))
if _HERE_DIR not in sys.path:
    sys.path.insert(0, _HERE_DIR)

import stfmt                     # noqa: E402
import settings_dialog as _sd    # noqa: E402

# каталог по умолчанию, если диалог каталога в этом CODESYS недоступен
# (System.Windows.Forms отсутствует в части сборок)
_DEFAULT_OUT_DIR = (u"C:\\Users\\a.sokolov\\Documents\\python"
                    u"\\work_projects\\formatterST"
                    u"\\Вложения\\metrologia_not_formatted")


def _echo(msg):
    try:
        print(u"  %s" % msg)
    except Exception:
        pass


def _obj_path(obj):
    """Путь объекта в дереве: 'Device/Application/POU'."""
    parts = []
    try:
        cur = obj
        for _ in range(32):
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


def _iter_textual_objects(project):
    """Все текстовые объекты дерева (POU, ФБ, GVL, DUT, ...) рекурсивно."""
    result = []
    try:
        children = project.get_children(True)
    except TypeError:
        children = project.get_children(recursive=True)
    for obj in children:
        try:
            if getattr(obj, "has_textual_declaration", False) or \
               getattr(obj, "has_textual_implementation", False):
                result.append(obj)
        except Exception:
            pass
    return result


def _check_section(doc, settings):
    """Одна секция: (текст, статус, детали). НИЧЕГО не записывает.

    статусы: "err" — ошибки разбора; "clean" — изменений не потребовалось;
             "empty" — секция пустая; "changed" — прогон изменил бы текст.
    """
    old = doc.text
    if not old or not old.strip():
        return old or u"", u"empty", u""
    stfmt.clear_log()
    new, parse_errors = stfmt.format_text(old, settings=settings,
                                          fix_encoding=settings.fix_encoding)
    if parse_errors:
        return old, u"err", u" | ".join(parse_errors)
    if new.replace(u"\r\n", u"\n").strip(u"\n") == \
            old.replace(u"\r\n", u"\n").strip(u"\n"):
        return old, u"clean", u""
    return old, u"changed", u""


_STATUS_TXT = {
    u"err": u"НЕ распознано движком — %s",
    u"clean": u"изменений не потребовалось (уже сформатировано)",
    u"empty": u"секция пуста",
    u"changed": u"было бы изменено",
}


def main():
    try:
        project = projects.primary
    except Exception:
        project = None
    if project is None:
        # projects.primary внедряется окружением скриптов CODESYS; снаружи
        # (обычный python/ipy) его нет — это не ошибка скрипта
        _echo(u"Скрипт работает только ВНУТРИ CODESYS: откройте проект "
              u"и запустите через Tools -> Scripting -> Scripts -> "
              u"dump_not_formatted.py. Запуск из обычной консоли невозможен "
              u"(объект projects предоставляет CODESYS).")
        return
    # у ScriptProject нет stPath; безопасно пробуем известные атрибуты
    _ppath = None
    for _attr in (u'path', u'stPath', u'file_name'):
        try:
            _ppath = getattr(project, _attr, None)
        except Exception:
            _ppath = None
        if _ppath:
            break
    if not _ppath:
        try:
            _ppath = project.get_name()
        except Exception:
            _ppath = u'<путь проекта недоступен>'
    _echo(u"project = %s" % _ppath)

    # настройки — те же, что у format_active ([engine] из cfg)
    settings = _sd.settings_from_cfg()
    _echo(u"Настройки движка: keep_breaks=%s max_blank=%s blank_around_case=%s "
          u"align_label_stmt=%s" % (
              settings.keep_breaks, settings.max_blank_lines,
              settings.blank_around_case_labels,
              settings.align_case_label_stmt))

    # каталог вывода: диалог каталога, если в этом CODESYS доступен
    # System.Windows.Forms; иначе — каталог по умолчанию без вопросов
    out_dir = None
    try:
        import clr
        clr.AddReference(u"System.Windows.Forms")
        from System.Windows.Forms import (FolderBrowserDialog,
                                          MessageBox, MessageBoxButtons,
                                          MessageBoxIcon)
        dlg = FolderBrowserDialog()
        dlg.Description = (u"Каталог для файлов неотформатированных "
                           u"объектов")
        try:
            dlg.SelectedPath = _DEFAULT_OUT_DIR
        except Exception:
            pass
        if dlg.ShowDialog() != 1:  # DialogResult.OK
            _echo(u"Каталог не выбран — ничего не сделано.")
            return
        out_dir = unicode(dlg.SelectedPath)
        _msgbox = MessageBox
    except Exception as e:
        # Forms нет (часть сборок CODESYS) — пишем в каталог по умолчанию
        _echo(u"Диалог каталога недоступен (%s) — пишу в каталог "
              u"по умолчанию." % e)
        out_dir = _DEFAULT_OUT_DIR
        _msgbox = None
    if not os.path.isdir(out_dir):
        try:
            os.makedirs(out_dir)
        except Exception as e:
            _echo(u"Не удалось создать каталог %s: %s" % (out_dir, e))
            return

    objs = _iter_textual_objects(project)
    _echo(u"Текстовых объектов: %d. Проверяю (без записи в проект)..."
          % len(objs))

    stamp = datetime.datetime.now().strftime(u"%Y-%m-%d %H:%M")
    written = []
    used_names = {}
    for obj in objs:
        name = obj.get_name()
        path = _obj_path(obj)
        sections = []
        changed_any = False
        for label, has in ((u"объявления",
                            getattr(obj, "has_textual_declaration", False)),
                           (u"реализация",
                            getattr(obj, "has_textual_implementation",
                                    False))):
            if not has:
                continue
            try:
                text, status, detail = _check_section(
                    getattr(obj, "textual_" +
                            (u"declaration" if label == u"объявления"
                             else u"implementation")),
                    settings)
            except Exception as e:
                text, status, detail = u"", u"err", u"исключение: %s" % e
            if status == u"changed":
                changed_any = True
            sections.append((label, text, status, detail))
        if changed_any:
            continue   # этот объект форматирование ИЗМЕНИЛО — не наш случай
        # имя файла (дубликаты — с суффиксом)
        base = name
        k = used_names.get(name, 0)
        used_names[name] = k + 1
        fname = u"%s.txt" % name if k == 0 else u"%s_%d.txt" % (name, k + 1)
        fpath = os.path.join(out_dir, fname)
        f = io.open(fpath, u"w", encoding=u"utf-8")
        try:
            f.write(u"# Объект: %s\n" % name)
            if path:
                f.write(u"# Расположение: %s\n" % path)
            f.write(u"# Статус: НЕ отформатировано (прогон не изменил "
                    u"текст)\n")
            f.write(u"# Дамп: %s, настройки: keep_breaks=%s, "
                    u"max_blank_lines=%s\n"
                    % (stamp, settings.keep_breaks,
                       settings.max_blank_lines))
            for label, text, status, detail in sections:
                f.write(u"#   %s: %s\n" % (label, _STATUS_TXT[status]))
            f.write(u"#\n")
            for label, text, status, detail in sections:
                f.write(u"# ===== %s =====\n" % label)
                f.write(text if text else u"<пусто>")
                f.write(u"\n\n")
        finally:
            f.close()
        written.append((fname, sections))
        _echo(u"  %s: %s" % (
            fname,
            u"; ".join(u"%s — %s" % (l, _STATUS_TXT[s])
                       for (l, _t, s, _d) in sections)))

    # итоговая таблица
    spath = os.path.join(out_dir, u"00_dump_summary.txt")
    sf = io.open(spath, u"w", encoding=u"utf-8")
    try:
        sf.write(u"Дамп неотформатированных объектов: %s\n" % stamp)
        sf.write(u"Объектов проверено: %d, файлов: %d\n\n"
                 % (len(objs), len(written)))
        for fname, sections in written:
            sf.write(u"%s\n" % fname)
            for label, _text, status, detail in sections:
                line = u"    %s: %s" % (label, _STATUS_TXT[status])
                if detail:
                    line += u" — %s" % detail
                sf.write(line + u"\n")
    finally:
        sf.close()
    _echo(u"--- Готово: файлов %d -> %s ---" % (len(written), out_dir))
    if written and _msgbox is not None:
        try:
            _msgbox.Show(None,
                         u"Дамп готов: %d файлов в\n%s"
                         % (len(written), out_dir),
                         u"Dump неформатированных",
                         MessageBoxButtons.OK, MessageBoxIcon.Information)
        except Exception:
            pass


try:
    main()
except Exception:
    traceback.print_exc()
    _echo(u"ОШИБКА в dump_not_formatted (см. стек выше).")
