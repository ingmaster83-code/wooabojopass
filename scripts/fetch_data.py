"""
fetch_data.py — 공공데이터 API 수집 스크립트
- 행정안전부 혜택알리미 (중앙부처 지원금)
- 한국사회보장정보원 지자체복지서비스
"""

import os
import json
import html
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from datetime import datetime

import sys
import requests
from dotenv import load_dotenv

# ── 환경변수 로드 ──────────────────────────────────────────
load_dotenv(Path(__file__).parent.parent / ".env")
API_KEY = os.environ.get("API_KEY", "")
if not API_KEY:
    raise SystemExit("API_KEY 환경변수가 설정되지 않았습니다.")

# ── 경로 설정 ──────────────────────────────────────────────
ROOT = Path(__file__).parent.parent
DATA_DIR = ROOT / "data"
DETAIL_DIR = DATA_DIR / "detail"
DATA_DIR.mkdir(exist_ok=True)
DETAIL_DIR.mkdir(exist_ok=True)

# ── 기존 데이터 로드 (증분 업데이트용) ───────────────────
def load_existing(path):
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return []

def existing_ids(items):
    return {str(item.get("id", "")) for item in items}

# ── 공통 유틸 ──────────────────────────────────────────────
def get_json(url, params, retry=3):
    for attempt in range(retry):
        try:
            r = requests.get(url, params=params, timeout=15)
            r.raise_for_status()
            return r.json()
        except Exception as e:
            print(f"  [재시도 {attempt+1}/{retry}] {e}")
            time.sleep(1)
    return None

def get_xml(url, params, retry=3):
    for attempt in range(retry):
        try:
            r = requests.get(url, params=params, timeout=15)
            r.raise_for_status()
            return ET.fromstring(r.content)
        except Exception as e:
            print(f"  [재시도 {attempt+1}/{retry}] {e}")
            time.sleep(1)
    return None

def save_json(path, data):
    """기존 파일 보존 — 데이터 없으면 덮어쓰지 않음 (API 실패시 데이터 유실 방지)"""
    if not data:
        print(f"  [경고] 데이터 없음 — {path.name} 유지")
        return
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

# ══════════════════════════════════════════════════════════
# 1. 행정안전부 혜택알리미 (중앙부처)
# ══════════════════════════════════════════════════════════

CENTRAL_LIST_URL   = "https://api.odcloud.kr/api/gov24/v3/serviceList"
CENTRAL_DETAIL_URL = "https://api.odcloud.kr/api/gov24/v3/serviceDetail"
CENTRAL_COND_URL   = "https://api.odcloud.kr/api/gov24/v3/supportConditions"

def fetch_central_list():
    """전체 중앙부처 지원금 목록 수집 (페이지 순회)"""
    print("\n[중앙부처] 목록 수집 시작...")
    all_items = []
    page = 1
    per_page = 100

    while True:
        params = {
            "page": page,
            "perPage": per_page,
            "serviceKey": API_KEY,
        }
        data = get_json(CENTRAL_LIST_URL, params)
        if not data:
            print(f"  페이지 {page} 호출 실패, 중단")
            break

        items = data.get("data", [])
        total = data.get("totalCount", 0)
        print(f"  페이지 {page} — {len(items)}건 (전체 {total}건)")

        for item in items:
            all_items.append({
                "source": "central",
                "id": str(item.get("서비스ID", "")),
                "name": item.get("서비스명", ""),
                "summary": item.get("서비스목적요약", ""),
                "dept": item.get("소관기관명", ""),
                "ministry": item.get("소관부처명", ""),
                "apply_start": item.get("신청기한시작일", ""),
                "apply_end": item.get("신청기한종료일", ""),
                "apply_type": item.get("신청방법", ""),
                "support_type": item.get("지원유형", ""),
                "target_summary": item.get("지원대상", ""),
                "amount_summary": item.get("지원내용", ""),
                "categories": item.get("서비스분야", ""),
                "life_cycle": item.get("생애주기", ""),
                "url": item.get("신청사이트URL", ""),
            })

        if page * per_page >= total:
            break
        page += 1
        time.sleep(0.5)

    print(f"  ✓ 중앙부처 목록 총 {len(all_items)}건")
    return all_items


def fetch_central_detail(service_id):
    """단일 서비스 상세 + 지원조건 수집"""
    detail = {}
    cond = {}

    # 상세 (cond 필터로 서비스ID 정확히 매칭)
    data = get_json(CENTRAL_DETAIL_URL, {
        "page": 1, "perPage": 1,
        "serviceKey": API_KEY,
        "cond[서비스ID::EQ]": service_id,
    })
    if data and data.get("data"):
        items = data["data"] if isinstance(data["data"], list) else [data["data"]]
        d = next((x for x in items if str(x.get("서비스ID", "")) == str(service_id)), items[0] if items else None)
        if d:
            detail = {
                "apply_detail": d.get("신청방법", ""),
                "support_detail": d.get("지원내용", ""),
                "documents": d.get("구비서류", ""),
                "contact": d.get("문의처", ""),
                "contact_tel": d.get("대표전화번호", ""),
                "online_apply_url": d.get("온라인신청사이트URL", ""),
            }
    time.sleep(0.5)

    # 지원조건 (cond 필터로 서비스ID 정확히 매칭)
    data2 = get_json(CENTRAL_COND_URL, {
        "page": 1, "perPage": 10,
        "serviceKey": API_KEY,
        "cond[서비스ID::EQ]": service_id,
    })
    if data2 and data2.get("data"):
        items = data2["data"] if isinstance(data2["data"], list) else [data2["data"]]
        cond = {
            "conditions": [
                {
                    "age_min": c.get("연령최솟값", ""),
                    "age_max": c.get("연령최댓값", ""),
                    "income_criteria": c.get("소득기준", ""),
                    "income_pct": c.get("기준중위소득퍼센트", ""),
                    "property_criteria": c.get("재산기준", ""),
                    "target_detail": c.get("지원대상상세", ""),
                    "exclude": c.get("제외대상", ""),
                }
                for c in items
            ]
        }
    time.sleep(0.5)

    return {**detail, **cond}


# ══════════════════════════════════════════════════════════
# 2. 한국사회보장정보원 지자체복지서비스
# ══════════════════════════════════════════════════════════

LOCAL_LIST_URL   = "https://apis.data.go.kr/B554287/LocalGovernmentWelfareInformations/LcgvWelfarelist"
LOCAL_DETAIL_URL = "https://apis.data.go.kr/B554287/LocalGovernmentWelfareInformations/LcgvWelfaredetailed"

def xml_text(root, tag, default=""):
    el = root.find(f".//{tag}")
    return el.text.strip() if el is not None and el.text else default

def fetch_local_list():
    """전체 지자체 지원금 목록 수집"""
    print("\n[지자체] 목록 수집 시작...")
    all_items = []
    page = 1
    per_page = 100

    while True:
        params = {
            "serviceKey": API_KEY,
            "pageNo": page,
            "numOfRows": per_page,
        }
        root = get_xml(LOCAL_LIST_URL, params)
        if root is None:
            print(f"  페이지 {page} 호출 실패, 중단")
            break

        items = root.findall(".//servList")
        total_el = root.find(".//totalCount")
        total = int(total_el.text) if total_el is not None and total_el.text else 0
        print(f"  페이지 {page} — {len(items)}건 (전체 {total}건)")

        for item in items:
            t = lambda tag: xml_text(item, tag)
            all_items.append({
                "source": "local",
                "id": t("servId"),
                "name": t("servNm"),
                "summary": t("servDgst"),
                "dept": t("intrsAgId"),        # 관심기관ID
                "ministry": t("jurMnofNm"),    # 소관부처명
                "region": t("sigunguNm"),       # 시군구명
                "apply_start": t("aplyBgngDt"),
                "apply_end": t("aplyEndDt"),
                "apply_type": t("aplyMthdCd"),
                "support_type": t("sprtCyclCd"),
                "target_summary": t("trgterIndvdlNm"),
                "amount_summary": t("servDgst"),
                "categories": t("lifeNmArray"),
                "life_cycle": t("lifeNmArray"),
                "url": t("siteAddr"),
            })

        if page * per_page >= total:
            break
        page += 1
        time.sleep(0.5)

    print(f"  ✓ 지자체 목록 총 {len(all_items)}건")
    return all_items


def fetch_local_detail(serv_id):
    """단일 지자체 서비스 상세 수집"""
    params = {"serviceKey": API_KEY, "servId": serv_id}
    root = get_xml(LOCAL_DETAIL_URL, params)
    if root is None:
        return {}
    t = lambda tag: xml_text(root, tag)
    return {
        "support_detail": t("servDgst"),
        "apply_detail": t("aplyMthdCd"),
        "documents": t("rfrnCn"),
        "contact": t("rprsCtadr"),
        "contact_tel": t("rprsCtadr"),
        "online_apply_url": t("siteAddr"),
        "conditions": [{
            "age_min": t("minAge"),
            "age_max": t("maxAge"),
            "income_criteria": t("incmCritCn"),
            "target_detail": t("trgterIndvdlNm"),
            "exclude": "",
        }],
    }


# ══════════════════════════════════════════════════════════
# 3. 중소벤처기업부 기업마당(bizinfo) 지원사업 공고
#    (목록 응답에 상세 항목이 전부 포함돼 있어 별도 상세 조회 불필요.
#     "당해년도" 진행중인 공고만 제공 — 과거 이력 없음.)
# ══════════════════════════════════════════════════════════

import re as _re

BIZ_LIST_URL = "https://apis.data.go.kr/1421000/bizinfo/pblancBsnsService"

def strip_html(s):
    if not s:
        return ""
    s = _re.sub(r"<[^>]+>", " ", s)
    s = s.replace("&nbsp;", " ")
    return _re.sub(r"\s+", " ", s).strip()

def split_period(period_str):
    """'2026-09-01 ~ 2026-10-02' -> (시작일, 종료일)"""
    if not period_str or "~" not in period_str:
        return "", ""
    start, _, end = period_str.partition("~")
    return start.strip(), end.strip()

def fetch_biz_list():
    """전체 중소기업 지원사업 공고 수집 (페이지 순회, 상세 포함)"""
    print("\n[기업지원사업] 목록 수집 시작...")
    all_items = []
    page = 1
    per_page = 100

    while True:
        params = {"serviceKey": API_KEY, "pageNo": page, "numOfRows": per_page}
        root = get_xml(BIZ_LIST_URL, params)
        if root is None:
            print(f"  페이지 {page} 호출 실패, 중단")
            break

        items = root.findall(".//item")
        total_el = root.find(".//totalCount")
        total = int(total_el.text) if total_el is not None and total_el.text else 0
        print(f"  페이지 {page} — {len(items)}건 (전체 {total}건)")

        for item in items:
            t = lambda tag: xml_text(item, tag)
            apply_start, apply_end = split_period(t("reqstBeginEndDe"))
            summary = strip_html(t("bsnsSumryCn"))
            all_items.append({
                "source": "biz",
                "id": t("pblancId"),
                "name": t("pblancNm"),
                "summary": summary,
                "dept": t("jrsdInsttNm"),          # 소관기관(지자체/부처)
                "ministry": t("excInsttNm"),        # 수행기관
                "apply_start": apply_start,
                "apply_end": apply_end,
                "apply_type": "",
                "apply_detail": strip_html(t("reqstMthPapersCn")),
                "support_type": t("pldirSportRealmLclasCodeNm"),
                "target_summary": t("trgetNm"),
                "amount_summary": summary,
                "support_detail": summary,
                "categories": t("hashtags") + " " + t("pldirSportRealmLclasCodeNm"),
                "life_cycle": "",
                "contact": t("refrncNm"),
                "url": t("pblancUrl"),
                "online_apply_url": t("rceptEngnHmpgUrl") or t("pblancUrl"),
                "conditions": [],
                "documents": "",
            })

        if page * per_page >= total or not items:
            break
        page += 1
        time.sleep(0.3)

    print(f"  ✓ 기업지원사업 목록 총 {len(all_items)}건")
    return all_items


# ══════════════════════════════════════════════════════════
# 4. 온통청년(youthcenter.go.kr) 청년정책API
#    - data.go.kr이 아니라 온통청년 자체 회원가입+마이페이지 발급 인증키 필요
#      (YOUTH_API_KEY 환경변수). 목록 응답에 상세 항목 전부 포함됨.
# ══════════════════════════════════════════════════════════

YOUTH_API_KEY = os.environ.get("YOUTH_API_KEY", "")
YOUTH_LIST_URL = "https://www.youthcenter.go.kr/go/ythip/getPlcy"

def fetch_youth_list():
    if not YOUTH_API_KEY:
        print("\n[청년정책] YOUTH_API_KEY 없음 — 건너뜀")
        return []
    print("\n[청년정책] 목록 수집 시작...")
    all_items = []
    page = 1
    per_page = 100

    while True:
        params = {"apiKeyNm": YOUTH_API_KEY, "pageNum": page, "pageSize": per_page, "rtnType": "json"}
        data = get_json(YOUTH_LIST_URL, params)
        if data is None or data.get("resultCode") != 200:
            print(f"  페이지 {page} 호출 실패, 중단 — {data}")
            break

        result = data.get("result", {})
        items = result.get("youthPolicyList", [])
        total = result.get("pagging", {}).get("totCount", 0)
        print(f"  페이지 {page} — {len(items)}건 (전체 {total}건)")

        for it in items:
            g = lambda k: (it.get(k) or "")
            apply_start, apply_end = split_period(g("aplyYmd"))
            age_min, age_max = g("sprtTrgtMinAge"), g("sprtTrgtMaxAge")
            has_age = g("sprtTrgtAgeLmtYn") == "Y" and (age_min not in ("", "0") or age_max not in ("", "0"))
            target_detail = g("addAplyQlfcCndCn")
            exclude = g("ptcpPrpTrgtCn")
            conditions = []
            if has_age or target_detail or exclude:
                conditions.append({
                    "age_min": age_min if has_age and age_min not in ("", "0") else "",
                    "age_max": age_max if has_age and age_max not in ("", "0") else "",
                    "target_detail": target_detail,
                    "exclude": exclude,
                })

            all_items.append({
                "source": "youth",
                "id": "youth-" + g("plcyNo"),
                "name": g("plcyNm"),
                "summary": g("plcyExplnCn"),
                "dept": g("sprvsnInstCdNm"),
                "ministry": g("operInstCdNm"),
                "apply_start": apply_start,
                "apply_end": apply_end,
                "apply_type": "",
                "apply_detail": g("plcyAplyMthdCn"),
                "support_type": g("lclsfNm"),
                "target_summary": f"청년 {g('mclsfNm')} {g('plcyKywdNm')}".strip(),
                "amount_summary": g("plcySprtCn"),
                "support_detail": g("plcySprtCn"),
                "categories": f"청년정책 {g('lclsfNm')} {g('mclsfNm')} {g('plcyKywdNm')}".strip(),
                "life_cycle": "청년",
                "contact": g("sprvsnInstPicNm"),
                "url": g("refUrlAddr1") or g("aplyUrlAddr"),
                "online_apply_url": g("aplyUrlAddr") or g("refUrlAddr1"),
                "conditions": conditions,
                "documents": g("sbmsnDcmntCn"),
            })

        if page * per_page >= total or not items:
            break
        page += 1
        time.sleep(0.2)

    print(f"  ✓ 청년정책 목록 총 {len(all_items)}건")
    return all_items


# ══════════════════════════════════════════════════════════
# 5. 창업진흥원 K-Startup 통합공고 조회서비스
#    (모집중은 kstartup.json, 마감된 3만여 건은 kstartup_past.json — 둘 다 startup/{sn}.html 페이지가 된다)
# ══════════════════════════════════════════════════════════

KSTARTUP_LIST_URL = "https://apis.data.go.kr/B552735/kisedKstartupService01/getAnnouncementInformation01"

def _clean(v):
    s = str(v or "")
    s = html.unescape(html.unescape(s))
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    return s.strip()


def fetch_kstartup_list():
    """(모집중 목록, 마감 목록, 끝까지 받았는지) 반환"""
    print("\n[K-Startup] 목록 수집 시작...")
    open_items, past_items = [], []
    seen = set()
    page = 1
    per_page = 100
    complete = False

    while True:
        params = {"serviceKey": API_KEY, "page": page, "perPage": per_page, "returnType": "json"}
        data = get_json(KSTARTUP_LIST_URL, params)
        if data is None or "data" not in data:
            print(f"  페이지 {page} 호출 실패, 중단")
            break

        items = data.get("data", [])
        total = data.get("totalCount", 0)
        if page % 25 == 1:
            print(f"  페이지 {page} — {len(items)}건 (전체 {total}건)")

        for it in items:
            g = lambda k: _clean(it.get(k))
            sn = g("pbanc_sn")
            if not sn.isdigit() or sn in seen or not g("biz_pbanc_nm"):
                continue
            seen.add(sn)
            apply_start = g("pbanc_rcpt_bgng_dt")
            apply_end = g("pbanc_rcpt_end_dt")
            if g("rcrt_prgs_yn") != "Y":
                past_items.append({
                    "sn": int(sn),
                    "name": g("biz_pbanc_nm"),
                    "series": g("intg_pbanc_biz_nm"),
                    "content": g("pbanc_ctnt"),
                    "support_content": g("support_ctnt"),
                    "agency": g("pbanc_ntrp_nm"),
                    "inst": g("sprv_inst"),
                    "dept": g("biz_prch_dprt_nm"),
                    "category": g("supt_biz_clsfc"),
                    "region": g("supt_regin"),
                    "apply_start": apply_start,
                    "apply_end": apply_end,
                    "target": g("aply_trgt"),
                    "years": g("biz_enyy"),
                    "age": g("biz_trgt_age"),
                    "target_detail": g("aply_trgt_ctnt"),
                    "exclude": g("aply_excl_trgt_ctnt"),
                    "url": g("detl_pg_url"),
                })
                continue
            target_detail = g("aply_trgt_ctnt")
            exclude = g("aply_excl_trgt_ctnt")
            open_items.append({
                "source": "kstartup",
                "id": "kstartup-" + sn,
                "sn": int(sn),
                "page": f"startup/{sn}.html",
                "series": g("intg_pbanc_biz_nm"),
                "region": g("supt_regin"),
                "category": g("supt_biz_clsfc"),
                "name": g("biz_pbanc_nm"),
                "summary": g("pbanc_ctnt"),
                "dept": g("pbanc_ntrp_nm"),
                "ministry": g("sprv_inst"),
                "apply_start": apply_start,
                "apply_end": apply_end,
                "apply_type": "",
                "apply_detail": g("aply_mthd_onli_rcpt_istc") or g("aply_mthd_eml_rcpt_istc"),
                "support_type": g("supt_biz_clsfc"),
                "target_summary": f"창업 {g('aply_trgt')} {g('biz_enyy')}".strip(),
                "amount_summary": g("pbanc_ctnt"),
                "support_detail": g("pbanc_ctnt"),
                "categories": f"창업지원 K-Startup {g('supt_biz_clsfc')} {g('supt_regin')}".strip(),
                "life_cycle": "청년 창업",
                "contact": g("pbanc_ntrp_nm"),
                "url": g("detl_pg_url"),
                "online_apply_url": g("aply_mthd_onli_rcpt_istc") or g("detl_pg_url"),
                "conditions": [{"target_detail": target_detail, "exclude": exclude}] if (target_detail or exclude) else [],
                "documents": "",
            })

        if not items or page * per_page >= total:
            complete = True
            break
        page += 1
        time.sleep(0.2)

    print(f"  ✓ K-Startup 모집중 {len(open_items)}건, 마감 {len(past_items)}건, 완주={complete}")
    return open_items, past_items, complete


# ══════════════════════════════════════════════════════════
# 메인 실행
# ══════════════════════════════════════════════════════════

def main():
    start = datetime.now()
    print(f"=== 데이터 수집 시작: {start.strftime('%Y-%m-%d %H:%M:%S')} ===")

    # ── 기존 데이터 로드
    existing_central = load_existing(DATA_DIR / "central.json")
    existing_local   = load_existing(DATA_DIR / "local.json")
    old_central_ids  = existing_ids(existing_central)
    old_local_ids    = existing_ids(existing_local)

    # ── 1. 중앙부처 목록
    central_list = fetch_central_list()

    # 신규/변경 감지
    new_central = [x for x in central_list if x["id"] not in old_central_ids]
    print(f"\n[중앙부처] 신규: {len(new_central)}건 / 기존: {len(old_central_ids)}건")

    # 상세 수집 (신규 우선, detail 파일 없는 것 순서로 최대 200건/회)
    new_central_ids = {x["id"] for x in new_central}
    detail_queue = (
        [x for x in central_list if x["id"] in new_central_ids] +
        [x for x in central_list if x["id"] not in new_central_ids
         and not (DETAIL_DIR / f"{x['id']}.json").exists()]
    )
    for i, item in enumerate(detail_queue[:200]):
        print(f"  [중앙부처 상세 {i+1}/{len(detail_queue)}] {item['name'][:30]}")
        detail = fetch_central_detail(item["id"])
        save_json(DETAIL_DIR / f"{item['id']}.json", {**item, **detail})

    save_json(DATA_DIR / "central.json", central_list)
    print(f"\n✓ central.json 저장 완료 ({len(central_list)}건)")

    # ── 2. 지자체 목록
    local_list = fetch_local_list()

    new_local = [x for x in local_list if x["id"] not in old_local_ids]
    print(f"\n[지자체] 신규: {len(new_local)}건 / 기존: {len(old_local_ids)}건")

    new_local_ids = {x["id"] for x in new_local}
    local_queue = (
        [x for x in local_list if x["id"] in new_local_ids] +
        [x for x in local_list if x["id"] not in new_local_ids
         and not (DETAIL_DIR / f"{x['id']}.json").exists()]
    )
    for i, item in enumerate(local_queue[:200]):
        print(f"  [지자체 상세 {i+1}/{len(local_queue)}] {item['name'][:30]}")
        detail = fetch_local_detail(item["id"])
        save_json(DETAIL_DIR / f"{item['id']}.json", {**item, **detail})

    save_json(DATA_DIR / "local.json", local_list)
    print(f"\n✓ local.json 저장 완료 ({len(local_list)}건)")

    # ── 3. 기업지원사업 공고 (목록 응답에 상세 포함, 별도 detail 조회 불필요)
    biz_list = fetch_biz_list()
    save_json(DATA_DIR / "biz.json", biz_list)
    print(f"\n✓ biz.json 저장 완료 ({len(biz_list)}건)")

    # ── 4. 청년정책 (온통청년, 목록 응답에 상세 포함)
    youth_list = fetch_youth_list()
    save_json(DATA_DIR / "youth.json", youth_list)
    print(f"\n✓ youth.json 저장 완료 ({len(youth_list)}건)")

    # ── 5. K-Startup 창업지원사업 (목록 응답에 상세 포함)
    kstartup_list, kstartup_past, kstartup_complete = fetch_kstartup_list()
    save_json(DATA_DIR / "kstartup.json", kstartup_list)
    print(f"\n✓ kstartup.json 저장 완료 ({len(kstartup_list)}건)")
    past_path = DATA_DIR / "kstartup_past.json"
    if kstartup_complete and kstartup_past:
        past_path.write_text(json.dumps(kstartup_past, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(f"✓ kstartup_past.json 저장 완료 ({len(kstartup_past)}건)")
    else:
        print("  [경고] K-Startup 수집 미완료 — 지난 공고 목록은 갱신하지 않음")

    elapsed = (datetime.now() - start).seconds // 60
    print(f"\n=== 완료: 총 {elapsed}분 소요 ===")
    print(f"  중앙부처: {len(central_list)}건")
    print(f"  지자체:   {len(local_list)}건")
    print(f"  기업지원사업: {len(biz_list)}건")
    print(f"  청년정책: {len(youth_list)}건")
    print(f"  K-Startup: {len(kstartup_list)}건")
    print(f"  상세파일: {len(list(DETAIL_DIR.glob('*.json')))}건")


if __name__ == "__main__":
    main()
