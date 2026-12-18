#!/usr/bin/env python3
"""Compose a building big-data report by orchestrating the building MCP.

Calls the upstream building-mcp-server tools and assembles a structured JSON
payload rendered into a professional HTML / Markdown report. Supports
``--dry-run`` which returns a well-formed skeleton from the bundled sample data
WITHOUT contacting the MCP.

Two analysis modes:
  - Enterprise mode (default, ``--enterprise``): office address details, office
    address stats, plus the building detail query for the host building.
  - Market search mode (``--address`` / ``--property-type``): query building
    inventory in a region / property type without an enterprise subject.

This file never prints secrets; MCP credentials live in the server's own .env.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import pathlib
import re
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence
# V2 compatibility guard: legacy V1 report.html/report.md renderer removed.
def render_html(payload): return ''
def render_markdown(payload): return ''
def html_to_pdf(h, p): return None
# V2 compatibility guard: legacy V1 report.html/report.md renderer removed.
def render_html(payload): return ''
def render_markdown(payload): return ''
def html_to_pdf(h, p): return None



from common import billing_unconfirmed
from common import REPORT_BANNER, REPORT_TYPE, attach_pagination, call_tool_once, collect_detail_pages, json_dumps, large_page_plan, load_json_file, paid_call_scope, print_json
import mcp_client
from building_conclusions import synthesize_building_conclusions
def prepare_draft(payload): return payload

from building_sweep import build_building_sweep_model
from building_intent import MODE_LABELS, infer_analysis_intent, normalize_mcp_address
from deliver_sweep_hud import render_sweep_hud_html
from deliver_building_workbook import build_building_workbook

SAMPLE_PATH = pathlib.Path(__file__).resolve().parent.parent / "assets" / "report.example.json"

# Building MCP tools.
T_FUZZY = "building_bigdata_fuzzy_search"
T_OFFICE_DETAILS = "building_bigdata_office_address_details"
T_OFFICE_STATS = "building_bigdata_office_address_stats"
T_BUILDING_QUERY = "building_bigdata_building_query"
T_BUILDING_BASIC = "building_bigdata_building_basic_info"
# Deep sweep & incremental tools.
T_RESIDENT_DETAILS = "building_bigdata_resident_enterprise_details"
T_RESIDENT_TYPE = "building_bigdata_resident_type_stats"
T_RESIDENT_DIST = "building_bigdata_resident_distribution_stats"
T_FENCE = "building_bigdata_building_electronic_fence"
T_YEARBOOK = "building_bigdata_building_yearbook"
T_OFFSITE = "building_bigdata_offsite_office"
T_RELOCATION = "building_bigdata_potential_relocation"
T_LITIGATION = "building_bigdata_litigation_risk_profile"
T_BIDDING = "building_bigdata_bidding_info"
T_INVEST = "building_bigdata_enterprise_invest_info"


def _available_tool_names() -> set[str]:
    try:
        return set(mcp_client.tool_names())
    except Exception:
        return set()


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\s]+', "_", str(name or "").strip()).strip("_")
    return (cleaned or "目标企业")[:40]


def detect_analysis_mode(payload: Mapping[str, Any]) -> str:
    """Resolve canonical analysis mode across all 5 building-skill scenarios."""
    subj = payload.get("subject") if isinstance(payload.get("subject"), Mapping) else {}
    ds = payload.get("data_source") if isinstance(payload.get("data_source"), Mapping) else {}
    ds_en = ds.get("enabled_modules") if isinstance(ds.get("enabled_modules"), Mapping) else {}
    core = payload.get("core_analysis") if isinstance(payload.get("core_analysis"), Mapping) else {}
    bs = core.get("building_sweep") if isinstance(core.get("building_sweep"), Mapping) else {}
    bf = core.get("building_forensics") if isinstance(core.get("building_forensics"), Mapping) else {}
    if core.get("footprint_expansion"):
        return "footprint"
    for cand in (
        subj.get("analysis_mode"),
        bs.get("analysis_mode"),
        ds_en.get("analysis_mode"),
        ds.get("scenario_mode"),
        core.get("scenario_mode"),
        core.get("analysis_mode"),
        bf.get("analysis_mode"),
    ):
        val = str(cand or "").strip().lower()
        if val in ("footprint", "building_compare", "enterprise", "building", "region_scan"):
            return val
    return "enterprise"


def generate_deliverables(payload: Dict[str, Any], out_dir: pathlib.Path) -> List[Dict[str, str]]:
    """Produce V3 confirmed mode-specific deliverables (HTML看板 + Word专报 + mode-gated Excel)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    subject = payload.get("subject") or {}
    core = payload.setdefault("core_analysis", {})
    mode = detect_analysis_mode(payload)
    raw_label = str(subject.get("enterprise") or subject.get("target_name") or subject.get("matchKeyword") or subject.get("match_raw") or "目标分析")
    safe_name = _safe_filename(raw_label)

    # Mode: footprint -> HTML看板 + Word专报 (Excel, MD, PDF retired in V3)
    if mode == "footprint":
        from building_scenarios import get_scenario_meta
        from deliver_building_scenarios import (
            build_footprint_docx,
            render_footprint_cockpit_html,
        )

        meta = get_scenario_meta("footprint")
        html_path = out_dir / f"{meta['html_prefix']}_{safe_name}.html"
        docx_path = out_dir / f"{meta['docx_prefix']}_{safe_name}.docx"

        cockpit_html = render_footprint_cockpit_html(payload)
        html_path.write_text(cockpit_html, encoding="utf-8")
        build_footprint_docx(payload, docx_path, cockpit_html=cockpit_html)
        deliverables = [
            {"kind": "hud_html", "title": meta["html_prefix"], "path": str(html_path)},
            {"kind": "docx", "title": meta["docx_prefix"], "path": str(docx_path)},
        ]
        payload["deliverables"] = deliverables
        return deliverables

    if "building_sweep" not in core:
        core["building_sweep"] = build_building_sweep_model(
            payload, dry_run=bool((payload.get("data_source") or {}).get("dry_run")), analysis_mode=mode
        )

    from deliver_building_docx import DOCX_MODE_META, build_mode_docx

    docx_meta = DOCX_MODE_META.get(mode, DOCX_MODE_META["enterprise"])
    is_building_mode = mode in ("building", "building_compare", "region_scan")
    emit_xlsx = mode in ("enterprise", "building", "region_scan")

    if is_building_mode:
        hud_path = out_dir / f"楼宇资产与园区走访看板_{safe_name}.html"
        xlsx_path = out_dir / f"楼宇资产与园区走访台账_{safe_name}.xlsx"
        hud_title = "楼宇资产深度体检与园区走访看板"
        xlsx_title = "楼宇资产体检与园区走访台账"
    else:
        hud_path = out_dir / f"办公网点与园区走访看板_{safe_name}.html"
        xlsx_path = out_dir / f"客户走访与写字楼驻楼名录_{safe_name}.xlsx"
        hud_title = "办公网点与园区走访看板"
        xlsx_title = "客户走访与写字楼驻楼名录"

    docx_path = out_dir / f"{docx_meta['docx_prefix']}_{safe_name}.docx"
    hud_html = render_sweep_hud_html(payload)
    hud_path.write_text(hud_html, encoding="utf-8")
    build_mode_docx(payload, docx_path, mode=mode, cockpit_html=hud_html)

    deliverables: List[Dict[str, str]] = [
        {"kind": "hud_html", "title": hud_title, "path": str(hud_path)},
        {"kind": "docx", "title": docx_meta["docx_prefix"], "path": str(docx_path)},
    ]
    if emit_xlsx:
        build_building_workbook(payload, xlsx_path)
        deliverables.append({"kind": "xlsx", "title": xlsx_title, "path": str(xlsx_path)})

    payload["deliverables"] = deliverables
    return deliverables


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def _is_api_error(value: Any) -> bool:
    """Return True for failed MCP/tool envelopes, never for a successful empty result."""
    if value is None:
        return False
    if isinstance(value, str):
        text = value.strip().lower()
        return any(marker in text for marker in (
            "接口调用失败", "查询失败", "状态码：4", "状态码：5",
            "error executing tool", "validation error", "密钥错误", "鉴权失败",
        ))
    if isinstance(value, list):
        return any(_is_api_error(item) for item in value)
    if isinstance(value, dict):
        if value.get("isError") is True or value.get("is_error") is True or value.get("success") is False:
            return True
        if value.get("_error") not in (None, "", False) or value.get("error") not in (None, "", False):
            return True
        if set(value) <= {"text", "code", "status", "message", "msg"} and value.get("text"):
            text = str(value.get("text")).strip()
            if "查询数据为空" in text:
                return False
            return True
        return any(
            _is_api_error(value.get(key))
            for key in ("text", "message", "msg", "detail", "content")
            if key in value
        )
    return False


def _first_list(value: Any) -> List[Any]:
    """Extract business records without turning envelopes into phantom rows."""
    if _is_api_error(value):
        return []
    if isinstance(value, list):
        cleaned: List[Any] = []
        for item in value:
            if _is_api_error(item) or item in (None, "", {}, []):
                continue
            if isinstance(item, dict):
                business_values = [v for k, v in item.items() if k not in {"total", "count", "code", "message", "msg"}]
                if business_values and all(v in (None, "", "-", [], {}) for v in business_values):
                    continue
            cleaned.append(item)
        return cleaned
    if isinstance(value, dict):
        for key in ("resultList", "storeList", "list", "items", "data", "records"):
            nested = value.get(key)
            if isinstance(nested, list):
                return nested
        envelope_keys = {
            "text", "message", "msg", "code", "status", "success", "total", "count",
            "pageIndex", "pageSize", "isError", "is_error", "content", "structuredContent",
            "structured_content", "_error", "error",
        }
        if set(value) <= envelope_keys:
            return []
        if value:
            return [value]
    return []


def _first_record(value: Any) -> Dict[str, Any]:
    for record in _first_list(value):
        if isinstance(record, dict) and not _is_api_error(record):
            return record
    return {}


def _text(value: Any, limit: int = 0) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        t = json.dumps(value, ensure_ascii=False)
    else:
        t = str(value)
    t = " ".join(t.split())
    if limit and len(t) > limit:
        return t[: limit - 1].rstrip() + "…"
    return t


def _int(value: Any) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _safe_call(tool: str, arguments: Dict[str, Any]) -> Any:
    try:
        result = call_tool_once(mcp_client.call_tool, tool, arguments)
        pending = billing_unconfirmed(result)
        if pending:
            return pending
        # Detect API error responses (405, etc.) and return error marker
        if _is_api_error(result):
            return {"_error": "API错误", "_raw": result}
        return result
    except Exception:
        return {"_error": "调用失败"}


def _safe_total(payload: Any) -> Any:
    if isinstance(payload, dict):
        if _is_api_error(payload):
            return None
        return payload.get("total")
    return None


def _format_capital(val: Any, coin: str = "") -> str:
    """Format capital value: 10995210218.0 → '109.95 亿'."""
    try:
        v = float(val)
        if v >= 1e8:
            s = f"{v / 1e8:.2f} 亿"
        elif v >= 1e4:
            s = f"{v / 1e4:.2f} 万"
        else:
            s = f"{v:.0f}"
        if coin:
            s += f" {coin}"
        return s
    except (TypeError, ValueError):
        return _text(val) if val else "-"


def _failed_tools(sources: Mapping[str, Any]) -> List[str]:
    """Return only safe tool/dimension labels for failed calls."""
    return [name for name, payload in sources.items() if _is_api_error(payload)]


# --------------------------------------------------------------------------- #
# Resolution
# --------------------------------------------------------------------------- #

def resolve_enterprise_name(raw: str) -> Dict[str, Any]:
    raw = (raw or "").strip()
    if not raw:
        return {"keyword": "", "enterprise": "", "resolved": False, "reason": "关键词为空"}
    if any(suffix in raw for suffix in ("公司", "集团", "有限", "院", "厂", "中心", "事务所", "合作社", "合伙")):
        return {"keyword": raw, "enterprise": raw, "resolved": True, "reason": "视为企业全称"}
    fuzzy = _safe_call(T_FUZZY, {"matchKeyword": raw, "pageSize": 1})
    fuzzy_total = _int(_safe_total(fuzzy))
    if fuzzy_total is not None and fuzzy_total > 1:
        return {
            "keyword": raw,
            "enterprise": raw,
            "resolved": False,
            "reason": f"模糊查询返回多候选（{fuzzy_total}），未静默选择首条",
            "fuzzy_total": fuzzy_total,
        }
    record = _first_record(fuzzy)
    name = str(record.get("name") or "").strip()
    if name:
        profile = _extract_profile(record)
        return {"keyword": raw, "enterprise": name, "resolved": True, "reason": "由关键词模糊查询补全", "fuzzy_total": _int(_safe_total(fuzzy)), "profile": profile}
    return {"keyword": raw, "enterprise": raw, "resolved": False, "reason": "模糊查询未命中企业全称，按关键词直查"}


def _extract_profile(record: Dict[str, Any]) -> Dict[str, Any]:
    """Extract enterprise profile fields from a fuzzy_search record."""
    return {
        "name": _text(record.get("name")),
        "reg_capital": record.get("regCapitalValue"),
        "reg_capital_coin": _text(record.get("regCapitalCoinType")),
        "annual_turnover": _text(record.get("annualTurnover")),
        "oper_status": _text(record.get("operStatus")),
        "enterprise_type": _text(record.get("enterpriseType")),
        "found_time": _text(record.get("foundTime")),
        "legal_rep": _text(record.get("legalRepresentative")),
        "address": _text(record.get("address")),
        "homepage": _text(record.get("homepage")),
    }


# --------------------------------------------------------------------------- #
# Section builders
# --------------------------------------------------------------------------- #

def build_subject(raw: str, resolved: Mapping[str, Any], keyword_type: str) -> Dict[str, Any]:
    return {
        "enterprise": resolved.get("enterprise") or raw,
        "matchKeyword": resolved.get("enterprise") or raw,
        "keywordType": keyword_type,
        "match_raw": raw,
        "resolved": bool(resolved.get("resolved")),
        "resolve_reason": resolved.get("reason", ""),
    }


def build_caliber(subject: Mapping[str, Any]) -> Dict[str, Any]:
    products = [item["name"] for item in _requested_product_rows(subject)]
    mode = str(subject.get("analysis_mode") or "enterprise")
    if mode in ("building", "building_compare", "region_scan"):
        match_type_map = {
            "building": "按目标楼宇/园区名称及商业载体 ID 精确匹配",
            "building_compare": "按多目标楼宇/园区载体同口径横向对标",
            "region_scan": "按目标行政区域与物业类型筛选核心商业载体",
        }
        target = subject.get("target_name") or subject.get("matchKeyword") or subject.get("match_raw") or "目标楼宇"
        return {
            "match_target": target,
            "match_type": match_type_map.get(mode, "按目标楼宇/园区载体直接穿透"),
            "data_scope": "、".join(products),
            "products": products,
            "limit": "楼宇基础参数、统计分布、历年迁入迁出与驻楼名录均来自公开商业载体大数据，驻楼明细按本次采集范围展示样本，实地招商/园区走访建议结合现场核验。",
        }
    kw_labels = {"name": "企业名称", "socialCreditCode": "统一社会信用代码", "regNumber": "注册号", "nameId": "企业ID"}
    kw_cn = kw_labels.get(str(subject.get("keywordType") or "name"), str(subject.get("keywordType") or "企业名称"))
    return {
        "match_target": subject.get("enterprise") or subject.get("match_raw"),
        "match_type": f"楼宇/办公地址数据按企业主体匹配（匹配依据：{kw_cn}）；楼宇查询支持按地区/楼宇类型/关键词检索",
        "data_scope": "、".join(products),
        "products": products,
        "limit": "地址与入驻信息仅为公开数据线索，可能存在更新延迟；不证明楼宇/房产所有权、持续租赁、实际办公或人员驻场。地区筛选明细不得与全国统计交叉计算比率。",
    }


_SWEEP_PRODUCT_MAP = {
    "resident_details": {"name": "楼宇入驻企业明细", "product_id": "6786528b1677add9f9343582"},
    "resident_type": {"name": "楼宇入驻类型统计", "product_id": "6786528b1677add9f93435ab"},
    "resident_dist": {"name": "楼宇入驻分布统计", "product_id": "6786528b1677add9f93435a4"},
    "fence": {"name": "楼宇电子围栏", "product_id": "6786528b1677add9f93435ea"},
    "yearbook": {"name": "楼宇企业迁移年鉴", "product_id": "6786528b1677add9f93435d2"},
    "offsite": {"name": "企业异地办公识别", "product_id": "6858d2f89ae50a5069dfe24c"},
    "relocation": {"name": "企业潜在迁址预测", "product_id": "6858f58f7f2b43f4f50bc94f"},
    "litigation": {"name": "企业诉讼风险概况", "product_id": "66bb1aa834d3cd3e43928163"},
}


def _requested_product_rows(subject: Mapping[str, Any]) -> List[Dict[str, str]]:
    """List resolver and analysis products actually requested for this scope."""
    mode = str(subject.get("analysis_mode") or "enterprise")
    if mode in ("building", "building_compare", "region_scan"):
        rows: List[Dict[str, str]] = [
            {"name": "楼宇查询", "product_id": "6786528b1677add9f93435db"},
            {"name": "楼宇基础信息", "product_id": "6786528b1677add9f93435b4"},
        ]
        for k in (subject.get("sweep_products") or ["resident_type", "resident_dist", "resident_details", "fence", "yearbook"]):
            if k in _SWEEP_PRODUCT_MAP and _SWEEP_PRODUCT_MAP[k] not in rows:
                rows.append(_SWEEP_PRODUCT_MAP[k])
        return rows
    rows = [{"name": "企业模糊查询", "product_id": "675cea1f0e009a9ea37edaa1"}]
    if subject.get("blocked_reason"):
        return rows
    rows.extend([
        {"name": "企业办公地址详情", "product_id": "6786528b1677add9f934358f"},
        {"name": "企业办公地址统计", "product_id": "6786528b1677add9f934359d"},
    ])
    if subject.get("building_query_scope") == "explicit_estate_id_association":
        rows.append({"name": "楼宇基础信息", "product_id": "6786528b1677add9f93435b4"})
    else:
        rows.append({"name": "楼宇查询", "product_id": "6786528b1677add9f93435db"})
    for k in (subject.get("sweep_products") or []):
        if k in _SWEEP_PRODUCT_MAP and _SWEEP_PRODUCT_MAP[k] not in rows:
            rows.append(_SWEEP_PRODUCT_MAP[k])
    return rows


def build_metrics(details: Any, stats: Any, building: Any, profile: Optional[Mapping[str, Any]] = None, *, filtered: bool = False, market_building_query: bool = False) -> List[Dict[str, Any]]:
    metrics: List[Dict[str, Any]] = []
    d_total = _int(_safe_total(details)) if isinstance(details, dict) else None
    s = stats if isinstance(stats, dict) else {}
    city_list = s.get("officeCityStats") if isinstance(s.get("officeCityStats"), list) else []
    city_count = len(city_list) if isinstance(city_list, list) else None
    b_total = _int(_safe_total(building)) if isinstance(building, dict) else None

    # --- Office address metrics ---
    detail_label = "筛选地区办公地址数" if filtered else "办公地址总数"
    detail_hint = ("本次地区筛选命中的办公地址数，不是企业全国总数" if filtered else "企业办公地址总数")
    metrics.append({"label": detail_label, "value": (_text(d_total) if d_total is not None else "-"), "hint": detail_hint})
    if not filtered and city_count and d_total:
        metrics.append({"label": "覆盖城市数", "value": _text(city_count), "hint": "办公地址所涉城市数", "delta": f"地均 {d_total / city_count:.1f} 个/城"})
    elif not filtered and city_count:
        metrics.append({"label": "覆盖城市数", "value": _text(city_count), "hint": "办公地址所涉城市数"})

    # Province count (derived from the detail page; scope follows that page)
    province_rows = _office_province_rows(details)
    if province_rows:
        metrics.append({
            "label": "筛选地区覆盖省份数" if filtered else "覆盖省份数",
            "value": str(len(province_rows)),
            "hint": "仅按筛选后明细去重，不代表企业全国省份覆盖" if filtered else "办公地址所涉省份数",
        })

    # CR3 city concentration (national stats are valid even when details are filtered)
    stat_rows = _office_stat_rows(stats)
    if stat_rows:
        conc = _concentration(stat_rows, "城市", "办公地址数量", 3)
        if conc:
            metrics.append({
                "label": "全国统计CR3" if filtered else "CR3城市集中度",
                "value": f"{conc['cr']:.0f}%",
                "hint": (f"全国城市统计前3合计，TOP1：{conc['top']}；与筛选明细不可交叉计算"
                         if filtered else f"前3城市合计，TOP1：{conc['top']}"),
                "scope": "national_stats",
            })

    # --- Building metrics ---
    if b_total is not None and b_total > 0:
        metrics.append({"label": "筛选楼宇命中量" if market_building_query else "明确ID关联楼宇数", "value": _text(b_total), "hint": "独立楼宇筛选结果，不代表企业关联" if market_building_query else "仅统计办公地址明细明确返回楼宇ID的记录", "scope": "market" if market_building_query else "enterprise"})

    # --- Enterprise profile metrics ---
    if profile:
        if profile.get("reg_capital"):
            metrics.append({"label": "注册资本", "value": _format_capital(profile["reg_capital"], profile.get("reg_capital_coin", "")), "hint": "企业注册资本"})
        if profile.get("annual_turnover"):
            metrics.append({"label": "年营业额", "value": profile["annual_turnover"], "hint": "企业年营业额"})
        if profile.get("found_time"):
            year = profile["found_time"][:4] if len(profile["found_time"]) >= 4 else profile["found_time"]
            metrics.append({"label": "成立年份", "value": year, "hint": f"成立于 {profile['found_time']}"})
        if profile.get("oper_status"):
            metrics.append({"label": "经营状态", "value": profile["oper_status"], "hint": "企业经营状态"})

    return [m for m in metrics if m.get("value") not in ("", None, "-")]


def _address_value(value: Any) -> str:
    """officeAddress/estateAddress may be a dict {province,city,district,value}
    or a plain string. Extract the human-readable value."""
    if isinstance(value, dict):
        return _text(value.get("value")) or _region_text(value)
    return _text(value)


def _address_province(value: Any) -> str:
    """Extract province from an address dict (empty string if not a dict)."""
    if isinstance(value, dict):
        return _text(value.get("province"))
    return ""


def _address_city(value: Any) -> str:
    """Extract city from an address dict."""
    if isinstance(value, dict):
        return _text(value.get("city"))
    return ""


def _address_district(value: Any) -> str:
    """Extract district from an address dict."""
    if isinstance(value, dict):
        return _text(value.get("district"))
    return ""


def _region_text(value: Any) -> str:
    """Render an address dict {province,city,district} as 省/市/区."""
    if isinstance(value, dict):
        parts = [value.get(k) for k in ("province", "city", "district") if value.get(k)]
        return "、".join(str(p).strip() for p in parts if str(p).strip())
    return _text(value)


# Source type display mapping
_SOURCE_MAP = {
    "enterprise": "工商登记",
    "office": "办公地址",
    "recruiting": "招聘信息",
}


def _office_detail_rows(details: Any) -> List[Dict[str, Any]]:
    out = []
    for item in _first_list(details):
        if not isinstance(item, dict):
            continue
        addr = item.get("officeAddress", {})
        out.append({
            "办公地址": _address_value(addr) or "-",
            "所在城市": _address_city(addr) or "-",
            "所在区域": _address_district(addr) or "-",
            "所在楼宇": _text(item.get("estateName")) or "-",
            "楼宇ID": _text(item.get("estateId")) or "-",
            "入驻方式": _text(item.get("officeSettleType")) or "-",
            "地址来源": _SOURCE_MAP.get(_text(item.get("officeSourceType")), _text(item.get("officeSourceType"))) or "-",
        })
    return out


def _office_stat_rows(stats: Any) -> List[Dict[str, Any]]:
    out = []
    for item in _first_list(stats.get("officeCityStats") if isinstance(stats, dict) else stats):
        if not isinstance(item, dict):
            continue
        out.append({
            "城市": _text(item.get("city")) or "-",
            "办公地址数量": _text(item.get("count") or item.get("value") or "-"),
        })
    return out


def _extract_district_from_addr(addr: Any) -> str:
    d = _address_district(addr)
    if d:
        return d
    s = _address_value(addr)
    if not s:
        return ""
    m = re.search(r"([^省市\s,，]{1,5}(?:新区|区|县))", s)
    return m.group(1) if m else ""


def _building_rows(building: Any, *, swept_ids: Optional[Sequence[str] | set[str]] = None) -> List[Dict[str, Any]]:
    swept_set = {str(x).strip() for x in (swept_ids or []) if str(x).strip()}
    out = []
    for item in _first_list(building):
        if not isinstance(item, dict):
            continue
        eid = _text(item.get("estateId")).strip()
        ea = item.get("estateAddress")
        cnt_num = _int(item.get("estateEnterpriseCount")) or 0
        out.append({
            "楼宇名称": _text(item.get("estateName")) or "-",
            "楼宇类型": _text(item.get("estatePropertyType")) or "-",
            "所在城市": _address_city(ea) or "-",
            "所在区县": _extract_district_from_addr(ea) or "-",
            "楼宇地址": _address_value(ea) or "-",
            "入驻企业数": _text(item.get("estateEnterpriseCount") or "-"),
            "入驻企业数数值": cnt_num,
            "深度体检状态": "已深度体检" if (eid and eid in swept_set) else "候选名录",
            "楼宇ID": eid or "-",
            "关联依据": _text(item.get("associationEvidence")) or "-",
        })
    return out


def _building_type_rows(building_rows: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    """Aggregate building_query rows by 楼宇类型 into a {类型,数量} distribution."""
    counts: Dict[str, int] = {}
    for r in building_rows:
        t = (r.get("楼宇类型") or "-").strip()
        if not t:
            t = "-"
        counts[t] = counts.get(t, 0) + 1
    return [{"楼宇类型": k, "数量": str(v)} for k, v in counts.items()]


def _office_province_rows(details: Any) -> List[Dict[str, Any]]:
    """Aggregate office records by province into a {省份,办公点数} distribution."""
    counts: Dict[str, int] = {}
    for item in _first_list(details):
        if not isinstance(item, dict):
            continue
        prov = _address_province(item.get("officeAddress")).strip()
        if not prov:
            continue
        counts[prov] = counts.get(prov, 0) + 1
    return [{"省份": k, "办公点数": str(v)} for k, v in sorted(counts.items(), key=lambda kv: kv[1], reverse=True)]


def _office_settle_type_rows(details: Any) -> List[Dict[str, Any]]:
    """Aggregate by 入驻方式 (officeSettleType) into a {入驻方式,数量} distribution."""
    counts: Dict[str, int] = {}
    for item in _first_list(details):
        if not isinstance(item, dict):
            continue
        t = _text(item.get("officeSettleType")).strip() or "未知"
        counts[t] = counts.get(t, 0) + 1
    return [{"入驻方式": k, "数量": str(v)} for k, v in sorted(counts.items(), key=lambda kv: kv[1], reverse=True)]


def _office_source_type_rows(details: Any) -> List[Dict[str, Any]]:
    """Aggregate by 地址来源 (officeSourceType) into a {地址来源,数量} distribution."""
    counts: Dict[str, int] = {}
    for item in _first_list(details):
        if not isinstance(item, dict):
            continue
        raw = _text(item.get("officeSourceType")).strip()
        t = _SOURCE_MAP.get(raw, raw) or "其他"
        counts[t] = counts.get(t, 0) + 1
    return [{"地址来源": k, "数量": str(v)} for k, v in sorted(counts.items(), key=lambda kv: kv[1], reverse=True)]


def _concentration(rows: Sequence[Mapping[str, Any]], name_key: str, value_key: str, top_n: int = 3) -> Dict[str, Any]:
    """Compute top-N concentration (CRn) and dominant category from {name,count} rows."""
    items = []
    for r in rows:
        try:
            items.append((r.get(name_key, "-"), float(str(r.get(value_key, 0)).replace(",", ""))))
        except (TypeError, ValueError):
            items.append((r.get(name_key, "-"), 0.0))
    total = sum(v for _, v in items)
    if not total:
        return {}
    items.sort(key=lambda x: x[1], reverse=True)
    cr = sum(v for _, v in items[:top_n]) / total * 100
    return {"top": items[0][0], "top_share": items[0][1] / total * 100, "cr": cr, "total": total, "n": len(items)}


def build_core_analysis(details: Any, stats: Any, building: Any, *, filtered: bool = False, market_building_query: bool = False) -> Dict[str, Any]:
    detail_rows = _office_detail_rows(details)
    stat_rows = _office_stat_rows(stats)
    building_rows = _building_rows(building)
    building_type_rows = _building_type_rows(building_rows)
    office_province_rows = _office_province_rows(details)
    settle_type_rows = _office_settle_type_rows(details)
    source_type_rows = _office_source_type_rows(details)

    sections = [
        {"key": "office_details", "title": "办公地址详情", "kind": "table",
         "note": f"展示 {len(detail_rows)} 条办公地址记录" + (f"；公开记录总量 {_safe_total(details)}" if _safe_total(details) is not None else "；公开记录未返回总量"),
         "columns": [("办公地址", "办公地址"), ("所在城市", "所在城市"), ("所在区域", "所在区域"), ("所在楼宇", "所在楼宇"), ("楼宇ID", "楼宇ID"), ("入驻方式", "入驻方式"), ("地址来源", "地址来源")]},
        {"key": "office_province", "title": "办公地址省份分布", "kind": "bar",
         "note": "按办公地址所在省份聚合办公点数量",
         "chart": {"name": "省份", "value": "办公点数", "orient": "h"},
         "columns": [("省份", "省份"), ("办公点数", "办公点数")]},
        {"key": "office_stats", "title": "办公地址城市分布（全国口径）", "kind": "donut", "note": "企业全国办公地址统计；不与地区筛选后的明细交叉计算比率" if filtered else "按企业全国办公地址统计城市分布",
         "chart": {"name": "城市", "value": "办公地址数量"},
         "columns": [("城市", "城市"), ("办公地址数量", "办公地址数量")]},
        {"key": "settle_type", "title": "入驻方式分布", "kind": "donut", "note": "按入驻方式（工商注册入驻 / 办公地址入驻）统计",
         "chart": {"name": "入驻方式", "value": "数量"},
         "columns": [("入驻方式", "入驻方式"), ("数量", "数量")]},
        {"key": "source_type", "title": "地址来源分布", "kind": "donut", "note": "按地址来源类型（工商登记 / 办公地址 / 招聘信息）统计",
         "chart": {"name": "地址来源", "value": "数量"},
         "columns": [("地址来源", "地址来源"), ("数量", "数量")]},
        {"key": "building_query", "title": "独立楼宇筛选明细" if market_building_query else "明确ID关联楼宇明细", "kind": "table",
         "note": ("独立地区/类型筛选，不代表与查询企业关联；" if market_building_query else "仅由办公地址明细明确返回的楼宇ID关联；") + f"展示 {len(building_rows)} 个楼盘" + (f"；公开记录总量 {_safe_total(building)}" if _safe_total(building) is not None else "；公开记录未返回总量"),
         "columns": [("楼宇名称", "楼宇名称"), ("楼宇ID", "楼宇ID"), ("楼宇类型", "楼宇类型"), ("楼宇地址", "楼宇地址"), ("入驻企业数", "入驻企业数"), ("关联依据", "关联依据")]},
        {"key": "building_type", "title": "楼宇类型分布", "kind": "bar", "note": "按楼宇类型聚合命中楼盘数量",
         "chart": {"name": "楼宇类型", "value": "数量", "orient": "h"},
         "columns": [("楼宇类型", "楼宇类型"), ("数量", "数量")]},
    ]

    return {
        "sections": sections,
        "office_details": detail_rows,
        "office_province": office_province_rows,
        "office_stats": stat_rows,
        "settle_type": settle_type_rows,
        "source_type": source_type_rows,
        "building_query": building_rows,
        "building_type": building_type_rows,
        "building_query_scope": "market_filter" if market_building_query else "enterprise_association",
        "scope_note": "地区筛选仅作用于办公地址明细与楼宇查询；办公地址城市统计为全国口径。" if filtered else "办公地址明细与统计均按企业主体查询。",
    }


def build_records(core: Mapping[str, Any]) -> List[Dict[str, Any]]:
    out = []
    for item in core.get("office_details") or []:
        out.append({
            "办公地址": item.get("办公地址") or "-",
            "所在楼宇": item.get("所在楼宇") or "-",
            "入驻方式": item.get("入驻方式") or "-",
            "地址来源": item.get("地址来源") or "-",
        })
    return out[:20]


def build_insights(subject: Mapping[str, Any], core: Mapping[str, Any], metrics: Sequence[Mapping[str, Any]], profile: Optional[Mapping[str, Any]] = None) -> List[Dict[str, Any]]:
    insights: List[Dict[str, Any]] = []
    metric_map = {m["label"]: str(m["value"]) for m in metrics}
    addr_total = metric_map.get("办公地址总数") or metric_map.get("筛选地区办公地址数")
    addr_is_filtered = "办公地址总数" not in metric_map
    city_count = metric_map.get("覆盖城市数")
    building_total = metric_map.get("筛选楼宇命中量") or metric_map.get("明确ID关联楼宇数") or metric_map.get("楼宇库存量")

    # 1. Office address scale
    if addr_total:
        try:
            addr_n = float(addr_total)
            extra = ""
            if city_count:
                try:
                    cc = float(city_count)
                    if cc > 0:
                        extra = f"，地均 {addr_n / cc:.1f} 个/城市"
                except (TypeError, ValueError):
                    pass
        except (TypeError, ValueError):
            extra = ""
        insights.append({
            "feature": "筛选地区办公地址规模" if addr_is_filtered else "办公地址规模",
            "evidence": (f"本次地区筛选命中办公地址 {addr_total}{extra}；不是企业全国办公地址总数。"
                         if addr_is_filtered else f"企业办公地址总数 {addr_total}{extra}。"),
            "interpretation": "办公地址记录仅是公开来源线索，可用于后续核验；不能据此推断资产所有权、持续入驻、人员规模或实际经营状态。",
        })

    # 2. City concentration
    stat_rows = core.get("office_stats") or []
    if stat_rows:
        conc = _concentration(stat_rows, "城市", "办公地址数量", 3)
        if conc:
            nationwide = "地区筛选下仍为全国统计口径；" if "地区筛选" in str(core.get("scope_note")) else ""
            insights.append({
                "feature": "全国口径城市分布集中度",
                "evidence": f"{nationwide}“{conc['top']}”公开办公地址统计占比约 {conc['top_share']:.0f}%，全国前 3 城市合计 {conc['cr']:.0f}%（CR3）。",
                "interpretation": "该集中度只描述公开地址统计的全国分布，不与地区筛选明细合并，也不证明实际经营覆盖或地址所有权。",
            })

    # 3. Province concentration
    province_rows = core.get("office_province") or []
    if province_rows:
        conc = _concentration(province_rows, "省份", "办公点数", 3)
        if conc and conc.get("n", 0) > 1:
            insights.append({
                "feature": "省份分布集中度",
                "evidence": f"“{conc['top']}”办公地址占比约 {conc['top_share']:.0f}%，覆盖 {conc['n']} 个省份，前 3 省合计 {conc['cr']:.0f}%（CR3）。",
                "interpretation": "省份集中度反映企业区域战略重心：集中在少数省份意味着深耕核心市场，分散布局则利于全国拓展。省份数量越多，企业的区域辐射能力越强。",
            })

    # 4. Settle type structure (detail page scope)
    settle_rows = core.get("settle_type") or []
    if settle_rows:
        total_settle = sum(int(r.get("数量", 0)) for r in settle_rows)
        if total_settle:
            top_settle = settle_rows[0].get("入驻方式", "")
            top_count = int(settle_rows[0].get("数量", 0))
            top_pct = top_count / total_settle * 100
            scope = "本次展示的筛选地区明细" if addr_is_filtered else "本次展示的办公地址明细"
            insights.append({
                "feature": "入驻方式结构",
                "evidence": f"{scope}中，“{top_settle}”占比约 {top_pct:.0f}%（{top_count}/{total_settle}）。",
                "interpretation": "入驻方式是公开数据源的分类标签，仅用于线索分组；不能单独证明当前实际占用或持续经营。",
            })

    # 5. Source type structure (detail page scope)
    source_rows = core.get("source_type") or []
    if source_rows and len(source_rows) > 1:
        total_source = sum(int(r.get("数量", 0)) for r in source_rows)
        if total_source:
            top_source = source_rows[0].get("地址来源", "")
            top_count = int(source_rows[0].get("数量", 0))
            top_pct = top_count / total_source * 100
            scope = "本次展示的筛选地区明细" if addr_is_filtered else "本次展示的办公地址明细"
            insights.append({
                "feature": "地址来源多样性",
                "evidence": f"{scope}中，地址来源覆盖 {len(source_rows)} 种渠道，“{top_source}”占比约 {top_pct:.0f}%。",
                "interpretation": "多来源地址意味着企业在工商登记、办公点、招聘等渠道均有露出；该比例只描述展示样本，不代表全量来源结构。",
            })

    # 6. Building enterprise density (market filter total vs displayed sample)
    building_rows = core.get("building_query") or []
    if building_rows:
        try:
            ent_vals = [float(str(r.get("入驻企业数", "0")).replace(",", "")) for r in building_rows if r.get("入驻企业数") and str(r.get("入驻企业数")).replace(",", "").replace(".", "").isdigit()]
            if ent_vals:
                avg_ent = sum(ent_vals) / len(ent_vals)
                is_associated = any(row.get("关联依据") not in (None, "", "-") for row in building_rows)
                if is_associated:
                    evidence = f"办公地址明细明确关联 {len(building_rows)} 个楼盘，单楼入驻企业均值约 {avg_ent:.0f} 家。"
                else:
                    hit_text = f"筛选命中 {building_total} 个楼盘，" if building_total else ""
                    evidence = f"{hit_text}本次展示 {len(building_rows)} 个；展示样本单楼入驻企业均值约 {avg_ent:.0f} 家。"
                insights.append({
                    "feature": "关联楼宇公开入驻量" if is_associated else "楼宇承载密度",
                    "evidence": evidence,
                    "interpretation": ("这些楼宇均由办公地址明细中的明确楼宇ID关联；入驻企业数仅为楼宇公开统计，不证明查询企业拥有该楼宇。"
                                       if is_associated else "楼宇入驻密度仅描述当前展示的筛选结果，可作为区域供给线索，不能外推全部命中楼盘或未返回楼宇。"),
                })
        except (TypeError, ValueError):
            pass

    # 7. Building type structure (skip when the filter itself fixes the type)
    type_rows = core.get("building_type") or []
    if type_rows and not (core.get("building_query_scope") == "market_filter" and len(type_rows) == 1):
        conc = _concentration(type_rows, "楼宇类型", "数量", 2)
        if conc and conc.get("total", 0) > 1:
            insights.append({
                "feature": "楼宇类型结构",
                "evidence": f"“{conc['top']}”类楼盘占比约 {conc['top_share']:.0f}%。",
                "interpretation": "楼宇类型结构反映目标区域业态供给：写字楼偏多适合总部办公，产业园/综合体偏多适合产研一体化布局。",
            })

    # 8. Building stock reference
    if building_total and not building_rows:
        insights.append({
            "feature": "楼宇库存参考",
            "evidence": f"查询命中 {building_total} 个楼盘。",
            "interpretation": "楼盘库存量用于评估目标区域的写字楼/产业园供给与竞争格局，可辅助选址与招商决策。",
        })

    # 9. Enterprise profile overview
    if profile:
        parts = []
        if profile.get("reg_capital"):
            parts.append(f"注册资本 {_format_capital(profile['reg_capital'])}")
        if profile.get("found_time"):
            parts.append(f"成立于 {profile['found_time'][:4]} 年")
        if profile.get("annual_turnover"):
            parts.append(f"年营业额 {profile['annual_turnover']}")
        if profile.get("enterprise_type"):
            parts.append(f"企业类型 {profile['enterprise_type']}")
        if len(parts) >= 2:
            insights.append({
                "feature": "企业背景概况",
                "evidence": "、".join(parts) + "。",
                "interpretation": "企业注册资本与成立年限反映其规模与历史积淀，是评估合作稳定性的基础参考；营业额则体现当前经营体量。",
            })

    if not insights:
        insights.append({
            "feature": "数据完整性",
            "evidence": "部分维度未返回有效数据。",
            "interpretation": "建议核对匹配关键词是否为企业全称，或核查检索口径与公开数据覆盖范围。",
        })
    return insights


def build_abstract(subject: Mapping[str, Any], core: Mapping[str, Any], metrics: Sequence[Mapping[str, Any]], profile: Optional[Mapping[str, Any]] = None) -> str:
    name = subject.get("enterprise") or subject.get("match_raw") or "目标企业"
    has_office = bool(core.get("office_details") or core.get("office_stats"))
    has_building = bool(core.get("building_query"))
    parts = [f"本报告以“{name}”为分析对象，基于楼宇/办公地址大数据。"]
    if has_office:
        parts.append("报告呈现企业办公地址详情与地址分布统计。")
        if has_building:
            parts.append("另附楼宇查询明细。")
    else:
        parts.append("本次未获得该企业办公地址明细；报告仅呈现独立楼宇筛选结果，不据此推断企业办公布局。")
    enterprise_metrics = [m for m in metrics if str(m.get("scope") or "") != "market"]
    if enterprise_metrics:
        kv = "、".join(f"{m['label']} {m['value']}" for m in enterprise_metrics[:5])
        parts.append(f"关键指标包括：{kv}。")
    parts.append("楼宇查询结果不代表与查询企业关联；选址与招商判断需逐条核验。")
    return "".join(parts)


# --------------------------------------------------------------------------- #
# Dry-run sample
# --------------------------------------------------------------------------- #

def build_dry_run_payload(
    raw: str,
    keyword_type: str,
    *,
    enable_sweep: bool = True,
    deep_probe: bool = True,
    affiliate_expand: bool = True,
) -> Dict[str, Any]:
    from building_hygiene import clean_records_payload, summarize_hygiene
    from building_forensics import build_building_forensics
    from building_cross_probe import probe_wholly_owned_affiliates

    try:
        sample = load_json_file(SAMPLE_PATH)
    except Exception:
        sample = {}
    sample = sample if isinstance(sample, dict) else {}
    subject = sample.get("subject") or {"enterprise": raw, "matchKeyword": raw, "keywordType": keyword_type, "match_raw": raw}
    subject = {**subject, "match_raw": raw, "keywordType": keyword_type}
    core = dict(sample.get("core_analysis") or {})
    metrics = sample.get("metrics") or []
    _, aud_off = clean_records_payload(core.get("office_details") or [], dataset="办公地址明细(样例)", key_fields=("办公地址", "所在楼宇"))
    _, aud_st = clean_records_payload(core.get("office_stats") or [], dataset="办公城市统计(样例)", key_fields=("城市",))
    _, aud_bd = clean_records_payload(core.get("buildings") or [], dataset="楼宇明细(样例)", key_fields=("楼宇ID", "楼宇名称"))
    data_hygiene = summarize_hygiene([aud_off, aud_st, aud_bd])
    report = apply_content_review(_assemble(subject, core, metrics, dry_run=True))
    sweep_model = build_building_sweep_model(
        report,
        swept_buildings=None if enable_sweep else [],
        dry_run=True,
    )
    report["core_analysis"]["building_sweep"] = sweep_model
    aff_exp = probe_wholly_owned_affiliates(raw, dry_run=True) if affiliate_expand else None
    if aff_exp:
        report["core_analysis"]["affiliate_expansion"] = aff_exp
    report["core_analysis"]["building_forensics"] = build_building_forensics(
        sweep_model,
        affiliate_expansion=aff_exp,
        sweep_enabled=bool(enable_sweep),
        deep_probe_enabled=bool(deep_probe),
        dry_run=True,
    )
    report.setdefault("data_source", {})["data_hygiene"] = data_hygiene
    report["data_source"]["enabled_modules"] = {
        "analysis_mode": "enterprise",
        "deep_probe_enabled": bool(deep_probe),
        "sweep_enabled": bool(enable_sweep),
        "affiliate_expand_enabled": bool(affiliate_expand),
    }
    from risk_time_split import analyze_risk_bundle_dual
    report["risk_dual_track"] = analyze_risk_bundle_dual(
        litigation_profile={
            "edTotal": 0,
            "limitedTotal": 0,
            "enforcementTotal": 2,
            "enforcementList": [
                {"efCaseCreateTime": "2023-05-12", "efCaseNumberDetail": "(2023)粤03执401号"},
                {"efCaseCreateTime": "2022-08-19", "efCaseNumberDetail": "(2022)粤03执118号"},
            ],
            "jdTotal": 5,
            "jdList": [
                {"jdPublishDate": "2026-09-10", "jdCaseNumber": "(2026)粤03民初204号"},
                {"jdPublishDate": "2024-03-18", "jdCaseNumber": "(2024)粤03民终12号"},
            ],
        }
    )
    report.setdefault("subject", {})["analysis_mode"] = "enterprise"
    report["subject"]["mode_label"] = MODE_LABELS["enterprise"]
    return synthesize_building_conclusions(report)



# --------------------------------------------------------------------------- #
# Assembly
# --------------------------------------------------------------------------- #

def _quality_report(core: Mapping[str, Any]) -> Dict[str, Any]:
    """Section-fill rate from final declared sections and their actual bodies.

    ``0`` is a populated body; None/''/[]/{} is empty. Not an accuracy score.
    """
    ca = core if isinstance(core, dict) else {}
    sections = ca.get("sections")
    if isinstance(sections, list):
        total = len(sections)
        populated = sum(1 for s in sections if isinstance(s, dict) and ca.get(s.get("key")) not in (None, "", [], {}))
    else:
        keys = [k for k in ca if k not in ("sections", "source_status")]
        total = len(keys)
        populated = sum(1 for k in keys if ca.get(k) not in (None, "", [], {}))
    return {
        "total_sections": total,
        "populated_sections": populated,
        "empty_sections": total - populated,
        "coverage_pct": round(populated / max(1, total) * 100),
    }


def _assemble(subject: Mapping[str, Any], core: Mapping[str, Any], metrics: Sequence[Mapping[str, Any]], *, dry_run: bool, profile: Optional[Mapping[str, Any]] = None, tool_errors: Optional[List[str]] = None) -> Dict[str, Any]:
    abstract = build_abstract(subject, core, metrics, profile)
    records = build_records(core)
    insights = build_insights(subject, core, metrics, profile)
    quality_report = _quality_report(core)
    populated = quality_report["populated_sections"]
    if populated == 0:
        if subject.get("blocked_reason"):
            abstract = f"主体未唯一解析，已停止后续数据产品调用：{subject.get('blocked_reason')}。本报告不包含主体画像或业务结论。"
        elif tool_errors:
            abstract = "本次查询未获得有效核心数据，且存在上游调用失败维度：" + "、".join(tool_errors) + "。不据此生成业务规模或市场结论。"
        else:
            abstract = "本次查询未返回有效核心数据；报告仅记录查询边界，不生成业务规模或市场结论。"
        print("⚠️ 质量门禁警告: 所有核心分析维度均无数据", file=sys.stderr)
    title = f"{subject.get('enterprise') or '目标企业'} 楼宇大数据报告"
    return {
        "report_type": REPORT_TYPE,
        "title": title,
        "banner": REPORT_BANNER,
        "subject": dict(subject),
        "abstract": abstract,
        "summary": abstract,
        "executive_summary": ((["主体解析受阻：" + str(subject.get("blocked_reason")) + "；已停止主体数据调用。"] if subject.get("blocked_reason") else (["数据缺口：" + "、".join(tool_errors or []) + "未成功返回，本报告仅呈现成功维度。"] if tool_errors else [])) + ([item["interpretation"] for item in insights][:5] or [abstract[:120]])),
        "metrics": list(metrics),
        "caliber": build_caliber(subject),
        "core_analysis": dict(core),
        "representative_records": records,
        "insights": insights,
        "data_source": {
            "mcp_server": "building-mcp-server",
            "products": _requested_product_rows(subject),
            "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "dry_run": dry_run,
            "tool_errors": list(tool_errors or []),
            "blocked_reason": subject.get("blocked_reason"),
            "quality_report": quality_report,
        },
    }


def _query_buildings_for_estates(details: Any, page_size: int = 10) -> Any:
    """Fetch building basics only from explicit estate IDs in office details."""
    del page_size  # basic-info is not paginated
    estate_ids = {
        _text(item.get("estateId")).strip()
        for item in _first_list(details)
        if isinstance(item, dict) and _text(item.get("estateId")).strip()
    }
    all_buildings: List[Dict[str, Any]] = []
    for estate_id in sorted(estate_ids):
        result = _safe_call(T_BUILDING_BASIC, {"matchKeyword": estate_id})
        record = _first_record(result)
        if not record:
            continue
        row = dict(record)
        row.setdefault("estateId", estate_id)
        row["associationEvidence"] = "办公地址明细明确返回的楼宇ID"
        all_buildings.append(row)
    return {"resultList": all_buildings, "total": len(all_buildings)}


def _review_metrics(metrics: Sequence[Mapping[str, Any]], filtered: bool) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    seen = set()
    for raw in metrics:
        if not isinstance(raw, dict):
            continue
        metric = dict(raw)
        label = str(metric.get("label") or "")
        if filtered and label == "办公地址总数":
            label = "筛选地区办公地址数"
            metric["hint"] = "本次地区筛选命中的办公地址数，不是企业全国总数"
        elif filtered and label == "覆盖省份数":
            label = "筛选地区覆盖省份数"
            metric["hint"] = "仅按筛选后明细去重，不代表企业全国省份覆盖"
        elif filtered and label == "CR3城市集中度":
            label = "全国统计CR3"
            metric["hint"] = "全国城市统计前3合计；与筛选明细不可交叉计算"
            metric["scope"] = "national_stats"
        if label == "筛选楼宇命中量":
            metric["scope"] = "market"
        metric["label"] = label
        if label in seen:
            continue
        seen.add(label)
        out.append(metric)
    return out


def apply_content_review(report: Mapping[str, Any], *, source_sha256: Optional[str] = None,
                         reviewed_at: Optional[str] = None) -> Dict[str, Any]:
    """Rebuild building narrative content offline from an existing payload.

    Uses only fields already present (office details/stats, building rows,
    metrics, subject, generated_at). No MCP call, no new facts. Fixes filtered
    detail counts being labelled as enterprise totals, sample-only entry/source
    shares presented as full-population shares, market-filter hit counts written
    as "命中 N 个楼盘", and a tautological building-type share when the query
    itself filtered one type. Only an actual address filter changes the office
    count to the filtered scope; a property-type-only market query does not.
    """
    out = copy.deepcopy(dict(report))
    core = dict(out.get("core_analysis") or {})
    subject = dict(out.get("subject") or {})
    ds = dict(out.get("data_source") or {})
    if subject.get("blocked_reason") or ds.get("blocked_reason"):
        ds["quality_report"] = _quality_report(core)
        ds["content_revision"] = {
            "mode": "offline_source_preserving",
            "source_sha256": source_sha256,
            "original_generated_at": ds.get("generated_at"),
            "reviewed_at": reviewed_at or dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "scope": "主体未唯一解析/受阻报告：保留原阻断说明与空结果边界，不重算业务结论",
        }
        out["data_source"] = ds
        return out
    scope_note = str(core.get("scope_note") or "")
    address_filtered = subject.get("address_filtered")
    if address_filtered is None:
        # Reports generated before the explicit flag carried the address scope
        # only in scope_note; fall back to that same evidence.
        address_filtered = "地区筛选" in scope_note
    filtered = bool(address_filtered)
    if subject.get("building_query_scope") == "independent_market_filter":
        core["building_query_scope"] = "market_filter"
    metrics = _review_metrics(out.get("metrics") or [], filtered)
    quality = _quality_report(core)
    if quality["populated_sections"] == 0:
        # No business body: keep the assembled empty/failure narrative instead
        # of replacing it with a generic abstract that implies sections exist.
        out["core_analysis"] = core
        out["metrics"] = metrics
        ds["quality_report"] = quality
        ds["content_revision"] = {
            "mode": "offline_source_preserving",
            "source_sha256": source_sha256,
            "original_generated_at": ds.get("generated_at"),
            "reviewed_at": reviewed_at or dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "scope": "无有效业务章节：保留原始空结果或调用失败说明，不生成业务结论",
        }
        out["data_source"] = ds
        return out
    old_profile_insights = [i for i in (out.get("insights") or []) if isinstance(i, dict) and i.get("feature") == "企业背景概况"]
    insights = build_insights(subject, core, metrics, profile=None)
    if old_profile_insights and not any(i.get("feature") == "企业背景概况" for i in insights):
        insights.extend(old_profile_insights)
    abstract = build_abstract(subject, core, metrics, profile=None)
    old_abstract = str(out.get("abstract") or "")
    legacy_marker = "明细含未完整采集的来源"
    new_marker = "明细部分展示按分页范围获取的近期核心样本"
    if legacy_marker in old_abstract or new_marker in old_abstract:
        # Preserve objective pagination scope note without carrying forward legacy disclaimer copy.
        if new_marker not in abstract:
            abstract += "明细部分展示按分页范围获取的近期核心样本，具体覆盖条数与统计口径详见「口径与边界」。"
    out["core_analysis"] = core
    out["metrics"] = metrics
    out["insights"] = insights
    out["abstract"] = abstract
    out["summary"] = abstract
    gap_lines = []
    if ds.get("tool_errors"):
        gap_lines = ["数据缺口：" + "、".join(str(item) for item in ds["tool_errors"]) + "未成功返回，本报告仅呈现成功维度。"]
    insight_lines = [i.get("interpretation") for i in insights][:5] or [abstract[:120]]
    out["executive_summary"] = gap_lines + insight_lines
    ds["quality_report"] = quality
    ds["content_revision"] = {
        "mode": "offline_source_preserving",
        "source_sha256": source_sha256,
        "original_generated_at": ds.get("generated_at"),
        "reviewed_at": reviewed_at or dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "scope": "区分筛选明细与全国统计口径；重算样本占比文案；未新增查询、未改写原始记录",
    }
    out["data_source"] = ds
    return out


def _collect_sweep_data(
    enterprise: str,
    keyword_type: str,
    details: Any,
    building: Any,
    *,
    building_id: Optional[str],
    sweep_top: int,
    page_size: int,
    max_pages: int = 6,
    subject: Dict[str, Any],
) -> tuple[List[Dict[str, Any]], Any, Any, bool]:
    """Activate idle 5 building sweep tools + runtime-probe 2 incremental tools (with full multi-page resident pagination)."""
    avail = _available_tool_names()
    used: List[str] = []
    sweep_page = min(max(page_size, 1), 10)  # building MCP enforces <= 10
    res_max_pages = max(1, int(max_pages))

    basic_by_id: Dict[str, Dict[str, Any]] = {}
    for row in _first_list(building):
        if isinstance(row, dict) and row.get("estateId"):
            basic_by_id[str(row["estateId"]).strip()] = dict(row)

    target_ids: List[tuple[str, str]] = []
    if building_id and building_id.strip():
        target_ids.append((building_id.strip(), "用户显式指定楼宇ID"))
    for row in _first_list(details):
        if isinstance(row, dict) and row.get("estateId"):
            eid = str(row["estateId"]).strip()
            if eid and all(existing != eid for existing, _ in target_ids):
                target_ids.append((eid, "办公地址明细明确返回的楼宇ID"))
    target_ids = target_ids[: max(0, sweep_top)]

    swept_buildings: List[Dict[str, Any]] = []
    for eid, scope_label in target_ids:
        basic = basic_by_id.get(eid)
        if not basic and (not avail or T_BUILDING_BASIC in avail):
            res_b = _safe_call(T_BUILDING_BASIC, {"matchKeyword": eid})
            basic = _first_record(res_b) or {"estateId": eid}

        tstats = _safe_call(T_RESIDENT_TYPE, {"matchKeyword": eid}) if (not avail or T_RESIDENT_TYPE in avail) else {}
        if not _is_api_error(tstats) and "resident_type" not in used:
            used.append("resident_type")

        dstats = _safe_call(T_RESIDENT_DIST, {"matchKeyword": eid}) if (not avail or T_RESIDENT_DIST in avail) else {}
        if not _is_api_error(dstats) and "resident_dist" not in used:
            used.append("resident_dist")

        residents_raw = (
            collect_detail_pages(
                _safe_call,
                T_RESIDENT_DETAILS,
                {"matchKeyword": eid, "pageSize": sweep_page},
                get_rows=_first_list,
                get_total=_safe_total,
                is_error=_is_api_error,
                max_pages=res_max_pages,
                page_plan=large_page_plan,
            )
            if (not avail or T_RESIDENT_DETAILS in avail)
            else {}
        )
        if not _is_api_error(residents_raw) and "resident_details" not in used:
            used.append("resident_details")

        fence = _safe_call(T_FENCE, {"matchKeyword": eid}) if (not avail or T_FENCE in avail) else {}
        if not _is_api_error(fence) and "fence" not in used:
            used.append("fence")

        yearbook = _safe_call(T_YEARBOOK, {"matchKeyword": eid}) if (not avail or T_YEARBOOK in avail) else {}
        if not _is_api_error(yearbook) and "yearbook" not in used:
            used.append("yearbook")

        b_entry: Dict[str, Any] = {
            "estateId": eid,
            "estateName": (basic or {}).get("estateName") or eid,
            "estatePropertyType": (basic or {}).get("estatePropertyType") or "-",
            "estateAddress": (basic or {}).get("estateAddress") or "-",
            "association_scope": scope_label,
            "basic_info": basic or {},
            "type_stats": tstats if isinstance(tstats, dict) and not _is_api_error(tstats) else {},
            "dist_stats": dstats if isinstance(dstats, dict) and not _is_api_error(dstats) else {},
            "fence": fence if isinstance(fence, dict) and not _is_api_error(fence) else {},
            "yearbook": yearbook if isinstance(yearbook, dict) and not _is_api_error(yearbook) else {},
            "residents": _first_list(residents_raw),
            "residents_total": _int(_safe_total(residents_raw)),
            "_residents_raw": residents_raw if isinstance(residents_raw, dict) else {},
        }
        swept_buildings.append(b_entry)

    offsite_raw = None
    if T_OFFSITE in avail:
        res_off = _safe_call(T_OFFSITE, {"matchKeyword": enterprise, "keywordType": keyword_type})
        if not _is_api_error(res_off):
            offsite_raw = res_off
            used.append("offsite")

    reloc_raw = None
    relocation_empty = False
    if T_RELOCATION in avail:
        res_rel = _safe_call(T_RELOCATION, {"matchKeyword": enterprise, "keywordType": keyword_type})
        if not _is_api_error(res_rel):
            reloc_raw = res_rel
            used.append("relocation")
        else:
            relocation_empty = True

    if used:
        subject["sweep_products"] = used
    return swept_buildings, offsite_raw, reloc_raw, relocation_empty


@paid_call_scope
def build_payload(
    raw: str,
    keyword_type: str,
    address: Optional[str],
    page_size: int,
    property_type: Optional[str],
    max_pages: int = 6,
    *,
    building_id: Optional[str] = None,
    sweep_top: int = 2,
    enable_sweep: bool = False,
    deep_probe: bool = False,
    probe_top: int = 10,
    affiliate_expand: bool = True,
    affiliate_top: Optional[int] = None,
) -> Dict[str, Any]:
    from building_hygiene import clean_records_payload, clean_swept_buildings, summarize_hygiene
    from building_forensics import build_building_forensics

    if isinstance(max_pages, bool) or not isinstance(max_pages, int) or max_pages < 1:
        raise ValueError("max_pages 必须为正整数")
    page_size = min(max(page_size, 1), 10)
    resolved = resolve_enterprise_name(raw)
    enterprise = resolved["enterprise"]
    if not resolved.get("resolved"):
        subject = build_subject(raw, resolved, keyword_type)
        subject["blocked_reason"] = resolved.get("reason") or "企业主体未唯一解析"
        report = _assemble(subject, build_core_analysis({}, {}, {}), [], dry_run=False, profile=None)
        report["data_source"]["blocked_reason"] = subject["blocked_reason"]
        report["data_source"]["data_hygiene"] = summarize_hygiene([])
        report["data_source"]["enabled_modules"] = {"deep_probe_enabled": bool(deep_probe), "sweep_enabled": bool(enable_sweep)}
        return apply_content_review(report)
    profile = resolved.get("profile")  # may be None for direct full-name input

    # If profile not captured during resolution (enterprise name was full), fetch it now
    if not profile:
        fuzzy = _safe_call(T_FUZZY, {"matchKeyword": enterprise, "pageSize": 1})
        profile = _extract_profile(_first_record(fuzzy))

    mk_args: Dict[str, Any] = {"matchKeyword": enterprise, "keywordType": keyword_type}

    details_args: Dict[str, Any] = {"matchKeyword": enterprise, "keywordType": keyword_type, "pageSize": page_size}
    if address:
        details_args["address"] = address

    raw_details = collect_detail_pages(_safe_call, T_OFFICE_DETAILS, details_args,
                                       get_rows=_first_list, get_total=_safe_total, is_error=_is_api_error,
                                       max_pages=max_pages)
    raw_stats = _safe_call(T_OFFICE_STATS, mk_args)

    # Building query: try estate-name-based lookup first, fall back to generic query
    if address or property_type:
        building_args: Dict[str, Any] = {"pageSize": page_size}
        if address:
            building_args["address"] = address
        if property_type:
            building_args["estatePropertyType"] = property_type
        raw_building = collect_detail_pages(_safe_call, T_BUILDING_QUERY, building_args,
                                            get_rows=_first_list, get_total=_safe_total, is_error=_is_api_error,
                                            max_pages=max_pages)
    else:
        raw_building = _query_buildings_for_estates(raw_details, page_size)

    # First-step MCP data hygiene BEFORE aggregation/forensics/deliverables
    details, d_aud = clean_records_payload(
        raw_details, dataset="办公地址明细", key_fields=("officeAddress", "estateName", "estateId"),
    )
    stats, s_aud = clean_records_payload(
        raw_stats, dataset="办公城市统计", key_fields=("city", "name"), count_fields=("count", "num", "officeAddressCount"),
    )
    building, b_aud = clean_records_payload(
        raw_building, dataset="楼宇查询明细", key_fields=("estateId", "estateName"),
        count_fields=("estateEnterpriseCount",),
    )
    hygiene_audits: List[Dict[str, Any]] = [d_aud, s_aud, b_aud]

    subject = build_subject(raw, resolved, keyword_type)
    market_building_query = bool(address or property_type)
    subject["building_query_scope"] = "independent_market_filter" if market_building_query else "explicit_estate_id_association"
    # Address filtering scopes the office-address counts; a property-type-only
    # market search leaves the enterprise office totals unfiltered.
    subject["address_filtered"] = bool(address)

    swept_buildings = None
    offsite_raw = None
    reloc_raw = None
    relocation_empty = False
    raw_swept_for_pag: List[Dict[str, Any]] = []
    if enable_sweep:
        raw_swept, offsite_raw, reloc_raw, relocation_empty = _collect_sweep_data(
            enterprise,
            keyword_type,
            details,
            building,
            building_id=building_id,
            sweep_top=sweep_top,
            page_size=page_size,
            max_pages=max_pages,
            subject=subject,
        )
        raw_swept_for_pag = list(raw_swept)
        swept_buildings, sw_auds = clean_swept_buildings(raw_swept)
        hygiene_audits.extend(sw_auds)

    # Enterprise-level Current vs Historical litigation dual-track risk split (single-MCP closed loop)
    from risk_time_split import analyze_risk_bundle_dual
    ent_lit_raw = _safe_call(T_LITIGATION, {"matchKeyword": enterprise, "keywordType": keyword_type})
    ent_risk_dual = (
        analyze_risk_bundle_dual(litigation_profile=ent_lit_raw)
        if isinstance(ent_lit_raw, dict) and not _is_api_error(ent_lit_raw)
        else {}
    )
    if ent_risk_dual:
        ent_risk_dual["scope_label"] = f"目标企业主体（{enterprise}）"
        subject.setdefault("sweep_products", [])
        if "litigation" not in subject["sweep_products"]:
            subject["sweep_products"].append("litigation")

    data_hygiene = summarize_hygiene(hygiene_audits)

    core = build_core_analysis(details, stats, building, filtered=bool(address), market_building_query=market_building_query)
    metrics = build_metrics(details, stats, building, profile, filtered=bool(address), market_building_query=market_building_query)
    report = apply_content_review(_assemble(subject, core, metrics, dry_run=False, profile=profile, tool_errors=_failed_tools({"企业办公地址详情": details, "企业办公地址统计": stats, "楼宇查询": building})))
    pag_sources: Dict[str, Any] = {"办公地址明细": details, "楼宇查询": building}
    for sb in raw_swept_for_pag:
        if isinstance(sb.get("_residents_raw"), dict) and sb["_residents_raw"].get("_pagination"):
            pag_sources[f"驻楼明细({sb.get('estateName') or sb.get('estateId')})"] = sb["_residents_raw"]
    report = attach_pagination(report, pag_sources)
    sweep_model = build_building_sweep_model(
        report,
        swept_buildings=swept_buildings if enable_sweep else [],
        offsite_raw=offsite_raw,
        relocation_raw=reloc_raw,
        dry_run=False,
    )
    report["core_analysis"]["building_sweep"] = sweep_model

    # Optional adaptive wholly-owned operating subsidiary spatial expansion (strictly over single building-mcp-server)
    aff_exp: Optional[Dict[str, Any]] = None
    if affiliate_expand:
        from building_cross_probe import probe_wholly_owned_affiliates
        p_total = _safe_total(details) or len(core.get("office_details") or [])
        p_cities = [
            str(r.get("城市") or r.get("所在城市") or "").strip()
            for r in (list(core.get("office_stats") or []) + list(core.get("office_details") or []))
            if isinstance(r, dict)
        ]
        p_buildings = [
            str(r.get("所在楼宇") or "").strip()
            for r in (core.get("office_details") or [])
            if isinstance(r, dict)
        ]
        aff_exp = probe_wholly_owned_affiliates(
            enterprise,
            parent_office_records=int(p_total),
            parent_cities=p_cities,
            parent_buildings=p_buildings,
            max_subs=affiliate_top,
            dry_run=False,
        )
        if aff_exp.get("probed"):
            report["core_analysis"]["affiliate_expansion"] = aff_exp
            shells_filtered = int(aff_exp.get("wholly_shells_filtered") or 0)
            if shells_filtered > 0:
                findings = data_hygiene.setdefault("findings_and_actions", [])
                findings.append({
                    "问题类型": "全资子公司投资/控股壳主体过滤",
                    "发现情况": f"在对外投资清单中检出 {shells_filtered} 家投资、基金、合伙或控股类全资壳主体，无实体办公网点特征。",
                    "处理方式": f"已自动过滤壳主体，优先按成熟度（成立 ≥ 2 年）与注册资本选取 {aff_exp.get('probed_subsidiaries_count', 0)} 家全资运营实体执行空间网点穿透。",
                })

    probe_result: Optional[Dict[str, Any]] = None
    if deep_probe and probe_top > 0:
        from building_cross_probe import probe_resident_tenants
        probe_result = probe_resident_tenants(
            sweep_model.get("resident_enterprises") or [],
            enterprise,
            max_entities=probe_top,
            affiliate_map=(aff_exp or {}).get("group_affiliate_map") or {},
        )
    forensics = build_building_forensics(
        sweep_model,
        probe_result=probe_result,
        affiliate_expansion=aff_exp,
        sweep_enabled=bool(enable_sweep),
        deep_probe_enabled=bool(deep_probe),
        dry_run=False,
    )
    report["core_analysis"]["building_forensics"] = forensics
    if ent_risk_dual and (ent_risk_dual.get("current_items") or ent_risk_dual.get("historical_items")):
        report["risk_dual_track"] = ent_risk_dual
    elif isinstance((probe_result or {}).get("risk_dual_track"), dict) and (probe_result or {}).get("risk_dual_track"):
        report["risk_dual_track"] = probe_result["risk_dual_track"]
    report.setdefault("data_source", {})["data_hygiene"] = data_hygiene
    if relocation_empty or not sweep_model.get("relocation_signals"):
        report["data_source"]["relocation_status"] = "empty"
    report["data_source"]["enabled_modules"] = {
        "analysis_mode": "enterprise",
        "deep_probe_enabled": bool(deep_probe),
        "sweep_enabled": bool(enable_sweep),
        "affiliate_expand_enabled": bool(affiliate_expand),
    }
    report.setdefault("subject", {})["analysis_mode"] = "enterprise"
    report["subject"]["mode_label"] = MODE_LABELS["enterprise"]
    return synthesize_building_conclusions(report)


# --------------------------------------------------------------------------- #
# Building-First / Multi-Building Compare / Region Scan Mode Pipeline
# --------------------------------------------------------------------------- #

def _dedup_building_query_rows(rows: Sequence[Mapping[str, Any]]) -> tuple[List[Dict[str, Any]], int]:
    """Deduplicate building_query rows by estateId, keeping highest estateEnterpriseCount while preserving rich metadata."""
    by_id: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []
    dups = 0
    for r in rows:
        if not isinstance(r, Mapping):
            continue
        eid = _text(r.get("estateId")).strip()
        if not eid:
            continue
        cnt = _int(r.get("estateEnterpriseCount")) or 0
        if eid in by_id:
            dups += 1
            prev = by_id[eid]
            prev_cnt = _int(prev.get("estateEnterpriseCount")) or 0
            if cnt > prev_cnt:
                merged = dict(r)
                if not _address_value(merged.get("estateAddress")) and _address_value(prev.get("estateAddress")):
                    merged["estateAddress"] = prev.get("estateAddress")
                if not _text(merged.get("estatePropertyType")).strip() and _text(prev.get("estatePropertyType")).strip():
                    merged["estatePropertyType"] = prev.get("estatePropertyType")
                by_id[eid] = merged
            else:
                if not _address_value(prev.get("estateAddress")) and _address_value(r.get("estateAddress")):
                    prev["estateAddress"] = r.get("estateAddress")
                if not _text(prev.get("estatePropertyType")).strip() and _text(r.get("estatePropertyType")).strip():
                    prev["estatePropertyType"] = r.get("estatePropertyType")
        else:
            by_id[eid] = dict(r)
            order.append(eid)
    return [by_id[k] for k in order], dups


def _rank_building_candidates(rows: Sequence[Mapping[str, Any]], keyword: str) -> List[Dict[str, Any]]:
    """Rank deduped building_query rows by exact/prefix relevance + tenant scale."""
    kw = _text(keyword).strip().lower()

    def _key(r: Mapping[str, Any]) -> tuple[int, int, str]:
        nm = _text(r.get("estateName")).strip()
        nm_l = nm.lower()
        cnt = _int(r.get("estateEnterpriseCount")) or 0
        if kw and nm_l == kw:
            tier = 0
        elif kw and nm_l.startswith(kw):
            tier = 1
        elif kw and kw in nm_l:
            tier = 2
        else:
            tier = 3
        return (tier, -cnt, nm)

    return sorted([dict(r) for r in rows], key=_key)


def _search_building_candidates_live(
    keyword: Optional[str] = None,
    *,
    address: Optional[str] = None,
    property_type: Optional[str] = None,
    max_scan_pages: int = 3,
    page_size: int = 10,
) -> tuple[List[Dict[str, Any]], int, Optional[int]]:
    """Fetch 1..max_scan_pages of building_query, deduplicate by estateId & early-stop on strong exact match."""
    raw_rows: List[Dict[str, Any]] = []
    upstream_total: Optional[int] = None
    kw_l = _text(keyword).strip().lower()
    for page_idx in range(1, max(1, max_scan_pages) + 1):
        q_args: Dict[str, Any] = {"pageIndex": page_idx, "pageSize": min(max(page_size, 1), 10)}
        if keyword:
            q_args["matchKeyword"] = keyword
        if address:
            q_args["address"] = address
        if property_type:
            q_args["estatePropertyType"] = property_type
        res = _safe_call(T_BUILDING_QUERY, q_args)
        if _is_api_error(res):
            break
        if upstream_total is None:
            upstream_total = _int(_safe_total(res))
        page_rows = [r for r in _first_list(res) if isinstance(r, dict)]
        if not page_rows:
            break
        raw_rows.extend(page_rows)
        # Early-stop if exact landmark name with meaningful scale found
        if kw_l and any(
            _text(r.get("estateName")).strip().lower() == kw_l and (_int(r.get("estateEnterpriseCount")) or 0) >= 20
            for r in page_rows
        ):
            break
        if upstream_total is not None and len(raw_rows) >= upstream_total:
            break
        if len(page_rows) < q_args["pageSize"]:
            break
    deduped, dup_count = _dedup_building_query_rows(raw_rows)
    ranked = _rank_building_candidates(deduped, keyword or "") if keyword else sorted(
        deduped, key=lambda r: (-(_int(r.get("estateEnterpriseCount")) or 0), _text(r.get("estateName")))
    )
    return ranked, dup_count, upstream_total


def _extract_region_filter_tokens(address: Optional[str]) -> tuple[str, str]:
    """Return (province_short, city_short) from normalized comma address string."""
    if not address:
        return "", ""
    segs = [s.strip() for s in re.split(r"[,，\s]+", str(address).strip()) if s.strip()]
    if not segs:
        return "", ""

    def _strip_suffix(tok: str) -> str:
        return re.sub(r"(?:壮族自治区|回族自治区|维吾尔自治区|自治区|特别行政区|省|市)$", "", tok).strip()

    if len(segs) >= 2:
        return _strip_suffix(segs[0]), _strip_suffix(segs[1])
    tok0 = _strip_suffix(segs[0])
    if tok0 in ("北京", "上海", "天津", "重庆"):
        return tok0, tok0
    return tok0, ""


def _discover_regional_carriers_live(
    address: Optional[str],
    property_type: Optional[str],
    *,
    keyword: Optional[str] = None,
    max_pages: int = 6,
) -> tuple[List[Dict[str, Any]], int, Optional[int]]:
    """Multi-channel regional carrier recall: broad city pages + archetype seed probes + geo verification + scale rank."""
    raw_rows: List[Dict[str, Any]] = []
    upstream_broad_total: Optional[int] = None
    broad_pages = max(6, min(10, max(1, int(max_pages)) * 3))

    for page_idx in range(1, broad_pages + 1):
        q_args: Dict[str, Any] = {"pageIndex": page_idx, "pageSize": 10}
        if keyword:
            q_args["matchKeyword"] = keyword
        if address:
            q_args["address"] = address
        if property_type:
            q_args["estatePropertyType"] = property_type
        res = _safe_call(T_BUILDING_QUERY, q_args)
        if _is_api_error(res):
            break
        if upstream_broad_total is None:
            upstream_broad_total = _int(_safe_total(res))
        page_rows = [r for r in _first_list(res) if isinstance(r, dict)]
        if not page_rows:
            break
        raw_rows.extend(page_rows)
        if upstream_broad_total is not None and page_idx * 10 >= upstream_broad_total:
            break
        if len(page_rows) < 10:
            break

    prov_short, city_short = _extract_region_filter_tokens(address)

    # Because upstream building_query is unsorted, probe property-type archetype seeds to recall true flagship carriers
    if not keyword and (upstream_broad_total is None or upstream_broad_total > len(raw_rows)):
        if property_type == "产业园":
            seeds = ([f"{city_short}软件园", f"{city_short}科技园"] if city_short else []) + [
                "软件园", "科技园", "科技产业园", "产业园", "创业园", "创新园", "工业园", "孵化", "基地"
            ]
        elif property_type == "写字楼":
            seeds = ([f"{city_short}中心", f"{city_short}国际中心"] if city_short else []) + [
                "国际中心", "金融中心", "商务中心", "科技大厦", "大厦", "广场", "中心", "总部"
            ]
        elif property_type == "综合体":
            seeds = ([f"{city_short}中心", f"{city_short}广场"] if city_short else []) + [
                "综合体", "中心", "广场", "国际", "万象", "万达"
            ]
        else:
            seeds = ([f"{city_short}软件园", f"{city_short}中心"] if city_short else []) + [
                "软件园", "科技园", "产业园", "国际中心", "金融中心", "大厦", "广场", "基地"
            ]

        seen_seeds: set[str] = set()
        for seed in seeds:
            if not seed or seed in seen_seeds:
                continue
            seen_seeds.add(seed)
            for page_idx in (1, 2):
                s_args: Dict[str, Any] = {"matchKeyword": seed, "pageIndex": page_idx, "pageSize": 10}
                if address:
                    s_args["address"] = address
                if property_type:
                    s_args["estatePropertyType"] = property_type
                s_res = _safe_call(T_BUILDING_QUERY, s_args)
                if _is_api_error(s_res):
                    break
                s_rows = [r for r in _first_list(s_res) if isinstance(r, dict)]
                if not s_rows:
                    break
                raw_rows.extend(s_rows)
                if len(s_rows) < 10:
                    break

    # Strict geographic verification filter to eliminate cross-city noise
    if city_short or prov_short:
        filtered_rows: List[Dict[str, Any]] = []
        for r in raw_rows:
            ea = r.get("estateAddress")
            loc_blob = f"{_address_province(ea)} {_address_city(ea)} {_address_district(ea)} {_address_value(ea)}".strip()
            if loc_blob:
                if city_short and city_short not in loc_blob:
                    continue
                if not city_short and prov_short and prov_short not in loc_blob:
                    continue
            filtered_rows.append(r)
        raw_rows = filtered_rows

    deduped, dup_count = _dedup_building_query_rows(raw_rows)
    ranked = sorted(
        deduped,
        key=lambda r: (-(_int(r.get("estateEnterpriseCount")) or 0), _text(r.get("estateName"))),
    )
    return ranked, dup_count, upstream_broad_total


def _sweep_explicit_buildings(
    targets: Sequence[tuple[str, str, Dict[str, Any]]],
    *,
    page_size: int,
    max_pages: int,
    subject: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Run all 6 building-native MCP tools on each resolved target estateId (always calling basic_info)."""
    avail = _available_tool_names()
    used: List[str] = []
    sweep_page = min(max(page_size, 1), 10)
    swept_buildings: List[Dict[str, Any]] = []

    for eid, scope_label, query_hint in targets:
        basic: Dict[str, Any] = dict(query_hint or {})
        if not avail or T_BUILDING_BASIC in avail:
            res_b = _safe_call(T_BUILDING_BASIC, {"matchKeyword": eid})
            rec_b = _first_record(res_b)
            if rec_b:
                basic.update(rec_b)
        basic.setdefault("estateId", eid)

        tstats = _safe_call(T_RESIDENT_TYPE, {"matchKeyword": eid}) if (not avail or T_RESIDENT_TYPE in avail) else {}
        if not _is_api_error(tstats) and "resident_type" not in used:
            used.append("resident_type")

        dstats = _safe_call(T_RESIDENT_DIST, {"matchKeyword": eid}) if (not avail or T_RESIDENT_DIST in avail) else {}
        if not _is_api_error(dstats) and "resident_dist" not in used:
            used.append("resident_dist")

        residents_raw = (
            collect_detail_pages(
                _safe_call,
                T_RESIDENT_DETAILS,
                {"matchKeyword": eid, "pageSize": sweep_page},
                get_rows=_first_list,
                get_total=_safe_total,
                is_error=_is_api_error,
                max_pages=max(1, max_pages),
                page_plan=large_page_plan,
            )
            if (not avail or T_RESIDENT_DETAILS in avail)
            else {}
        )
        if not _is_api_error(residents_raw) and "resident_details" not in used:
            used.append("resident_details")

        fence = _safe_call(T_FENCE, {"matchKeyword": eid}) if (not avail or T_FENCE in avail) else {}
        if not _is_api_error(fence) and "fence" not in used:
            used.append("fence")

        yearbook = _safe_call(T_YEARBOOK, {"matchKeyword": eid}) if (not avail or T_YEARBOOK in avail) else {}
        if not _is_api_error(yearbook) and "yearbook" not in used:
            used.append("yearbook")

        swept_buildings.append({
            "estateId": eid,
            "estateName": basic.get("estateName") or query_hint.get("estateName") or eid,
            "estatePropertyType": basic.get("estatePropertyType") or query_hint.get("estatePropertyType") or "-",
            "estateAddress": basic.get("estateAddress") or query_hint.get("estateAddress") or "-",
            "association_scope": scope_label,
            "basic_info": basic,
            "type_stats": tstats if isinstance(tstats, dict) and not _is_api_error(tstats) else {},
            "dist_stats": dstats if isinstance(dstats, dict) and not _is_api_error(dstats) else {},
            "fence": fence if isinstance(fence, dict) and not _is_api_error(fence) else {},
            "yearbook": yearbook if isinstance(yearbook, dict) and not _is_api_error(yearbook) else {},
            "residents": _first_list(residents_raw),
            "residents_total": _int(_safe_total(residents_raw)),
            "_residents_raw": residents_raw if isinstance(residents_raw, dict) else {},
        })

    if used:
        subject["sweep_products"] = used
    return swept_buildings


def _build_building_mode_core_and_metrics(
    subject: Mapping[str, Any],
    sweep_model: Mapping[str, Any],
    forensics: Mapping[str, Any],
    candidate_rows: Sequence[Mapping[str, Any]],
    *,
    upstream_candidate_total: Optional[int] = None,
) -> tuple[Dict[str, Any], List[Dict[str, Any]], str]:
    """Assemble building-native core_analysis sections, KPI metrics & abstract (zero enterprise shells)."""
    swept = list(sweep_model.get("swept_buildings") or [])
    residents = list(sweep_model.get("resident_enterprises") or [])
    prestige = list(forensics.get("building_prestige_profiles") or [])
    fkpis = forensics.get("summary_kpis") if isinstance(forensics.get("summary_kpis"), Mapping) else {}
    mode = str(subject.get("analysis_mode") or "building")

    total_ents = sum(int(b.get("total_enterprises") or 0) for b in swept if str(b.get("total_enterprises") or "").isdigit())
    total_off = sum(int(b.get("office_settle_count") or 0) for b in swept if str(b.get("office_settle_count") or "").isdigit())
    total_ht = int(fkpis.get("elite_high_tech_total") or 0)
    total_giant = int(fkpis.get("elite_giant_total") or 0)
    onsite_n = int(fkpis.get("onsite_partner_count") or 0)

    b_overview_rows = [
        {
            "楼宇名称": b.get("estate_name", "-"),
            "楼宇ID": b.get("estate_id", "-"),
            "楼宇类型": b.get("property_type", "-"),
            "所在城市": b.get("city", "-"),
            "入驻总数": b.get("total_enterprises", "-"),
            "实际办公入驻": b.get("office_settle_count", "-"),
            "在租均价": b.get("avg_rent_price", "-"),
            "物业费": b.get("property_costs", "-"),
        }
        for b in swept
    ]
    swept_id_set = {str(b.get("estate_id") or "").strip() for b in swept if str(b.get("estate_id") or "").strip()}
    cand_table = _building_rows({"resultList": list(candidate_rows)}, swept_ids=swept_id_set)
    ind_rows = list(forensics.get("industry_clusters") or [])
    yb_rows = [y for b in swept for y in (b.get("yearbook") or [])]

    # Regional funnel & district distribution summary
    dist_map: Dict[str, Dict[str, Any]] = {}
    scale_500 = 0
    scale_100 = 0
    scale_20 = 0
    for c in cand_table:
        cnt_n = int(c.get("入驻企业数数值") or 0)
        if cnt_n >= 500:
            scale_500 += 1
        if cnt_n >= 100:
            scale_100 += 1
        if cnt_n >= 20:
            scale_20 += 1
        dist_nm = str(c.get("所在区县") or "").strip()
        if dist_nm and dist_nm != "-":
            ent = dist_map.setdefault(dist_nm, {"district": dist_nm, "carrier_count": 0, "enterprise_sum": 0, "top_carrier": "", "top_count": -1})
            ent["carrier_count"] += 1
            ent["enterprise_sum"] += cnt_n
            if cnt_n > ent["top_count"]:
                ent["top_count"] = cnt_n
                ent["top_carrier"] = str(c.get("楼宇名称") or "-")
    dist_list = sorted(
        [
            {
                "district": v["district"],
                "carrier_count": v["carrier_count"],
                "enterprise_sum": v["enterprise_sum"],
                "top_carrier": v["top_carrier"],
            }
            for v in dist_map.values()
        ],
        key=lambda x: (-x["carrier_count"], -x["enterprise_sum"], x["district"]),
    )
    reg_tot = int(upstream_candidate_total) if upstream_candidate_total is not None else len(cand_table)
    region_funnel: Dict[str, Any] = {
        "region_total": max(reg_tot, len(cand_table)),
        "candidate_pool_count": len(cand_table),
        "deep_swept_count": len(swept),
        "scale_500_plus_count": scale_500,
        "scale_100_plus_count": scale_100,
        "scale_20_plus_count": scale_20,
        "district_count": len(dist_list),
        "district_distribution": dist_list,
    }

    if mode == "region_scan":
        sections = [
            {"key": "building_overview", "title": "头部标杆载体资产档案与硬件参数", "kind": "table"},
            {"key": "building_query", "title": "区域优选载体全量排行榜", "kind": "table"},
            {"key": "building_prestige", "title": "头部标杆载体含金量、名企密度与近 3 年景气度", "kind": "table"},
            {"key": "building_industries", "title": "驻楼行业集群与锚定业态分布", "kind": "bar"},
            {"key": "building_yearbook", "title": "标杆载体历年企业迁入/迁出年鉴", "kind": "line"},
            {"key": "resident_directory", "title": "驻楼企业走访名录", "kind": "table"},
        ]
    else:
        sections = [
            {"key": "building_overview", "title": "目标楼宇资产档案与硬件参数", "kind": "table"},
            {"key": "building_prestige", "title": "楼宇含金量、榜单名企密度与近 3 年景气度", "kind": "table"},
            {"key": "building_industries", "title": "驻楼行业集群与锚定业态分布", "kind": "bar"},
            {"key": "building_yearbook", "title": "楼宇历年企业迁入/迁出年鉴", "kind": "line"},
            {"key": "resident_directory", "title": "驻楼企业走访名录", "kind": "table"},
        ]
        if mode == "building_compare" or len(cand_table) > 1:
            sections.append({"key": "building_query", "title": "同区域/候选楼宇载体清单", "kind": "table"})

    core: Dict[str, Any] = {
        "sections": sections,
        "analysis_mode": mode,
        "building_overview": b_overview_rows,
        "building_prestige": prestige,
        "building_industries": ind_rows,
        "building_yearbook": yb_rows,
        "resident_directory": residents,
        "building_query": cand_table,
        "region_funnel": region_funnel,
        "building_sweep": dict(sweep_model),
        "building_forensics": dict(forensics),
        "office_details": [],
        "office_stats": [],
        "office_province": [],
        "settle_type": [],
        "source_type": [],
        "building_query_scope": mode,
        "scope_note": (
            "按「区域在册载体总量 → 多维去重优选载体榜 → 头部标杆载体深度体检」三级漏斗组织区域筛选分析。"
            if mode == "region_scan"
            else "以目标楼宇/园区载体为分析主体，覆盖基础参数、入驻结构、迁移年鉴与驻楼名录。"
        ),
    }

    target_lbl = str(subject.get("target_name") or subject.get("match_raw") or "目标楼宇")
    if mode == "region_scan":
        metrics: List[Dict[str, Any]] = [
            {"label": "区域在册载体总量", "value": f"{region_funnel['region_total']:,} 个", "hint": "目标区域同类型全部在册楼盘/园区总量"},
            {"label": "优选去重载体名录", "value": f"{len(cand_table)} 个", "hint": f"覆盖 {len(dist_list)} 个区县 · 百企以上高密度载体 {scale_100} 个"},
            {"label": "重点核查的楼宇", "value": f"{len(swept)} 栋", "hint": f"覆盖公开入驻 {total_ents:,} 家（实际办公 {total_off:,} 家）" if total_ents else "涵盖硬件参数、租户结构与迁移年鉴"},
            {"label": "标杆载体科创密度", "value": f"高企 {total_ht} · 专精特新 {total_giant}", "hint": "头部深度体检载体榜单名企全量统计汇总"},
            {"label": "已采驻楼走访名录", "value": f"{len(residents)} 家", "hint": f"含跨城驻场企业 {onsite_n} 家"},
            {"label": "主力锚定业态", "value": str(fkpis.get("anchor_industry") or "-"), "hint": f"行业 CR3：{fkpis.get('industry_cr3_pct') or '-'}"},
        ]
        if forensics.get("deep_probe_enabled"):
            metrics.append({
                "label": "驻楼租户风控与标讯核查",
                "value": f"{fkpis.get('probed_tenants', 0)} 家",
                "hint": f"风险预警 {fkpis.get('high_risk_tenants', 0)} 家 · 活跃标讯 {fkpis.get('active_bid_tenants', 0)} 家",
            })
        dist_preview = "、".join(f"{d['district']}({d['carrier_count']}个)" for d in dist_list[:4])
        dist_clause = f"覆盖 {dist_preview} 等 {len(dist_list)} 个区县，" if dist_list else ""
        top_swept_names = "、".join(str(b.get("estate_name") or "-") for b in swept[:4]) + (" 等" if len(swept) > 4 else "")
        abstract = (
            f"在「{target_lbl}」范围内共检索命中在册载体 {region_funnel['region_total']:,} 个，"
            f"经多维抽样去重构建 {len(cand_table)} 个优选载体排行榜（{dist_clause}其中百企以上高密度载体 {scale_100} 个），"
            f"并对排名领先的 {len(swept)} 大标杆载体（{top_swept_names}）开展硬件、租户结构、近 3 年迁移与风控全维深度体检，"
            f"累计覆盖公开入驻企业 {total_ents:,} 家（实际办公 {total_off:,} 家），"
            f"捕获高企 {total_ht} 家、专精特新/瞪羚 {total_giant} 家及跨城驻场企业 {onsite_n} 家。"
        )
    else:
        metrics = [
            {"label": "深度画像楼宇数", "value": f"{len(swept)} 栋", "hint": "涵盖硬件参数、租户结构与迁移年鉴"},
            {"label": "累计入驻企业总数", "value": f"{total_ents:,} 家" if total_ents else "-", "hint": f"其中实际办公入驻 {total_off:,} 家" if total_off else "官方入驻类型统计"},
            {"label": "高企 / 专精特新密度", "value": f"高企 {total_ht} · 专精特新 {total_giant}", "hint": "来自楼宇榜单名企分布全量统计"},
            {"label": "已采驻楼走访名录", "value": f"{len(residents)} 家", "hint": f"含跨城驻场企业 {onsite_n} 家"},
            {"label": "主力锚定业态", "value": str(fkpis.get("anchor_industry") or "-"), "hint": f"行业 CR3：{fkpis.get('industry_cr3_pct') or '-'}"},
        ]
        if forensics.get("deep_probe_enabled"):
            metrics.append({
                "label": "驻楼租户风控与标讯核查",
                "value": f"{fkpis.get('probed_tenants', 0)} 家",
                "hint": f"风险预警 {fkpis.get('high_risk_tenants', 0)} 家 · 活跃标讯 {fkpis.get('active_bid_tenants', 0)} 家",
            })
        p_desc = "；".join(
            f"「{p['building']}」定级 {p['prestige_tier']}（近3年：{p['yearbook_trend']}）"
            for p in prestige[:3]
        )
        abstract = (
            f"本报告围绕「{target_lbl}」开展空间与客群深度分析，"
            f"共深度画像 {len(swept)} 栋目标楼宇/园区，累计覆盖公开入驻企业 {total_ents:,} 家（实际办公 {total_off:,} 家），"
            f"捕获高企 {total_ht} 家、专精特新/瞪羚 {total_giant} 家及跨城驻场企业 {onsite_n} 家。"
            + (f" 核心定级：{p_desc}。" if p_desc else "")
        )
    return core, metrics, abstract


@paid_call_scope
def build_building_mode_payload(
    intent: Mapping[str, Any],
    *,
    page_size: int = 10,
    max_pages: int = 6,
    sweep_top: Optional[int] = None,
    deep_probe: bool = True,
    probe_top: int = 10,
) -> Dict[str, Any]:
    """End-to-end live MCP pipeline for building / building_compare / region_scan modes."""
    from building_hygiene import clean_swept_buildings, summarize_hygiene
    from building_forensics import build_building_forensics

    mode = str(intent.get("mode") or "building")
    page_size = min(max(page_size, 1), 10)
    b_names = list(intent.get("buildings") or [])
    b_ids = list(intent.get("building_ids") or [])
    addr = intent.get("address")
    ptype = intent.get("property_type")
    reg_kw = intent.get("region_keyword")

    resolved_targets: List[tuple[str, str, Dict[str, Any]]] = []
    seen_eids: set[str] = set()
    all_candidates: List[Dict[str, Any]] = []
    total_dups_removed = 0
    upstream_total: Optional[int] = None

    if b_ids:
        for eid in b_ids[:4]:
            if eid not in seen_eids:
                seen_eids.add(eid)
                resolved_targets.append((eid, "用户显式指定楼宇ID", {"estateId": eid}))
    elif mode in ("building", "building_compare"):
        for nm in b_names[:4]:
            cands, dups, up_tot = _search_building_candidates_live(
                nm,
                address=addr if mode == "building" else None,
                property_type=ptype,
                max_scan_pages=3,
                page_size=10,
            )
            total_dups_removed += dups
            if upstream_total is None:
                upstream_total = up_tot
            all_candidates.extend(cands[:6])
            picked = next((c for c in cands if _text(c.get("estateId")).strip() not in seen_eids), None)
            if picked:
                eid = _text(picked.get("estateId")).strip()
                seen_eids.add(eid)
                resolved_targets.append((eid, f"楼宇检索匹配「{nm}」", picked))
    else:
        # region_scan: multi-channel regional recall + Top 6 flagship deep profiling by default
        top_n = int(sweep_top) if sweep_top is not None else 6
        cands, dups, up_tot = _discover_regional_carriers_live(
            addr,
            ptype,
            keyword=reg_kw,
            max_pages=max_pages,
        )
        total_dups_removed += dups
        upstream_total = up_tot
        all_candidates = list(cands)
        for c in cands[: max(1, top_n)]:
            eid = _text(c.get("estateId")).strip()
            if eid and eid not in seen_eids:
                seen_eids.add(eid)
                resolved_targets.append((eid, f"区域筛选高规模Top载体（{addr or '全国'}）", c))

    # Dedup all_candidates for clean display
    all_candidates, extra_dups = _dedup_building_query_rows(all_candidates)
    total_dups_removed += extra_dups

    target_names_resolved = [
        _text(h.get("estateName")) or eid for eid, _, h in resolved_targets
    ]
    if mode == "region_scan":
        target_display = f"{addr or '全国'}·{ptype or reg_kw or '优质楼宇园区'}筛选"
    elif len(target_names_resolved) >= 2:
        target_display = " vs ".join(target_names_resolved[:3])
    elif target_names_resolved:
        target_display = target_names_resolved[0]
    else:
        target_display = str(intent.get("raw_query") or "目标楼宇")

    subject: Dict[str, Any] = {
        "enterprise": None,
        "target_name": target_display,
        "matchKeyword": target_display,
        "keywordType": "estateId" if b_ids else "buildingName",
        "match_raw": str(intent.get("raw_query") or target_display),
        "resolved": bool(resolved_targets),
        "resolve_reason": str(intent.get("reason") or ""),
        "analysis_mode": mode,
        "mode_label": MODE_LABELS.get(mode, "楼宇深度分析模式"),
        "intent_reason": str(intent.get("reason") or ""),
        "building_query_scope": mode,
    }

    if not resolved_targets:
        subject["blocked_reason"] = f"未在楼宇大数据中检索到匹配「{target_display}」的楼宇/园区记录"
        hyg = summarize_hygiene([])
        return {
            "report_type": REPORT_TYPE,
            "title": f"{target_display} · {MODE_LABELS.get(mode, '楼宇分析报告')}",
            "banner": REPORT_BANNER,
            "subject": subject,
            "abstract": f"未检索到与「{target_display}」匹配的楼宇/园区载体，建议核对楼宇名称或补充所在城市重试。",
            "summary": f"未检索到与「{target_display}」匹配的楼宇/园区载体。",
            "executive_summary": [subject["blocked_reason"]],
            "metrics": [],
            "caliber": build_caliber(subject),
            "core_analysis": {"sections": [], "analysis_mode": mode},
            "representative_records": [],
            "insights": [],
            "data_source": {
                "mcp_server": "building-mcp-server",
                "products": _requested_product_rows(subject),
                "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
                "dry_run": False,
                "blocked_reason": subject["blocked_reason"],
                "data_hygiene": hyg,
                "enabled_modules": {"analysis_mode": mode, "sweep_enabled": True, "deep_probe_enabled": False, "affiliate_expand_enabled": False},
                "quality_report": {"total_sections": 0, "populated_sections": 0, "empty_sections": 0, "coverage_pct": 0},
            },
        }

    raw_swept = _sweep_explicit_buildings(resolved_targets, page_size=page_size, max_pages=max_pages, subject=subject)
    # Refresh target_display with exact basic_info names when estateId was passed
    if b_ids and raw_swept:
        resolved_nms = [_text(x.get("estateName")) for x in raw_swept if _text(x.get("estateName"))]
        if resolved_nms:
            subject["target_name"] = " vs ".join(resolved_nms[:3]) if len(resolved_nms) >= 2 else resolved_nms[0]
            subject["matchKeyword"] = subject["target_name"]

    swept_clean, sw_auds = clean_swept_buildings(raw_swept)
    data_hygiene = summarize_hygiene(sw_auds)
    if total_dups_removed > 0:
        data_hygiene["dedup_removed"] = int(data_hygiene.get("dedup_removed") or 0) + total_dups_removed
        data_hygiene.setdefault("findings_and_actions", []).insert(0, {
            "问题类型": "楼宇检索同 ID 重复记录去重",
            "发现情况": f"上游楼宇检索接口对同一 estateId 存在 {total_dups_removed} 条重复返回记录。",
            "处理方式": "已按 estateId 自动去重归并，保留入驻企业数最完整的楼宇主体记录进入深度画像。",
        })

    stub_payload = {"subject": subject, "core_analysis": {}, "data_source": {"dry_run": False}}
    sweep_model = build_building_sweep_model(
        stub_payload,
        swept_buildings=swept_clean,
        offsite_raw=None,
        relocation_raw=None,
        dry_run=False,
        analysis_mode=mode,
    )

    probe_result: Optional[Dict[str, Any]] = None
    if deep_probe and probe_top > 0:
        from building_cross_probe import probe_resident_tenants
        probe_result = probe_resident_tenants(
            sweep_model.get("resident_enterprises") or [],
            "",
            max_entities=probe_top,
            affiliate_map={},
        )

    forensics = build_building_forensics(
        sweep_model,
        probe_result=probe_result,
        affiliate_expansion=None,
        sweep_enabled=True,
        deep_probe_enabled=bool(deep_probe),
        dry_run=False,
        analysis_mode=mode,
    )

    core, metrics, abstract = _build_building_mode_core_and_metrics(
        subject, sweep_model, forensics, all_candidates, upstream_candidate_total=upstream_total,
    )
    quality = _quality_report(core)
    rep_records = [
        {
            "企业名称": r.get("enterprise", "-"),
            "所在楼宇": r.get("building_name", "-"),
            "入驻分类": r.get("settle_class", "-"),
            "驻场城市": r.get("office_city", "-"),
            "注册城市": r.get("reg_city", "-"),
        }
        for r in (sweep_model.get("resident_enterprises") or [])[:20]
    ]
    report: Dict[str, Any] = {
        "report_type": REPORT_TYPE,
        "title": f"{subject['target_name']} · {MODE_LABELS.get(mode, '楼宇深度分析报告')}",
        "banner": REPORT_BANNER,
        "subject": subject,
        "abstract": abstract,
        "summary": abstract,
        "executive_summary": [abstract[:140]],
        "metrics": metrics,
        "caliber": build_caliber(subject),
        "risk_dual_track": dict((probe_result or {}).get("risk_dual_track") or {}),
        "core_analysis": core,
        "representative_records": rep_records,
        "insights": [],
        "data_source": {
            "mcp_server": "building-mcp-server",
            "products": _requested_product_rows(subject),
            "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "dry_run": False,
            "tool_errors": [],
            "data_hygiene": data_hygiene,
            "enabled_modules": {
                "analysis_mode": mode,
                "sweep_enabled": True,
                "deep_probe_enabled": bool(deep_probe),
                "affiliate_expand_enabled": False,
            },
            "quality_report": quality,
        },
    }
    b_pag_sources: Dict[str, Any] = {}
    for sb in raw_swept:
        if isinstance(sb.get("_residents_raw"), dict) and sb["_residents_raw"].get("_pagination"):
            b_pag_sources[f"驻楼明细({sb.get('estateName') or sb.get('estateId')})"] = sb["_residents_raw"]
    if b_pag_sources:
        report = attach_pagination(report, b_pag_sources)
    return synthesize_building_conclusions(report)


def build_building_dry_run_payload(
    intent: Mapping[str, Any],
    *,
    deep_probe: bool = True,
) -> Dict[str, Any]:
    """Offline deterministic dry-run skeleton for building / building_compare / region_scan modes."""
    from building_hygiene import summarize_hygiene
    from building_forensics import build_building_forensics

    mode = str(intent.get("mode") or "building")
    b_names = list(intent.get("buildings") or [])
    if mode == "region_scan":
        target_display = f"{intent.get('address') or '广东省,深圳市'}·{intent.get('property_type') or '产业园'}筛选"
    elif len(b_names) >= 2:
        target_display = " vs ".join(b_names[:3])
    elif b_names:
        target_display = b_names[0]
    else:
        target_display = str(intent.get("raw_query") or "示例科技生态园")

    subject: Dict[str, Any] = {
        "enterprise": None,
        "target_name": target_display,
        "matchKeyword": target_display,
        "keywordType": "buildingName",
        "match_raw": str(intent.get("raw_query") or target_display),
        "resolved": True,
        "resolve_reason": str(intent.get("reason") or "样例演练"),
        "analysis_mode": mode,
        "mode_label": MODE_LABELS.get(mode, "楼宇深度分析模式"),
        "intent_reason": str(intent.get("reason") or ""),
        "building_query_scope": mode,
    }
    stub_payload = {"subject": subject, "core_analysis": {}, "data_source": {"dry_run": True}}
    sweep_model = build_building_sweep_model(stub_payload, swept_buildings=None, dry_run=True, analysis_mode=mode)
    # In single-building dry-run, focus on primary building; in compare/region keep both!
    if mode == "building" and len(sweep_model.get("swept_buildings") or []) > 1:
        b0 = sweep_model["swept_buildings"][0]
        if b_names:
            b0 = {**b0, "estate_name": b_names[0]}
        sweep_model["swept_buildings"] = [b0]
        sweep_model["resident_enterprises"] = [
            {**r, "building_name": b0["estate_name"]}
            for r in (sweep_model.get("resident_enterprises") or [])[:4]
        ]
        sweep_model["kpis"]["swept_building_count"] = 1
        sweep_model["kpis"]["swept_resident_count"] = len(sweep_model["resident_enterprises"])

    forensics = build_building_forensics(
        sweep_model,
        affiliate_expansion=None,
        sweep_enabled=True,
        deep_probe_enabled=bool(deep_probe),
        dry_run=True,
        analysis_mode=mode,
    )
    cand_rows = [
        {
            "estateId": b.get("estate_id"),
            "estateName": b.get("estate_name"),
            "estatePropertyType": b.get("property_type"),
            "estateAddress": b.get("address"),
            "estateEnterpriseCount": b.get("total_enterprises"),
        }
        for b in (sweep_model.get("swept_buildings") or [])
    ]
    dry_upstream_tot: Optional[int] = None
    if mode == "region_scan":
        dry_upstream_tot = 1280
        cand_rows.extend([
            {
                "estateId": "SAMPLE-ESTATE-003",
                "estateName": "示例高新软件产业园",
                "estatePropertyType": intent.get("property_type") or "产业园",
                "estateAddress": {"province": "广东省", "city": "深圳市", "district": "南山区", "value": "广东省深圳市南山区高新南九道18号（样例）"},
                "estateEnterpriseCount": 620,
            },
            {
                "estateId": "SAMPLE-ESTATE-004",
                "estateName": "示例福田新一代信息技术产业园",
                "estatePropertyType": intent.get("property_type") or "产业园",
                "estateAddress": {"province": "广东省", "city": "深圳市", "district": "福田区", "value": "广东省深圳市福田区梅林街道中康路（样例）"},
                "estateEnterpriseCount": 410,
            },
            {
                "estateId": "SAMPLE-ESTATE-005",
                "estateName": "示例宝安智能制造科技园",
                "estatePropertyType": intent.get("property_type") or "产业园",
                "estateAddress": {"province": "广东省", "city": "深圳市", "district": "宝安区", "value": "广东省深圳市宝安区新安街道创业二路（样例）"},
                "estateEnterpriseCount": 265,
            },
            {
                "estateId": "SAMPLE-ESTATE-006",
                "estateName": "示例龙岗大运数字创新园",
                "estatePropertyType": intent.get("property_type") or "产业园",
                "estateAddress": {"province": "广东省", "city": "深圳市", "district": "龙岗区", "value": "广东省深圳市龙岗区龙城街道青春路（样例）"},
                "estateEnterpriseCount": 148,
            },
        ])
        cand_rows.sort(key=lambda r: (-(_int(r.get("estateEnterpriseCount")) or 0), _text(r.get("estateName"))))
    core, metrics, abstract = _build_building_mode_core_and_metrics(
        subject, sweep_model, forensics, cand_rows, upstream_candidate_total=dry_upstream_tot,
    )
    data_hygiene = summarize_hygiene([])
    from risk_time_split import analyze_risk_bundle_dual
    dry_dual = analyze_risk_bundle_dual(
        litigation_profile={
            "edTotal": 0,
            "limitedTotal": 0,
            "enforcementTotal": 2,
            "enforcementList": [
                {"efCaseCreateTime": "2026-08-12", "efCaseNumberDetail": "(2026)粤03执512号"},
                {"efCaseCreateTime": "2023-10-04", "efCaseNumberDetail": "(2023)粤03执109号"},
            ],
            "caKaitingTotal": 3,
            "caKaitingList": [
                {"caRelatedCaseNumber": "(2026)粤03民初88号"},
                {"caRelatedCaseNumber": "(2023)粤03民初412号"},
            ],
        }
    )
    report: Dict[str, Any] = {
        "report_type": REPORT_TYPE,
        "title": f"{target_display} · {MODE_LABELS.get(mode, '楼宇深度分析报告')}",
        "banner": REPORT_BANNER,
        "subject": subject,
        "abstract": abstract,
        "summary": abstract,
        "executive_summary": [abstract[:140]],
        "metrics": metrics,
        "caliber": build_caliber(subject),
        "risk_dual_track": dry_dual,
        "core_analysis": core,
        "representative_records": [],
        "insights": [],
        "data_source": {
            "mcp_server": "building-mcp-server",
            "products": _requested_product_rows(subject),
            "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "dry_run": True,
            "tool_errors": [],
            "data_hygiene": data_hygiene,
            "enabled_modules": {
                "analysis_mode": mode,
                "sweep_enabled": True,
                "deep_probe_enabled": bool(deep_probe),
                "affiliate_expand_enabled": False,
            },
            "quality_report": _quality_report(core),
        },
    }
    return synthesize_building_conclusions(report)


@paid_call_scope
def build_footprint_mode_payload(
    raw: str,
    keyword_type: str = "name",
    page_size: int = 10,
    max_pages: int = 6,
) -> Dict[str, Any]:
    """End-to-end live single-MCP pipeline for `--mode footprint` (National Offsite & Cross-Province Expansion)."""
    from building_scenarios import assemble_footprint_payload, build_footprint_expansion_model

    if isinstance(max_pages, bool) or not isinstance(max_pages, int) or max_pages < 1:
        raise ValueError("max_pages 必须为正整数")
    office_ps = min(max(int(page_size), 1), 10)
    resolved = resolve_enterprise_name(raw)
    enterprise = resolved["enterprise"] or raw.strip()
    profile = resolved.get("profile")
    if not profile and enterprise:
        fuzzy = _safe_call(T_FUZZY, {"matchKeyword": enterprise, "pageSize": 1})
        profile = _extract_profile(_first_record(fuzzy))

    mk_args: Dict[str, Any] = {"matchKeyword": enterprise, "keywordType": keyword_type}

    offsite_raw = _safe_call(T_OFFSITE, mk_args)
    stats_raw = _safe_call(T_OFFICE_STATS, mk_args)
    details_raw = collect_detail_pages(
        _safe_call,
        T_OFFICE_DETAILS,
        {"matchKeyword": enterprise, "keywordType": keyword_type, "pageSize": office_ps},
        get_rows=_first_list,
        get_total=_safe_total,
        is_error=_is_api_error,
        max_pages=max_pages,
    )
    invest_raw = _safe_call(T_INVEST, {"keyword": enterprise})
    bidding_raw = collect_detail_pages(
        _safe_call,
        T_BIDDING,
        {"matchKeyword": enterprise, "keywordType": keyword_type, "pageSize": 50},
        get_rows=_first_list,
        get_total=_safe_total,
        is_error=_is_api_error,
        max_pages=max_pages,
    )
    litigation_raw = _safe_call(T_LITIGATION, mk_args)
    relocation_raw = _safe_call(T_RELOCATION, mk_args)

    pag_info: Dict[str, Any] = {}
    if isinstance(details_raw, dict) and isinstance(details_raw.get("_pagination"), dict):
        pag_info["办公地址明细"] = details_raw["_pagination"]
    if isinstance(bidding_raw, dict) and isinstance(bidding_raw.get("_pagination"), dict):
        pag_info["区域招投标记录"] = bidding_raw["_pagination"]

    model = build_footprint_expansion_model(
        enterprise=enterprise,
        profile=profile,
        offsite_raw=offsite_raw,
        office_stats_raw=stats_raw,
        office_details_raw=details_raw,
        invest_raw=invest_raw,
        bidding_raw=bidding_raw,
        litigation_raw=litigation_raw,
        relocation_raw=relocation_raw,
        pagination_info=pag_info,
        dry_run=False,
    )
    return assemble_footprint_payload(model, dry_run=False)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Compose a building/enterprise spatial intelligence report via building-mcp-server (auto-detects Enterprise / Single Building / Multi-Building Compare / Region Scan / Footprint modes)."
    )
    parser.add_argument(
        "--mode",
        choices=["auto", "enterprise", "building", "building_compare", "region_scan", "footprint"],
        default="auto",
        help="显式指定分析模式（默认 auto 自动路由；footprint 为全国异地办公与跨省扩张足迹专项）",
    )
    parser.add_argument("--query", default=None, help="客户原始需求或分析对象（自动识别切换：企业网点 / 单楼宇深挖 / 多楼宇对比 / 区域园区筛选）")
    parser.add_argument("--enterprise", default=None, help="显式指定企业全称或关键词（进入企业网点与全资穿透模式）")
    parser.add_argument("--building", default=None, help="显式指定单栋或多栋楼宇/园区名称（逗号或 vs 分隔自动进入横向对标）")
    parser.add_argument("--keyword-type", default="name", help="企业主体类型：name/nameId/regNumber/socialCreditCode")
    parser.add_argument("--address", default=None, help="地区筛选（支持省市名称或逗号分隔，如 广东省,深圳市 或 北京）")
    parser.add_argument("--property-type", default=None, help="楼宇类型（写字楼/产业园/综合体/公寓酒店/展会中心）")
    parser.add_argument("--building-id", default=None, help="显式指定楼宇 ID（estateId；无 --enterprise 时直接进入楼宇模式，支持逗号分隔多楼）")
    parser.add_argument("--sweep-top", type=int, default=None, help="深度画像楼宇数量上限（企业模式默认 2，区域扫描模式默认 6）")
    parser.add_argument("--no-sweep", action="store_true", help="企业模式下禁用园区走访与异地/搬迁扩展核查，交付物自动省略对应板块")
    parser.add_argument("--probe-top", type=int, default=10, help="重点驻楼企业风控与标讯核查上限（默认 10）")
    parser.add_argument("--no-deep-probe", action="store_true", help="关闭驻楼企业风控与标讯核查，交付物自动省略对应板块")
    parser.add_argument("--affiliate-top", type=int, default=None, help="全资运营子公司空间穿透数量上限（默认自适应：母体<15条查6家，≥15条查4家）")
    parser.add_argument("--no-affiliate-expand", action="store_true", help="关闭全资运营子公司网点穿透扩展，交付物彻底隐藏全资子公司穿透板块")
    parser.add_argument("--page-size", type=int, default=10, help="明细分页大小（最多 10）")
    parser.add_argument("--max-pages", type=int, default=6, help="规划的明细付费调用页数上限，默认 6")
    parser.add_argument("--dry-run", action="store_true", help="不调用真实 MCP，使用样例数据组装报告骨架")
    parser.add_argument("--output", help="输出 JSON 路径；省略则打印到 stdout")
    parser.add_argument("--report-output", help="同时输出 HTML 报告（.html）与 Markdown 报告（.md）")
    parser.add_argument("--pdf-output", help="额外输出 PDF 报告（.pdf）；需要 Playwright + Chromium")
    parser.add_argument("--no-deliverables", action="store_true", help="跳过空间分布看板 HTML 与走访名录 Excel")
    args = parser.parse_args()

    if args.max_pages is not None and args.max_pages < 1:
        raise SystemExit("--max-pages 必须为正整数")

    if args.mode == "footprint":
        from building_scenarios import build_footprint_dry_run_payload
        fp_ent = (args.enterprise or args.query or "").strip()
        if not fp_ent and not args.dry_run:
            raise SystemExit("--mode footprint 需要指定 --enterprise 或 --query 企业名称")
        if args.dry_run:
            payload = build_footprint_dry_run_payload(fp_ent or "示例科技集团有限公司")
        else:
            payload = build_footprint_mode_payload(
                fp_ent,
                keyword_type=args.keyword_type,
                page_size=args.page_size,
                max_pages=args.max_pages,
            )
    else:
        try:
            intent = infer_analysis_intent(
                query=args.query,
                enterprise=args.enterprise,
                building=args.building,
                building_id=args.building_id,
                address=args.address,
                property_type=args.property_type,
            )
        except ValueError as exc:
            raise SystemExit(str(exc))

        if args.mode != "auto":
            intent["mode"] = args.mode
            intent["mode_label"] = MODE_LABELS.get(args.mode, intent.get("mode_label", ""))

        sweep_on = not args.no_sweep
        deep_on = not args.no_deep_probe
        aff_on = not args.no_affiliate_expand
        mode = intent["mode"]

        # Live disambiguation for ambiguous short queries without suffixes (e.g. "张江高科" / "国贸")
        if not args.dry_run and mode == "enterprise" and intent.get("ambiguous_fallback") and intent.get("enterprise"):
            ent_try = resolve_enterprise_name(intent["enterprise"])
            if not ent_try.get("resolved"):
                b_cands, _, _ = _search_building_candidates_live(intent["enterprise"], address=intent.get("address"), max_scan_pages=1, page_size=5)
                if b_cands and (_int(b_cands[0].get("estateEnterpriseCount")) or 0) >= 15:
                    mode = "building"
                    intent["mode"] = "building"
                    intent["mode_label"] = MODE_LABELS["building"]
                    intent["buildings"] = [intent["enterprise"]]
                    intent["enterprise"] = None
                    intent["reason"] = f"企业全称未唯一解析，自动改道命中楼宇载体「{b_cands[0].get('estateName')}」（入驻 {b_cands[0].get('estateEnterpriseCount')} 家）"

        if mode in ("building", "building_compare", "region_scan"):
            if args.dry_run:
                payload = build_building_dry_run_payload(intent, deep_probe=deep_on)
            else:
                payload = build_building_mode_payload(
                    intent,
                    page_size=args.page_size,
                    max_pages=args.max_pages,
                    sweep_top=args.sweep_top,
                    deep_probe=deep_on,
                    probe_top=max(0, int(args.probe_top)),
                )
        else:
            ent_target = intent["enterprise"] or ""
            b_id_single = intent["building_ids"][0] if intent["building_ids"] else None
            if args.dry_run:
                payload = build_dry_run_payload(
                    ent_target,
                    args.keyword_type,
                    enable_sweep=sweep_on,
                    deep_probe=deep_on,
                    affiliate_expand=aff_on,
                )
            else:
                payload = build_payload(
                    ent_target,
                    args.keyword_type,
                    intent.get("address"),
                    args.page_size,
                    intent.get("property_type"),
                    args.max_pages,
                    building_id=b_id_single,
                    sweep_top=int(args.sweep_top) if args.sweep_top is not None else 2,
                    enable_sweep=sweep_on,
                    deep_probe=deep_on,
                    probe_top=max(0, int(args.probe_top)),
                    affiliate_expand=aff_on,
                    affiliate_top=args.affiliate_top,
                )
            payload.setdefault("subject", {})["intent_reason"] = intent.get("reason", "")

    payload = prepare_draft(payload)

    deliv_dir: Optional[pathlib.Path] = None
    if not args.no_deliverables:
        if args.report_output:
            deliv_dir = pathlib.Path(args.report_output).expanduser().parent
        elif args.output:
            deliv_dir = pathlib.Path(args.output).expanduser().parent
        if deliv_dir is not None:
            generate_deliverables(payload, deliv_dir)

    if args.output:
        out = pathlib.Path(args.output).expanduser()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json_dumps(payload, pretty=True), encoding="utf-8")
        print_json({"ok": True, "json": str(out), "dry_run": args.dry_run, "deliverables": payload.get("deliverables", [])})
    else:
        print_json(payload)

    if args.report_output:
        base_out = pathlib.Path(args.report_output).expanduser()
        base_out.parent.mkdir(parents=True, exist_ok=True)
        html_path = base_out.with_suffix(".html") if base_out.suffix.lower() not in (".html", ".htm") else base_out
        md_path = html_path.with_suffix(".md")
        pass  # V2: flagship HTML emitted by build_deliverables.py
        pass  # V2: IM brief emitted by build_deliverables.py
        if args.pdf_output:
            pdf_path = pathlib.Path(args.pdf_output).expanduser()
            pdf_path.parent.mkdir(parents=True, exist_ok=True)
            html_to_pdf(render_html(payload), str(pdf_path))
        print_json({
            "ok": True,
            "html": str(html_path),
            "markdown": str(md_path),
            "pdf": str(pdf_path) if args.pdf_output else None,
            "deliverables": payload.get("deliverables", []),
            "dry_run": args.dry_run,
        })


if __name__ == "__main__":
    main()
