#!/usr/bin/env python3
"""한국어 페이지(site/*.html)를 원본으로 영어·일본어·중국어 페이지를 만든다.

사용법:  python3 i18n/build.py
- 한국어 페이지를 고친 뒤 실행하면 site/en, site/ja, site/zh 가 다시 만들어진다.
- 번역이 없는 한국어 문장이 남아 있으면 목록을 보여주고 실패한다.
  그 문장을 i18n/strings.json 에 추가한 뒤 다시 실행하면 된다.
"""
import json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
BASE = "https://www.skinlabkorea.com/"
PAGES = ["", "company/", "brand/"]            # 한국어 원본 페이지 경로
LANGS = {                                     # 코드: (html lang, og:locale, 전환 메뉴 표기)
    "ko": ("ko", "ko_KR", "KO"),
    "en": ("en", "en_US", "EN"),
    "ja": ("ja", "ja_JP", "日本語"),
    "zh": ("zh-CN", "zh_CN", "中文"),
}
MAP_URL_KO = "https://map.naver.com/p/search/%EC%9D%B8%EC%B2%9C%EA%B4%91%EC%97%AD%EC%8B%9C%20%EC%84%9C%EA%B5%AC%20%EB%8F%84%EA%B3%A1%EB%A1%9C%20284"
MAP_URL_INTL = "https://www.google.com/maps/search/?api=1&amp;query=284+Dogok-ro+Seo-gu+Incheon+Korea"
HANGUL = re.compile(r"[가-힣]")


def norm(s):
    return re.sub(r"\s+", " ", s).strip()


def rel(depth, target):
    """depth 단계 아래 페이지에서 사이트 루트 기준 target 으로 가는 상대 경로."""
    return ("../" * depth + target) or "./"


def i18n_head(lang, page):
    lines = []
    for code in LANGS:
        url = BASE + ("" if code == "ko" else code + "/") + page
        lines.append(f'<link rel="alternate" hreflang="{LANGS[code][0]}" href="{url}">')
    lines.append(f'<link rel="alternate" hreflang="x-default" href="{BASE + page}">')
    lines.append(f'<meta property="og:locale" content="{LANGS[lang][1]}">')
    return "<!-- i18n:head -->\n  " + "\n  ".join(lines) + "\n  <!-- /i18n:head -->"


def i18n_switch(lang, page):
    depth = page.count("/") + (0 if lang == "ko" else 1)
    links = []
    for code, (_, _, label) in LANGS.items():
        href = rel(depth, ("" if code == "ko" else code + "/") + page)
        cur = ' aria-current="true"' if code == lang else ""
        links.append(f'<a href="{href}" hreflang="{LANGS[code][0]}" lang="{LANGS[code][0]}"{cur}>{label}</a>')
    return ('<!-- i18n:switch --><div class="lang-switch" aria-label="Language">'
            + "".join(links) + "</div><!-- /i18n:switch -->")


def set_blocks(html, lang, page):
    html = re.sub(r"<!-- i18n:head -->.*?<!-- /i18n:head -->", lambda m: i18n_head(lang, page), html, flags=re.S)
    html = re.sub(r"<!-- i18n:switch -->.*?<!-- /i18n:switch -->", lambda m: i18n_switch(lang, page), html, flags=re.S)
    return html


def translate(html, lang, table):
    # JSON-LD(회사 정보)는 번역하지 않고 그대로 둔다
    keep = []
    def stash(m):
        keep.append(m.group(0)); return f"\0{len(keep)-1}\0"
    html = re.sub(r'<script type="application/ld\+json">.*?</script>', stash, html, flags=re.S)

    def sub_text(m):
        raw = m.group(1); key = norm(raw)
        if key in table:
            lead = raw[: len(raw) - len(raw.lstrip())]; trail = raw[len(raw.rstrip()):]
            return ">" + lead + table[key][lang] + trail + "<"
        return m.group(0)
    html = re.sub(r">([^<>]+)<", sub_text, html)

    def sub_attr(m):
        key = norm(m.group(2))
        return f'{m.group(1)}="{table[key][lang]}"' if key in table else m.group(0)
    html = re.sub(r'(alt|content|aria-label|title)="([^"]*)"', sub_attr, html)

    leftover = []
    for line in re.sub(r"\0\d+\0", "", html).splitlines():
        if HANGUL.search(line):
            leftover.append(line.strip())
    html = re.sub(r"\0(\d+)\0", lambda m: keep[int(m.group(1))], html)
    return html, leftover


def localize(html, lang, page):
    html = html.replace('<html lang="ko">', f'<html lang="{LANGS[lang][0]}">', 1)
    # 한 단계 깊어지므로 공용 파일(assets) 경로만 ../ 를 더 붙인다
    html = re.sub(r'((?:href|src)=")((?:\.\./)*assets/)', r"\1../\2", html)
    for attr in ('rel="canonical" href="', 'property="og:url" content="'):
        html = html.replace(attr + BASE + page + '"', attr + BASE + lang + "/" + page + '"')
    html = html.replace(MAP_URL_KO, MAP_URL_INTL)
    return html


def main():
    table = {norm(e["ko"]): e for e in json.loads((ROOT / "i18n/strings.json").read_text())}
    problems = {}
    for page in PAGES:
        src_path = SITE / page / "index.html"
        src = src_path.read_text()
        if "<!-- i18n:switch -->" not in src or "<!-- i18n:head -->" not in src:
            sys.exit(f"{src_path}: i18n 표시(<!-- i18n:head -->, <!-- i18n:switch -->)가 없습니다.")
        src = set_blocks(src, "ko", page)
        src_path.write_text(src)
        for lang in LANGS:
            if lang == "ko":
                continue
            out, leftover = translate(localize(src, lang, page), lang, table)
            out = set_blocks(out, lang, page)
            if leftover:
                problems[f"{lang}/{page}"] = leftover
            dst = SITE / lang / page / "index.html"
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(out)

    # 사이트맵
    urls = []
    for page in PAGES:
        for code in LANGS:
            urls.append(BASE + ("" if code == "ko" else code + "/") + page)
    (SITE / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"  <url><loc>{u}</loc></url>\n" for u in urls) + "</urlset>\n")

    if problems:
        print("번역이 없는 한국어 문장이 있습니다. i18n/strings.json 에 추가하세요:")
        for where, lines in problems.items():
            for l in dict.fromkeys(lines):
                print(f"  [{where}] {l}")
        sys.exit(1)
    print("완료:", ", ".join(f"{c}/" for c in LANGS if c != "ko"))


if __name__ == "__main__":
    main()
