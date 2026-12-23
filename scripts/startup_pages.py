# -*- coding: utf-8 -*-
"""K-Startup 창업지원 공고 페이지 — generate_pages.main() 마지막에 호출.

/startup/{공고번호}.html      : 공고 1건 (모집중 + 마감 전체)
/startup/index.html           : 지금 모집 중인 공고 + 지난 공고 찾아보기
/startup/year-{연도}[-pN].html : 연도별 지난 공고
/startup/region-{지역}[-pN].html : 지역별 지난 공고
/sitemap-startup.xml

마감 공고 페이지는 실행 날짜에 따라 내용이 바뀌지 않게 만든다(매일 3만 개가 다시 커밋되면 안 됨).
입력: data/kstartup.json (모집중), data/kstartup_past.json (마감, fetch_data.py 가 생성)
"""
import html as H
import json
import re
from collections import defaultdict
from datetime import date
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).parent.parent
DATA = ROOT / "data"
DOCS = ROOT / "docs"
OUT = DOCS / "startup"
BASE = "https://wooabojopass.wooahouse.com"
PER_PAGE = 100
MIN_PAST = 25000  # 이보다 적으면 수집이 덜 된 것으로 보고 지난 공고는 다시 만들지 않는다

STYLE = """<style>
.su-wrap{max-width:860px;margin:0 auto;padding:20px}
.su-crumb{font-size:13px;color:#6B7280;margin-bottom:14px}.su-crumb a{color:#6B7280}
.su-state{border-radius:14px;padding:18px 20px;margin:0 0 18px;line-height:1.7}
.su-closed{background:#F3F4F6;border:2px solid #9CA3AF;color:#374151}
.su-open{background:#ECFDF5;border:2px solid #10B981;color:#065F46}
.su-state b{font-size:19px;display:block}
.su-badge{display:inline-block;padding:3px 10px;border-radius:999px;font-size:12px;font-weight:700;margin-right:6px;background:#EEF2FF;color:#3730A3}
.su-badge.x{background:#4B5563;color:#fff}.su-badge.o{background:#10B981;color:#fff}
.su-wrap h1{font-size:clamp(20px,4vw,27px);line-height:1.4;margin:8px 0 14px}
.su-card{background:#fff;border:1px solid #E5E7EB;border-radius:14px;padding:18px 20px;margin:0 0 16px}
.su-card h2{font-size:16px;margin:0 0 10px}
.su-text{white-space:pre-wrap;line-height:1.85;font-size:15px;word-break:keep-all;overflow-wrap:anywhere}
.su-kv{display:grid;grid-template-columns:110px 1fr;gap:6px 12px;font-size:14px;margin:0}
.su-kv dt{color:#6B7280}.su-kv dd{margin:0;overflow-wrap:anywhere}
.su-btn{display:inline-block;padding:12px 18px;border-radius:10px;font-weight:700;text-decoration:none;background:#0D9488;color:#fff;margin:4px 6px 0 0}
.su-btn.g{background:#fff;color:#374151;border:1px solid #D1D5DB}
.su-list{list-style:none;padding:0;margin:0}
.su-list li{padding:10px 0;border-bottom:1px solid #F3F4F6;font-size:14px;line-height:1.6}
.su-list a{color:#111827;text-decoration:none;font-weight:600}.su-list small{display:block;color:#6B7280}
.su-chips a{display:inline-block;padding:6px 12px;border:1px solid #E5E7EB;border-radius:999px;margin:0 6px 8px 0;font-size:13px;text-decoration:none;color:#374151;background:#fff}
.su-chips a.on{background:#111827;color:#fff;border-color:#111827}
.su-ad{margin:18px 0}.su-ad span{display:block;text-align:center;font-size:11px;color:#9CA3AF}
.su-note{font-size:12px;color:#6B7280;line-height:1.7}
@media(max-width:600px){.su-kv{grid-template-columns:88px 1fr}}
</style>"""


def e(s):
    return H.escape(str(s or ""), quote=True)


def fmt(d):
    d = re.sub(r"\D", "", str(d or ""))[:8]
    return f"{d[:4]}.{d[4:6]}.{d[6:8]}" if len(d) == 8 else ""


MIN_TEXT = 80  # 설명 글이 이보다 짧은 마감 공고는 색인에서 뺀다


def plain(s):
    """공고문에 섞인 HTML 태그 제거"""
    s = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr)>", "\n", str(s or ""))
    return re.sub(r"</?[a-zA-Z][^>]*>", "", s).strip()


def thin(it):
    n = sum(len(str(it.get(k) or "")) for k in ("content", "support_content", "target_detail", "exclude"))
    return not it.get("open") and n < MIN_TEXT


def year_of(it):
    for k in ("apply_end", "apply_start"):
        d = re.sub(r"\D", "", str(it.get(k) or ""))[:4]
        if len(d) == 4:
            return d
    return "기타"


def period(it):
    s, x = fmt(it.get("apply_start")), fmt(it.get("apply_end"))
    if s and x:
        return f"{s} ~ {x}"
    return x and f"~ {x}" or s and f"{s} ~" or "공고문 확인"


def series_key(it):
    s = re.sub(r"(19|20)\d{2}\s*년?도?|제?\s*\d+\s*[차기회]|\s+", "", str(it.get("series") or ""))
    return s if len(s) >= 6 else ""


def clip(s, n):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def ad(slot="7080296704"):
    return (f'<div class="su-ad"><span>광고</span><ins class="adsbygoogle" style="display:block;width:100%" data-ad-client="ca-pub-6464921081676309" '
            f'data-ad-slot="{slot}" data-ad-format="auto" data-full-width-responsive="true"></ins><script>(adsbygoogle = window.adsbygoogle || []).push({{}});</script></div>')


def shell(title, desc, canonical, body, noindex=False):
    robots = '<meta name="robots" content="noindex,follow">\n' if noindex else ""
    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{e(title)} | bojopass</title>
<meta name="description" content="{e(desc)}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="bojopass">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{canonical}">
<meta property="og:image" content="{BASE}/og.png">
<link rel="canonical" href="{canonical}">
{robots}<meta name="naver-site-verification" content="91dbbf71972f6384211039124b0cf0505300345a" />
<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-6464921081676309" crossorigin="anonymous"></script>
<script async src="https://www.googletagmanager.com/gtag/js?id=G-9ZGENFSXWC"></script>
<script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments);}}gtag('js',new Date());gtag('config','G-9ZGENFSXWC');</script>
<link rel="stylesheet" href="../css/style.css">
{STYLE}
</head>
<body>
<header class="header"><div class="header-inner"><a href="../index.html" class="logo">bojo<span>pass</span></a><nav class="header-nav"><a href="../list.html">전체 목록</a><a href="index.html">창업지원 공고</a></nav></div></header>
<script src="../js/wooa-sites-bar.js"></script>
<script src="../js/ad-dev-placeholder.js"></script>
<main class="su-wrap">
{body}
<p class="su-note">출처: 창업진흥원 K-Startup 사업공고(공공데이터포털). 공고 내용은 수집 시점 기준이며 정정 공고로 바뀔 수 있으니 반드시 원문을 확인하세요. 정정·삭제 요청: wooahouse02@gmail.com</p>
</main>
<footer class="footer"><div class="footer-inner"><div class="footer-top"><div><div class="footer-logo">bojo<span>pass</span></div><p class="footer-desc">정부지원금 및 복지혜택 정보를 쉽고 빠르게.</p></div><div class="footer-links"><a href="../list.html">전체 목록</a><a href="index.html">창업지원 공고</a><a href="../privacy.html">개인정보처리방침</a></div></div><div class="footer-bottom"><p>© bojopass</p></div></div></footer>
</body>
</html>
"""


def write(path, text):
    """LF 고정 + 내용이 같으면 건드리지 않음"""
    data = text.encode("utf-8", "replace")
    if path.exists() and path.read_bytes() == data:
        return
    path.write_bytes(data)


def from_open(x):
    """kstartup.json 항목 → 공통 형태"""
    cond = (x.get("conditions") or [{}])[0]
    return {
        "sn": x["sn"], "name": x.get("name"), "series": x.get("series"), "content": x.get("summary"), "support_content": "",
        "agency": x.get("dept"), "inst": x.get("ministry"), "dept": "", "category": x.get("category"), "region": x.get("region"),
        "apply_start": x.get("apply_start"), "apply_end": x.get("apply_end"), "target": "", "years": "",
        "age": "", "target_detail": cond.get("target_detail"), "exclude": cond.get("exclude"), "url": x.get("url"),
        "apply_url": x.get("online_apply_url"), "target_summary": x.get("target_summary"), "open": True,
    }


def row(it):
    state = "접수 중" if it.get("open") else "마감"
    meta = " · ".join(v for v in (e(it.get("agency")), e(it.get("region")), e(it.get("category"))) if v)
    return f'<li><a href="{it["sn"]}.html"><span class="su-badge {"o" if it.get("open") else "x"}">{state}</span>{e(it["name"])}</a><small>{meta} · 접수 {period(it)}</small></li>'


def detail(it, older_series, older_agency):
    sn, name = it["sn"], it["name"]
    y = year_of(it)
    end = fmt(it.get("apply_end"))
    canonical = f"{BASE}/startup/{sn}.html"
    opened = it.get("open")
    if opened:
        title = f"{name} 모집공고·지원대상·신청방법"
        desc = clip(f"{it.get('agency') or ''} {name} 접수 {period(it)}. {it.get('content') or ''}", 150)
        end8 = re.sub(r"\D", "", str(it.get("apply_end") or ""))[:8]
        state = (f'<div class="su-state su-open" id="suState" data-end="{end8}"><b>접수 중인 공고입니다</b>접수 기간 {period(it)}</div>'
                 '<script>(function(){var s=document.getElementById("suState"),e=s.dataset.end,d=new Date(Date.now()+324e5).toISOString().slice(0,10).replace(/-/g,"");'
                 'if(e.length===8&&d>e){s.className="su-state su-closed";s.innerHTML="<b>마감된 공고입니다</b>접수 기간이 끝나 지금은 신청할 수 없습니다.";'
                 'var b=document.getElementById("suApply");if(b)b.style.display="none";}})();</script>')
    else:
        title = f"[마감] {name} ({y}년 공고)" if y != "기타" else f"[마감] {name}"
        desc = clip(f"마감된 공고입니다{f'(접수 종료 {end})' if end else ''}. {it.get('agency') or ''} {name}의 지원대상과 지원내용 기록. {it.get('content') or ''}", 150)
        state = (f'<div class="su-state su-closed"><b>마감된 공고입니다</b>{f"{end}에 접수가 끝났습니다. " if end else "접수가 끝났습니다. "}지금은 신청할 수 없으며, 아래 내용은 당시 공고 기록입니다.</div>')

    badges = f'<span class="su-badge {"o" if opened else "x"}">{"접수 중" if opened else "마감"}</span>'
    for v in (it.get("category"), it.get("region")):
        if v:
            badges += f'<span class="su-badge">{e(v)}</span>'

    body = [f'<nav class="su-crumb"><a href="../index.html">홈</a> › <a href="index.html">창업지원 공고</a>' +
            (f' › <a href="year-{y}.html">{y}년 지난 공고</a>' if not opened and y != "기타" else "") + '</nav>',
            f"<div>{badges}</div><h1>{e(name)}</h1>", state]

    kv = [("접수 기간", period(it)), ("주관기관", it.get("agency")), ("기관 구분", it.get("inst")), ("담당부서", it.get("dept")),
          ("지원 분야", it.get("category")), ("지역", it.get("region")), ("통합 사업명", it.get("series"))]
    body.append('<div class="su-card"><h2>공고 요약</h2><dl class="su-kv">' +
                "".join(f"<dt>{k}</dt><dd>{e(v)}</dd>" for k, v in kv if v) + "</dl></div>")

    if it.get("content"):
        body.append(f'<div class="su-card"><h2>사업 개요</h2><div class="su-text">{e(it["content"])}</div></div>')
    if it.get("support_content") and it["support_content"] != it.get("content"):
        body.append(f'<div class="su-card"><h2>지원 내용</h2><div class="su-text">{e(it["support_content"])}</div></div>')

    tkv = [("대상 유형", it.get("target") or it.get("target_summary")), ("업력", it.get("years")), ("연령", it.get("age"))]
    tbl = "".join(f"<dt>{k}</dt><dd>{e(v)}</dd>" for k, v in tkv if v)
    if tbl or it.get("target_detail"):
        body.append('<div class="su-card"><h2>지원 대상</h2>' + (f'<dl class="su-kv">{tbl}</dl>' if tbl else "") +
                    (f'<div class="su-text" style="margin-top:10px">{e(it["target_detail"])}</div>' if it.get("target_detail") else "") + "</div>")
    if it.get("exclude"):
        body.append(f'<div class="su-card"><h2>제외 대상</h2><div class="su-text">{e(it["exclude"])}</div></div>')

    btns = ""
    if opened:
        u = it.get("apply_url") or it.get("url")
        if u and str(u).startswith("http"):
            btns += f'<a class="su-btn" id="suApply" href="{e(u)}" rel="nofollow noopener">신청 페이지로 이동 →</a>'
    if str(it.get("url") or "").startswith("http"):
        btns += f'<a class="su-btn g" href="{e(it["url"])}" rel="nofollow noopener">K-Startup 공고 원문 보기</a>'
    if not opened:
        btns += '<a class="su-btn" href="index.html">지금 접수 중인 창업지원 보기 →</a>'
    body.append(f"<div>{btns}</div>")
    body.append(ad())

    if older_series:
        body.append('<div class="su-card"><h2>같은 사업의 이전 공고</h2><ul class="su-list">' + "".join(row(o) for o in older_series) + "</ul></div>")
    if older_agency:
        body.append(f'<div class="su-card"><h2>{e(it.get("agency"))}의 이전 공고</h2><ul class="su-list">' + "".join(row(o) for o in older_agency) + "</ul></div>")
    chips = ""
    if y != "기타":
        chips += f'<a href="year-{y}.html">{y}년 공고 모아보기</a>'
    if it.get("region"):
        chips += f'<a href="region-{quote(slug(it["region"]))}.html">{e(it["region"])} 지역 공고</a>'
    if chips:
        body.append(f'<div class="su-chips">{chips}</div>')
    body.append(ad("1419180025"))
    return shell(title, desc, canonical, "\n".join(body), thin(it))


def slug(s):
    return re.sub(r"[^\w가-힣]+", "-", str(s)).strip("-") or "etc"


def listing(prefix, label, items, nav):
    """items 는 공고번호 오름차순 → 새 공고는 마지막 쪽에만 붙는다"""
    pages = max(1, (len(items) + PER_PAGE - 1) // PER_PAGE)
    names = []
    for i in range(pages):
        fn = f"{prefix}.html" if i == 0 else f"{prefix}-p{i + 1}.html"
        names.append(fn)
    for i, fn in enumerate(names):
        chunk = items[i * PER_PAGE:(i + 1) * PER_PAGE]
        pager = "".join(f'<a href="{quote(n)}" class="{"on" if n == fn else ""}">{j + 1}</a>' for j, n in enumerate(names)) if pages > 1 else ""
        suffix = f" ({i + 1}쪽)" if i else ""
        body = [f'<nav class="su-crumb"><a href="../index.html">홈</a> › <a href="index.html">창업지원 공고</a> › {e(label)}</nav>',
                f"<h1>{e(label)} 창업지원 지난 공고{suffix}</h1>",
                '<div class="su-state su-closed"><b>마감된 공고 목록입니다</b>지금 신청할 수 있는 공고는 <a href="index.html">접수 중 목록</a>에서 확인하세요.</div>',
                nav, ad(), '<div class="su-card"><ul class="su-list">' + "".join(row(x) for x in chunk) + "</ul></div>",
                f'<div class="su-chips">{pager}</div>', ad("1419180025")]
        write(OUT / fn, shell(f"{label} 창업지원 지난 공고 모음{suffix}", f"{label} K-Startup 창업지원 지난 공고 {len(items)}건의 지원대상·지원내용·접수기간 기록.",
                              f"{BASE}/startup/{quote(fn)}", "\n".join(body)))
    return names


def stub_old_pages(items, all_items):
    """예전에 /jiwon/{이름}.html 로 만든 K-Startup 페이지를 새 주소로 연결 (마감 뒤에도 D-day가 남아 있던 문제)"""
    import generate_pages as g
    keep = {x.get("slug") for x in (all_items or []) if x.get("source") != "kstartup"}
    by_slug = {}
    for it in sorted(items, key=lambda x: (bool(x.get("open")), x["sn"])):
        by_slug[g.slugify(it["name"])] = it
    n = 0
    mark = 'detail-hero-tag">창업지원(K-Startup)'
    for fp in (DOCS / "jiwon").glob("*.html"):
        it = by_slug.get(fp.stem)
        if not it or fp.stem in keep:
            continue
        if mark not in fp.read_text(encoding="utf-8", errors="ignore"):
            continue
        url = f"{BASE}/startup/{it['sn']}.html"
        write(fp, f'<!DOCTYPE html><html lang="ko"><head><meta charset="UTF-8"><title>{e(it["name"])} | bojopass</title>'
                  f'<link rel="canonical" href="{url}"><meta http-equiv="refresh" content="0; url={url}"></head>'
                  f'<body><p><a href="{url}">{e(it["name"])} 공고 페이지로 이동</a></p></body></html>\n')
        n += 1
    return n


def inject_links():
    for fn in ("index.html", "list.html", "calendar.html"):
        fp = DOCS / fn
        if not fp.exists():
            continue
        t = fp.read_bytes().decode("utf-8")
        if "startup/index.html" in t or '<a href="list.html">전체 목록</a>' not in t:
            continue
        t = t.replace('<a href="list.html">전체 목록</a>', '<a href="list.html">전체 목록</a><a href="startup/index.html">창업지원 공고</a>')
        fp.write_bytes(t.encode("utf-8"))


def run(all_items=None):
    open_file, past_file = DATA / "kstartup.json", DATA / "kstartup_past.json"
    if not open_file.exists():
        return
    opened = [from_open(x) for x in json.loads(open_file.read_text(encoding="utf-8")) if x.get("sn")]
    past = json.loads(past_file.read_text(encoding="utf-8")) if past_file.exists() else []
    full = len(past) >= MIN_PAST
    if not full:
        print(f"  [경고] 지난 공고 {len(past)}건뿐 — 지난 공고·목록 페이지는 다시 만들지 않음")
        past = []
    open_sn = {x["sn"] for x in opened}
    items = opened + [x for x in past if x["sn"] not in open_sn]
    items.sort(key=lambda x: x["sn"])
    for it in items:
        for k in ("content", "support_content", "target_detail", "exclude"):
            it[k] = plain(it.get(k))
    OUT.mkdir(parents=True, exist_ok=True)

    by_series, by_agency = defaultdict(list), defaultdict(list)
    for it in items:
        sk, ag = series_key(it), it.get("agency") or ""
        older_series = by_series[sk][-8:][::-1] if sk else []
        seen = {o["sn"] for o in older_series}
        older_agency = [o for o in by_agency[ag][-12:][::-1] if o["sn"] not in seen][:6] if ag else []
        # 이전 공고는 전부 '마감' 표시가 맞아야 하므로 모집중 항목은 목록에서 뺀다
        write(OUT / f"{it['sn']}.html", detail(it, [o for o in older_series if not o.get("open")], [o for o in older_agency if not o.get("open")]))
        if sk:
            by_series[sk].append(it)
        if ag:
            by_agency[ag].append(it)

    if full:
        years, regions = defaultdict(list), defaultdict(list)
        for it in items:
            if it.get("open"):
                continue
            years[year_of(it)].append(it)
            if it.get("region"):
                regions[it["region"]].append(it)
        ynav = "".join(f'<a href="year-{y}.html">{y}년 ({len(v):,})</a>' for y, v in sorted(years.items(), reverse=True) if y != "기타")
        rnav = "".join(f'<a href="region-{quote(slug(r))}.html">{e(r)} ({len(v):,})</a>' for r, v in sorted(regions.items(), key=lambda kv: -len(kv[1])) if len(v) >= 20)
        hubs = []
        for y, v in years.items():
            if y != "기타":
                hubs += listing(f"year-{y}", f"{y}년", v, "")
        for r, v in regions.items():
            hubs += listing(f"region-{slug(r)}", r, v, "")

        cur = sorted(opened, key=lambda x: (str(x.get("apply_end") or "99999999"), x["sn"]))
        total_past = sum(len(v) for v in years.values())
        body = ['<nav class="su-crumb"><a href="../index.html">홈</a> › 창업지원 공고</nav>',
                "<h1>창업지원 사업공고 — 접수 중 공고와 지난 공고</h1>",
                f'<p class="su-note">K-Startup 사업공고 기준 접수 중 {len(cur):,}건, 지난 공고 {total_past:,}건. 매일 자동 갱신합니다.</p>',
                ad(),
                f'<div class="su-card"><h2>지금 접수 중 ({len(cur):,}건, 마감 빠른 순)</h2><ul class="su-list">' + "".join(row(x) for x in cur) + "</ul></div>",
                f'<div class="su-card"><h2>연도별 지난 공고 (마감)</h2><div class="su-chips">{ynav}</div></div>',
                f'<div class="su-card"><h2>지역별 지난 공고 (마감)</h2><div class="su-chips">{rnav}</div></div>',
                ad("1419180025")]
        write(OUT / "index.html", shell("창업지원 사업공고 모음 — 접수 중·마감 공고", f"K-Startup 창업지원 접수 중 공고 {len(cur):,}건과 지난 공고 {total_past:,}건을 연도·지역별로 확인하세요.",
                                        f"{BASE}/startup/index.html", "\n".join(body)))

        urls = [f"<url><loc>{BASE}/startup/index.html</loc></url>"]
        urls += [f"<url><loc>{BASE}/startup/{quote(n)}</loc></url>" for n in sorted(hubs)]
        for it in items:
            if thin(it):
                continue
            d = re.sub(r"\D", "", str(it.get("apply_end") or ""))[:8]
            mod = f"<lastmod>{d[:4]}-{d[4:6]}-{d[6:]}</lastmod>" if len(d) == 8 and not it.get("open") and d <= date.today().strftime("%Y%m%d") else ""
            urls.append(f"<url><loc>{BASE}/startup/{it['sn']}.html</loc>{mod}</url>")
        write(DOCS / "sitemap-startup.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "\n".join(urls) + "\n</urlset>\n")
        rb = DOCS / "robots.txt"
        t = rb.read_bytes().decode("utf-8") if rb.exists() else "User-agent: *\nAllow: /\n"
        if "sitemap-startup.xml" not in t:
            rb.write_bytes((t.rstrip("\n") + f"\nSitemap: {BASE}/sitemap-startup.xml\n").encode("utf-8"))

    n = stub_old_pages(items, all_items)
    inject_links()
    (DOCS / ".nojekyll").touch()
    print(f"✓ 창업지원 공고 페이지 {len(items)}건 (접수 중 {len(opened)}), 예전 주소 연결 {n}건")


if __name__ == "__main__":
    run(None)
