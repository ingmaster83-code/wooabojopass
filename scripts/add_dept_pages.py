# -*- coding: utf-8 -*-
"""기관별 지원금 허브 — generate_pages.main() 에서 호출(매일 재생성).

/기관/{기관}.html            : 한 기관(부처·지자체)이 운영하는 지원금 전체
/기관/{기관}-{대상|분야}.html : 기관 × 대상/분야 (5건 이상)
상세 페이지의 담당기관 표기에서 허브로 연결된다(assign → detail 템플릿).
"""
import re
import shutil
from collections import Counter, defaultdict
from urllib.parse import quote

import generate_pages as g

OUT = g.DOCS_DIR / "기관"
BASE = "https://wooabojopass.wooahouse.com"
MIN_DEPT = 5
MIN_SUB = 5
MAX_CARDS = 60
MAX_LIST = 240


def dept_slug(d):
    return g.slugify(d)


def groups(all_items):
    by = defaultdict(list)
    for it in all_items:
        d = (it.get("dept") or "").strip()
        if d and not it.get("is_closed"):
            by[d].append(it)
    return {d: v for d, v in by.items() if len(v) >= MIN_DEPT}


def assign(all_items):
    """상세 페이지 템플릿이 쓸 허브 링크를 항목에 기록"""
    hubs = groups(all_items)
    for it in all_items:
        d = (it.get("dept") or "").strip()
        it["dept_hub"] = f"/기관/{dept_slug(d)}.html" if d in hubs else ""
    return hubs


def order(items):
    rank = {"badge-dday-danger": 0, "badge-dday-warn": 1, "badge-dday-safe": 2}
    return sorted(items, key=lambda x: (rank.get(x.get("dday_class"), 3), x.get("name", "")))


def intro(dept, items, sub=None):
    n = len(items)
    st = Counter(x.get("support_type") for x in items if x.get("support_type"))
    top_sup = ", ".join(f"{k} {v}건" for k, v in st.most_common(3))
    soon = sum(1 for x in items if x.get("dday_class") in ("badge-dday-danger", "badge-dday-warn"))
    tg = Counter(t for x in items for t in x.get("targets", []) if t != "복지").most_common(3)
    fd = Counter(f for x in items for f in x.get("fields", []) if f != "복지").most_common(3)
    label = f"{dept} {sub}" if sub else dept
    parts = [f"{label} 관련 지원금·보조금 {n}건을 한곳에 모았습니다."]
    if top_sup:
        parts.append(f"지원 방식은 {top_sup} 순으로 많습니다.")
    if tg and not sub:
        parts.append("주요 대상은 " + ", ".join(f"{k}({v}건)" for k, v in tg) + "입니다.")
    if fd and not sub:
        parts.append("주요 분야는 " + ", ".join(f"{k}({v}건)" for k, v in fd) + "입니다.")
    if soon:
        parts.append(f"이 중 {soon}건은 마감이 30일 이내라 서둘러 신청해야 합니다.")
    parts.append("각 항목의 신청 자격·필요 서류·신청 방법은 상세 페이지에서 확인할 수 있습니다.")
    return " ".join(parts)


def page(dept, items, sub, filters, sibling_links, back_link):
    title = f"{dept} {sub} 지원금 {g.CUR_YEAR} 총정리" if sub else f"{dept} 지원금 {g.CUR_YEAR} 총정리"
    text = intro(dept, items, sub)
    desc = f"{g.CUR_YEAR}년 {dept}{' ' + sub if sub else ''} 지원금 {len(items)}건의 신청방법·자격·마감일. {text}"[:155]
    html = g.build_category_page(title, desc, order(items)[:MAX_CARDS], "target", dept, filters, "field", "../")
    slug = dept_slug(dept) + (f"-{sub}" if sub else "")
    canonical = f"{BASE}/기관/{slug}.html"
    html = re.sub(r'<link rel="canonical" href="[^"]*">', f'<link rel="canonical" href="{canonical}">', html, count=1)
    html = re.sub(r"<p style=\"color:var\(--text-secondary\);margin-top:8px;\">.*?</p>",
                  f'<p style="color:var(--text-secondary);margin-top:8px;">총 {len(items)}개 지원금 · 매일 자동 업데이트</p>'
                  f'<p style="max-width:720px;margin:14px auto 0;line-height:1.7;font-size:14px;">{text}</p>', html, count=1, flags=re.S)
    rest = order(items)[MAX_CARDS:MAX_LIST + MAX_CARDS]
    extra = ""
    if rest:
        lis = "".join(f'<li><a href="../{x.get("page") or "jiwon/" + x["slug"] + ".html"}">{x["name"]}</a></li>' for x in rest)
        extra += f'<div class="section"><h2 style="font-size:1.1rem;margin-bottom:10px;">{dept} 지원금 더 보기</h2><ul style="line-height:1.9;columns:2;">{lis}</ul></div>'
    if back_link or sibling_links:
        chips = "".join(f'<a href="{u}" style="padding:6px 12px;border:1px solid #E5E7EB;border-radius:999px;font-size:13px;text-decoration:none;color:#374151;">{t}</a>' for u, t in sibling_links)
        extra += f'<div class="section"><h2 style="font-size:1.1rem;margin-bottom:10px;">{dept} 지원금 둘러보기</h2><div style="display:flex;flex-wrap:wrap;gap:8px;">{back_link}{chips}</div></div>'
    return html.replace('<footer class="footer">', extra + '<footer class="footer">', 1)


def run(all_items):
    hubs = groups(all_items)
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    urls = []
    n = 0
    for dept, items in sorted(hubs.items(), key=lambda kv: -len(kv[1])):
        subs = []
        for t in g.TARGETS:
            sel = [x for x in items if t in x.get("targets", [])]
            if len(sel) >= MIN_SUB:
                subs.append((t, sel))
        for f in g.FIELDS:
            sel = [x for x in items if f in x.get("fields", [])]
            if len(sel) >= MIN_SUB:
                subs.append((f, sel))
        s = dept_slug(dept)
        sub_links = [(f"{quote(s)}-{quote(t)}.html", f"{t} ({len(sel)})") for t, sel in subs]
        (OUT / f"{s}.html").write_text(page(dept, items, None, g.TARGETS, [], "") if not sub_links else
                                       page(dept, items, None, g.TARGETS, [(u, f"{dept} {t}") for u, t in sub_links], ""), encoding="utf-8")
        urls.append(f"{BASE}/기관/{quote(s)}.html")
        n += 1
        for t, sel in subs:
            back = f'<a href="{quote(s)}.html" style="padding:6px 12px;border:1px solid #0D9488;border-radius:999px;font-size:13px;text-decoration:none;color:#0D9488;font-weight:600;">{dept} 전체</a>'
            sib = [(u, f"{dept} {tt}") for u, tt in sub_links if not u.endswith(f"-{quote(t)}.html")][:10]
            (OUT / f"{s}-{t}.html").write_text(page(dept, sel, t, [], sib, back), encoding="utf-8")
            urls.append(f"{BASE}/기관/{quote(s)}-{quote(t)}.html")
            n += 1
    # 대상/분야 인덱스에 기관 목록 링크 — 홈 목록 페이지 대신 전용 인덱스
    idx = sorted(hubs.items(), key=lambda kv: -len(kv[1]))
    lis = "".join(f'<li><a href="{quote(dept_slug(d))}.html">{d}</a> ({len(v)}건)</li>' for d, v in idx)
    idx_items = order([x for _, v in idx[:1] for x in v])[:0]
    html = g.build_category_page(f"기관별 지원금 {g.CUR_YEAR} 총정리", f"{g.CUR_YEAR}년 정부 부처·지자체별 지원금·보조금 모음. 운영 기관별로 신청방법과 자격을 확인하세요.",
                                 idx_items, "target", "index", [], "field", "../")
    html = re.sub(r'<link rel="canonical" href="[^"]*">', f'<link rel="canonical" href="{BASE}/기관/index.html">', html, count=1)
    html = re.sub(r"<p style=\"color:var\(--text-secondary\);margin-top:8px;\">.*?</p>",
                  f'<p style="color:var(--text-secondary);margin-top:8px;">정부 부처·지자체 {len(idx)}곳</p>', html, count=1, flags=re.S)
    html = html.replace('<div class="card-grid" id="cardGrid">', f'<ul style="line-height:2;columns:2;list-style:none;padding:0;">{lis}</ul><div class="card-grid" id="cardGrid" style="display:none;">', 1)
    (OUT / "index.html").write_text(html, encoding="utf-8")
    urls.insert(0, f"{BASE}/기관/index.html")
    n += 1
    for fn in ("index.html", "list.html", "calendar.html"):
        fp = g.DOCS_DIR / fn
        if fp.exists():
            t0 = fp.read_text(encoding="utf-8")
            if "기관/index.html" not in t0:
                t0 = t0.replace('<a href="list.html">전체 목록</a>', '<a href="list.html">전체 목록</a><a href="기관/index.html">기관별 지원금</a>')
                fp.write_text(t0, encoding="utf-8")
    sm = g.DOCS_DIR / "sitemap.xml"
    t = sm.read_text(encoding="utf-8")
    add = "\n".join(f'<url><loc>{u}</loc><changefreq>weekly</changefreq><priority>0.6</priority></url>' for u in urls)
    t = t.replace("</urlset>", add + "\n</urlset>")
    sm.write_text(t, encoding="utf-8")
    print(f"✓ 기관별 허브 페이지 {n}건 생성")
    return n
