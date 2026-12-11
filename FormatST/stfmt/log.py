# -*- coding: utf-8 -*-
"""Журнал форматтера (в Сообщения CODESYS и format_st.log)."""
# --- журнал -----------------------------------------------------------------
_LOG = []


def log(msg):
    """Добавить запись в журнал форматтера."""
    _LOG.append(msg)


def get_log():
    return list(_LOG)


def clear_log():
    del _LOG[:]


