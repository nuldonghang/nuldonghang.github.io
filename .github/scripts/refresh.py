"""nuldonghang.com 첫 화면의 블로그 편수·글 카드·공지·발행 대기 링크를 매일 갱신한다.

GitHub Actions(.github/workflows/blog-refresh.yml)가 저장소 안에서 실행한다. 표준 라이브러리만 쓴다.
index.html 의 표시된 부분만 고치고, 하나라도 제대로 못 읽으면 아무것도 쓰지 않고 실패로 끝낸다.
규칙의 원본은 사무소 PC의 tools/homepage_build.py — 카드·공지 모양이나 대기 링크를 바꾸면 이 파일도 함께 바꾼다.
"""
import html
import json
import re
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from xml.etree import ElementTree as ET

BLOG = "nuldonghang"
PAGE = Path(sys.argv[1] if len(sys.argv) > 1 else "index.html")
API = f"https://m.blog.naver.com/api/blogs/{BLOG}"
KST = timezone(timedelta(hours=9))
PARENTS = {"공공조달 진입·성장", "인허가·등록·인증"}
EXCLUDE = {"공공조달관리사", "출입국비자"}
NOTICE_EXCLUDE = {"대표행정사 소개"}
CARDS, NOTICES = 12, 4
WAIT_LINKS = {
    "G-PASS": (r"G\s*-?\s*PASS|지패스", "2026-12-16"),
    "공장·건설업": (r"공장\s*등록|건설업\s*등록", "2026-12-16"),
    "HACCP": (r"HACCP|해썹", "2026-12-16"),
}


def get(url):
    for n in range(4):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0 (homepage_build)", "Referer": f"https://m.blog.naver.com/{BLOG}"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8")
        except OSError as e:
            print(f"  재시도 {n + 1}: {url} ({e})")
            if n == 3:
                raise
            time.sleep(20 * (n + 1))


def read_posts():
    out = []
    for it in ET.fromstring(get(f"https://rss.blog.naver.com/{BLOG}.xml")).iter("item"):
        no = re.search(r"/(\d+)(?:\?.*)?$", (it.findtext("link") or "").strip())
        if no:
            out.append({"no": no[1], "title": (it.findtext("title") or "").strip(),
                        "category": (it.findtext("category") or "").strip(),
                        "link": f"https://blog.naver.com/{BLOG}/{no[1]}",
                        "date": parsedate_to_datetime(it.findtext("pubDate")).date().isoformat()})
    return out


def swap(text, name, body):
    new, n = re.subn(rf"(<!--{name}:START-->).*?(<!--{name}:END-->)",
                     lambda m: f"{m[1]}\n{body}\n{m[2]}", text, flags=re.S)
    if n != 1:
        raise SystemExit(f"표시 {name} 를 index.html 에서 찾지 못해 멈춥니다.")
    return new


def main():
    cats = json.loads(get(f"{API}/category-list"))["result"]["mylogCategoryList"]
    parents = {c["categoryNo"] for c in cats if c.get("categoryName") in PARENTS}
    if len(parents) != len(PARENTS):
        raise SystemExit("블로그 폴더 이름이 바뀌어 멈춥니다.")
    allowed = {c["categoryName"] for c in cats if not c.get("divisionLine") and c["categoryName"] not in EXCLUDE
               and (c["categoryNo"] in parents or c.get("parentCategoryNo") in parents)}
    skip = {c["categoryNo"] for c in cats if c.get("categoryName") in NOTICE_EXCLUDE}
    pinned = [p for p in json.loads(get(f"{API}/notice-post-list"))["result"]["noticePostViewList"]
              if p.get("categoryNo") not in skip and p.get("postOpenType") == "ALL_OPEN"][:NOTICES]
    m = re.search(r'"totalCount"\s*:\s*"?(\d+)', get(
        f"https://blog.naver.com/PostTitleListAsync.naver?blogId={BLOG}&currentPage=1&categoryNo=0&countPerPage=5"))
    total = int(m[1]) if m else 0
    posts = read_posts()
    cards = [p for p in posts if p["category"] in allowed][:CARDS]
    if not (total and pinned and cards):
        raise SystemExit(f"네이버에서 빈 값을 받아 멈춥니다(전체 {total}·공지 {len(pinned)}·카드 {len(cards)}).")

    e = html.escape
    links = "\n".join(f'        <a href="https://blog.naver.com/{BLOG}/{p["logNo"]}" target="_blank" rel="noopener">'
                      f'{e(html.unescape(p["title"]))}</a>' for p in pinned)
    dots = "".join(f'<button type="button" aria-label="공지 {n + 1}"{" aria-current=" + chr(34) + "true" + chr(34) if n == 0 else ""}></button>'
                   for n in range(len(pinned)))
    notice = (f'      <span class="tag">공지</span>\n      <div class="notice-track">\n{links}\n      </div>\n'
              f'      <div class="notice-dots">{dots}</div>')
    rows = []
    for p in cards:
        cat = re.sub(r"\s*\(.*?\)\s*$", "", p["category"]).strip() or p["category"]
        rows.append(f'        <li><a href="{p["link"]}" target="_blank" rel="noopener">'
                    f'<span class="thumb tcard"><span class="tc-tag">{e(cat)}</span>'
                    f'<strong class="tc-title">{e(p["title"])}</strong></span>'
                    f'<time datetime="{p["date"]}">{p["date"].replace("-", ".")}</time></a></li>')
    today = datetime.now(KST).strftime("%Y.%m.%d")
    blog = ('      <ul class="posts" id="post-list" aria-label="최근 실무 글">\n' + "\n".join(rows) + "\n      </ul>\n"
            f'      <p class="synced" data-total="{total}">네이버 블로그 전체 {total}편 중 최근 {len(cards)}편 · {today} 기준</p>')

    old = PAGE.read_bytes().decode("utf-8")
    nl = "\r\n" if "\r\n" in old else "\n"
    text = swap(swap(old.replace("\r\n", "\n"), "NOTICE", notice), "BLOG", blog)
    for name, (pat, since) in WAIT_LINKS.items():
        hits = [p for p in posts if re.search(pat, p["title"], re.I) and p["date"] >= since and p["category"] not in EXCLUDE]
        if not hits:
            continue
        link = min(hits, key=lambda p: (p["date"], int(p["no"])))["link"]
        text = re.sub(rf'<a data-wait="{re.escape(name)}" href="[^"]*"', f'<a href="{link}"', text)
        text = re.sub(rf'<li data-wait="{re.escape(name)}">(.*?)</li>',
                      lambda k: f'<li><a href="{link}" target="_blank" rel="noopener">{k[1]}</a></li>', text)

    def same(t):  # 「… 기준」 날짜만 다르면 올리지 않는다
        return re.sub(r"\d{4}\.\d\d\.\d\d 기준", "", t.replace("\r\n", "\n"))
    if same(old) == same(text):
        print(f"바뀐 내용 없음 (블로그 전체 {total}편)")
        return
    PAGE.write_bytes(text.replace("\n", nl).encode("utf-8"))
    print(f"갱신함: 블로그 전체 {total}편 · 카드 {len(cards)}편 · 공지 {len(pinned)}편")


main()
