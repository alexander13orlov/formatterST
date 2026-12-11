# -*- coding: utf-8 -*-
# =============================================================================
# stfmt_ui.py — диалог выбора объектов форматирования (фаза 2 разбивки
# format_active.py). Конфигурация, API CODESYS и прогон — в stfmt_codedys.py;
# точка входа — format_active.py. Тело перенесено дословно, поведение
# не менялось (v1.20.0); единственное отличие — _UI_SESSION присваивается
# в модуле stfmt_codedys (его читает _echo).
# =============================================================================

import os
import traceback

import stfmt_codedys as _cd
from stfmt_codedys import (ALL_ITEM, CAT_ALL, CAT_POU, CAT_DECL, CFG,
                           SETTINGS, VERSION, _config_dir, _echo,
                           _pump_session, load_config, save_config,
                           _cfg_bool, _cfg_int)
import settings_dialog as _sd    # noqa: E402  окно настроек движка

# Скриншот-режим (см. format_active.ask_pou_name и temp\_make_screenshots.py):
# путь к PNG — окно рендерится в файл без показа. Пустая строка — обычный режим.
SCREENSHOT_PATH = u""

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
        _cd._UI_SESSION = session                    # _echo -> поле «Журнал»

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


