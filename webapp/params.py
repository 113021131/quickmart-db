"""Reading the values a page or API call was given, such as ?store_id=3&start=2026-11-01.

A value that is wrong stops the request with "400 Bad Request" and a message saying what
is wrong. The JSON API sends that message as {"error": ...}; the pages show it on an
error page (see the error handlers in app.py).
"""
from datetime import date

from flask import abort, request

from db import app_today


def arg_int(name, default=None, low=1, high=None):
    raw = request.args.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        abort(400, f'"{name}" must be a whole number.')
    if value < low or (high is not None and value > high):
        abort(400, f'"{name}" must be between {low} and {high}.' if high else f'"{name}" must be at least {low}.')
    return value


def arg_date(name, default):
    raw = request.args.get(name, "").strip()
    if not raw:
        return default
    try:
        return date.fromisoformat(raw)
    except ValueError:
        abort(400, f'"{name}" must be a date like 2026-11-30.')


def date_range(default_period):
    """?start=...&end=... (both included). Without them, default_period(end) decides."""
    end = arg_date("end", app_today())
    start = arg_date("start", default_period(end)[0])
    if start > end:
        abort(400, '"start" must be on or before "end".')
    return start, end


def json_int(data, name, required=True):
    value = data.get(name)
    if value is None or value == "":
        if required:
            abort(400, f'"{name}" is required.')
        return None
    if isinstance(value, bool):
        abort(400, f'"{name}" must be a whole number.')
    try:
        return int(value)
    except (TypeError, ValueError):
        abort(400, f'"{name}" must be a whole number.')
