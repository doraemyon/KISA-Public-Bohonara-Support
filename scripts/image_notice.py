"""Validate and display original KISA images. Never transcribe their contents."""
from __future__ import annotations

import urllib.parse


def image_url(value: str) -> str | None:
    try:
        url = urllib.parse.urlsplit(urllib.parse.urljoin("https://www.boho.or.kr/", value))
        query = urllib.parse.parse_qs(url.query, keep_blank_values=True)
        if (url.scheme != "https" or url.netloc not in {"www.boho.or.kr", "boho.or.kr"} or url.fragment or
                url.path != "/utl/web/imageSrc.do" or set(query) != {"urlEncrypt"} or
                len(query["urlEncrypt"]) != 1 or not 1 <= len(query["urlEncrypt"][0]) <= 1600):
            return None
        return urllib.parse.urlunsplit(url)
    except ValueError:
        return None
