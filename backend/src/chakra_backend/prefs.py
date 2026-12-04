"""Look-and-feel preferences of the signed-in OS user (theme, language), kept in the CLI config.

Chakra's window is the only place they are changed; every embedded app reads them from here, so one choice applies
to all apps. They are not secrets and need no app id.
"""
from __future__ import annotations

import re

from .errors import ChakraError

THEMES = ("light", "dark")
DEFAULTS = {"theme": "light", "language": "en"}
LANGUAGE = re.compile(r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$")


def _all(ctx) -> dict:
    out = {}
    for key, default in DEFAULTS.items():
        v = ctx.settings.get("pref_" + key)
        out[key] = v if isinstance(v, str) and v else default
    return out


def get(ctx, req: dict) -> dict:
    return _all(ctx)


def set_(ctx, req: dict) -> dict:
    unknown = set(req) - set(DEFAULTS) - {"appId"}
    if unknown:
        raise ChakraError("invalid_request", f"unknown preference: {sorted(unknown)[0]}")
    theme, language = req.get("theme"), req.get("language")
    if theme is not None and theme not in THEMES:
        raise ChakraError("validation_failed", f"theme must be one of {', '.join(THEMES)}")
    if language is not None and not (isinstance(language, str) and LANGUAGE.match(language)):
        raise ChakraError("validation_failed", "language must be a language code such as 'en'")
    if theme is None and language is None:
        raise ChakraError("invalid_request", "theme or language is required")
    for key, value in (("theme", theme), ("language", language)):
        if value is not None:
            ctx.settings.set("pref_" + key, value)
    return _all(ctx)
