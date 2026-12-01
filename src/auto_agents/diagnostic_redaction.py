"""Sanitize user-facing output and structured failure evidence."""
from __future__ import annotations

import base64
import os
import re
from urllib.parse import quote, quote_plus, unquote, urlsplit, urlunsplit

from .diagnostic_output import plain_text, redact

_SECRET_ENV = re.compile(r"(?i)api.?key|token|password|passwd|secret|credential|authorization")
_URL = re.compile(r"\b(?:https?|ftp|socks5h?)://[^\s<>\"']+", re.I)
_AUTH = re.compile(r"(?im)(\b(?:proxy-)?authorization[\"']?\s*[:=]\s*)[^\r\n]+")
_ASSIGN = re.compile(
    r'''(?ix)(\b[\w-]*(?:api[_-]?key|password|passwd|secret|token|credential)[\w-]*["']?\s*[:=]\s*)
        (?:"[^"]*"|'[^']*'|[^\s,;}]+)'''
)


def sanitize(value, environment=None):
    text = value.decode("utf-8", errors="replace") if isinstance(value, bytes) else str(value or "")
    text = plain_text(text)
    secrets = set()
    for key, raw in (os.environ if environment is None else environment).items():
        if raw and _SECRET_ENV.search(key):
            secrets.add(raw)
            secrets.add(plain_text(raw))
        for match in _URL.finditer(raw):
            try:
                url = urlsplit(match.group())
                if url.username is not None and url.password is not None:
                    credentials = unquote(url.username) + ":" + unquote(url.password)
                    secrets.add(base64.b64encode(credentials.encode()).decode())
                for credential in (url.username, url.password):
                    if credential:
                        secrets.add(unquote(credential))
            except ValueError:
                pass

    def url_without_credentials(match):
        try:
            url = urlsplit(match.group())
            host = url.netloc.rsplit("@", 1)[-1]
            if "@" in url.netloc:
                host = "<redacted>@" + host
            return urlunsplit((url.scheme, host, url.path,
                               "<redacted>" if url.query else "", "<redacted>" if url.fragment else ""))
        except ValueError:
            return "<redacted-url>"

    text = _URL.sub(url_without_credentials, text)
    text = _ASSIGN.sub(lambda match: match.group(1) + "<redacted>", text)
    variants = {variant for secret in secrets if secret for variant in (secret, quote(secret, safe=""), quote_plus(secret, safe=""))}
    text = redact(text, tuple(sorted(variants, key=len, reverse=True)))
    return _AUTH.sub(lambda match: match.group(1) + "<redacted>", text)
