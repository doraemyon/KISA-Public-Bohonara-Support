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


def image_body(urls: list[str], language: str = "ko") -> str:
    english = language == "en"
    note = ("This notice was published as images. The original Korean images are shown below."
            if english else "이미지로 게시된 공지입니다. 아래 원문 이미지를 확인해 주세요.")
    label = "Source image" if english else "원문 이미지"
    links = [f"{label} {i}: {url}" for i,url in enumerate(urls,1) if image_url(url)==url]
    return note + "\n\n" + "\n".join(links)
