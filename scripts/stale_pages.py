# -*- coding: utf-8 -*-
"""더 이상 다시 생성되지 않는 /jiwon/ 옛 페이지에 상태를 표시한다 (generate_pages.main() 에서 호출).

마감된 지원금은 상세 페이지를 새로 만들지 않아서 마지막으로 만든 날의 D-day 가 남아 있었다.
  - 신청 종료일이 지남                  → "마감"
  - 종료일이 남았거나 상시인데 목록에서 빠짐 → "확인 필요" (마감이라고 단정하지 않는다)
한 번 표시한 파일은 다시 쓰지 않는다. 나중에 목록에 돌아오면 생성기가 새 페이지로 덮어쓴다.
"""
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).parent.parent
JIWON = ROOT / "docs" / "jiwon"
MIN_ACTIVE = 12000  # 생성된 페이지가 이보다 적으면 수집 실패로 보고 표시하지 않는다

PERIOD = re.compile(r'📅 신청기간</div>\s*<div class="detail-hero-item-value">(.*?)</div>', re.S)
BADGE = re.compile(r'(<div class="detail-hero-item-sub">)<span class="badge-dday [\w-]+">.*?</span>', re.S)
MARK = re.compile(r'<!--stale:(closed|gone)-->.*?<!--/stale-->\s*', re.S)


def end_date(period):
    """'2026.01.01 ~ 2026.03.31' → '20260331'. 종료일이 없으면 ''"""
    if "~" not in period or period.strip().endswith("~"):
        return ""
    d = re.findall(r"(\d{4})\.(\d{2})\.(\d{2})", period.split("~")[-1])
    return "".join(d[-1]) if d else ""


def banner(kind, end):
    if kind == "closed":
        day = f"{end[:4]}.{end[4:6]}.{end[6:]}"
        head, body, color = "마감된 지원사업입니다", f"{day}에 신청이 끝났습니다. 아래 내용은 당시 기록이며 지금은 신청할 수 없습니다.", "#4B5563"
        bg = "#F3F4F6"
    else:
        head, body, color = "최신 목록에서 확인되지 않는 지원사업입니다", "종료되었거나 내용이 바뀌었을 수 있습니다. 신청 전에 담당 기관에 꼭 확인하세요.", "#B45309"
        bg = "#FFFBEB"
    return (f'<!--stale:{kind}--><div style="border:2px solid {color};background:{bg};color:{color};border-radius:14px;padding:16px 20px;margin:0 0 16px;line-height:1.7;">'
            f'<b style="display:block;font-size:19px;">{head}</b>{body} <a href="../list.html" style="color:inherit;text-decoration:underline;font-weight:700;">지금 신청할 수 있는 지원금 보기 →</a></div><!--/stale-->\n    ')


def mark(text, today):
    """표시를 넣은 새 본문, 바꿀 것이 없으면 None"""
    if 'http-equiv="refresh"' in text or "<!--stale:closed-->" in text:
        return None
    m = PERIOD.search(text)
    if not m or '<div class="detail-hero">' not in text:
        return None
    end = end_date(m.group(1))
    kind = "closed" if end and end < today else "gone"
    if kind == "gone" and "<!--stale:gone-->" in text:
        return None

    t = MARK.sub("", text)
    t = t.replace('<div class="detail-hero">', banner(kind, end) + '<div class="detail-hero">', 1)
    cls, label = ("badge-dday-closed", "마감") if kind == "closed" else ("badge-dday-safe", "확인 필요")
    t = BADGE.sub(lambda x: f'{x.group(1)}<span class="badge-dday {cls}">{label}</span>', t, count=1)
    # 신청을 권하는 버튼은 '확인하기'로 바꾼다
    t = re.sub(r'(<a href="[^"]*" class="btn-apply">).*?(</a>)', r"\1공식 사이트에서 확인하기 →\2", t, count=1, flags=re.S)
    t = t.replace('<div class="sidebar-card-title">지금 바로 신청하기</div>', '<div class="sidebar-card-title">공식 사이트 확인</div>', 1)
    t = re.sub(r"공식 사이트에서<br>신청할 수 있어요", "최신 모집 여부를<br>확인하세요", t, count=1)
    t = re.sub(r"(>\s*)신청하러 가기 →", r"\1확인하러 가기 →", t, count=1)
    if kind == "closed":
        t = t.replace("<title>", "<title>[마감] ", 1)
        t = t.replace('<meta property="og:title" content="', '<meta property="og:title" content="[마감] ', 1)
        t = t.replace('<meta name="description" content="', '<meta name="description" content="마감된 지원사업입니다. ', 1)
    return t


def run(active_slugs):
    if len(active_slugs) < MIN_ACTIVE:
        print(f"  [경고] 생성된 페이지 {len(active_slugs)}건 — 옛 페이지 표시는 건너뜀")
        return
    today = datetime.now(timezone(timedelta(hours=9))).strftime("%Y%m%d")
    closed = gone = 0
    for fp in JIWON.glob("*.html"):
        if fp.stem in active_slugs:
            continue
        new = mark(fp.read_bytes().decode("utf-8", "replace"), today)
        if new is None:
            continue
        fp.write_bytes(new.encode("utf-8"))
        if "<!--stale:closed-->" in new:
            closed += 1
        else:
            gone += 1
    print(f"✓ 옛 페이지 표시: 마감 {closed}건, 확인 필요 {gone}건")
