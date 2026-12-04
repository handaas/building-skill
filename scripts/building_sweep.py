#!/usr/bin/env python3
"""Domain data model for building-skill GIS/HUD sweep screen and Excel directory."""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Mapping, Optional, Tuple


_ACTUAL_SETTLE_MARKERS = ("办公地址", "实际办公")
_REG_SETTLE_MARKERS = ("工商注册", "注册地址")


def _text(value: Any, limit: int = 0) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        s = value.strip()
        if s.startswith("{") or s.startswith("["):
            try:
                decoded = json.loads(s)
                if isinstance(decoded, (dict, list)):
                    return _text(decoded, limit=limit)
            except (ValueError, TypeError):
                pass
    elif isinstance(value, dict):
        for key in ("value", "address", "name"):
            if value.get(key):
                s = str(value[key]).strip()
                break
        else:
            parts = [str(value[k]).strip() for k in ("province", "city", "district", "street") if value.get(k)]
            s = " ".join(parts) if parts else " ".join(str(v).strip() for v in value.values() if v not in (None, "", [], {}))
    elif isinstance(value, list):
        s = "、".join(_text(x) for x in value if x not in (None, "", [], {}))
    else:
        s = str(value).strip()
    if limit and len(s) > limit:
        return s[: limit - 1].rstrip() + "…"
    return s


def _display(value: Any, limit: int = 0) -> str:
    t = _text(value, limit=limit)
    return t if t else "-"


def _classify_settle(raw: Any) -> str:
    s = _text(raw)
    if not s or s == "-":
        return "未标注"
    if any(m in s for m in _ACTUAL_SETTLE_MARKERS):
        return "实际办公入驻"
    if any(m in s for m in _REG_SETTLE_MARKERS):
        return "工商注册挂靠"
    return s


def _extract_polygon_points(fence: Any) -> Tuple[List[List[Tuple[float, float]]], Optional[Tuple[float, float]]]:
    """Normalize estateCoords.coords into canvas polygons in 0..280 x 0..170 box."""
    if not isinstance(fence, dict):
        return [], None
    lat_lng = fence.get("estateLngAndLat") if isinstance(fence.get("estateLngAndLat"), dict) else {}
    center = None
    try:
        if lat_lng.get("lng") is not None and lat_lng.get("lat") is not None:
            center = (float(lat_lng["lng"]), float(lat_lng["lat"]))
    except (TypeError, ValueError):
        center = None

    coords_wrap = fence.get("estateCoords") if isinstance(fence.get("estateCoords"), dict) else {}
    raw_coords = coords_wrap.get("coords")
    rings: List[List[Tuple[float, float]]] = []

    def _collect_ring(pts: Any) -> Optional[List[Tuple[float, float]]]:
        if not isinstance(pts, list) or not pts:
            return None
        parsed: List[Tuple[float, float]] = []
        for pt in pts:
            if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                try:
                    parsed.append((float(pt[0]), float(pt[1])))
                except (TypeError, ValueError):
                    continue
            elif isinstance(pt, dict):
                x = pt.get("lng") if pt.get("lng") is not None else pt.get("x")
                y = pt.get("lat") if pt.get("lat") is not None else pt.get("y")
                if x is not None and y is not None:
                    try:
                        parsed.append((float(x), float(y)))
                    except (TypeError, ValueError):
                        continue
        return parsed if len(parsed) >= 3 else None

    if isinstance(raw_coords, list) and raw_coords:
        first = raw_coords[0]
        if isinstance(first, (list, tuple)) and first and isinstance(first[0], (int, float)):
            r = _collect_ring(raw_coords)
            if r:
                rings.append(r)
        elif isinstance(first, list):
            for elem in raw_coords:
                if isinstance(elem, list) and elem and isinstance(elem[0], (list, tuple)) and elem[0] and isinstance(elem[0][0], (int, float)):
                    r = _collect_ring(elem)
                    if r:
                        rings.append(r)
                elif isinstance(elem, list):
                    for sub in elem:
                        r = _collect_ring(sub)
                        if r:
                            rings.append(r)
                else:
                    r = _collect_ring(raw_coords)
                    if r:
                        rings.append(r)
                        break

    if not rings:
        return [], center

    all_x = [p[0] for ring in rings for p in ring]
    all_y = [p[1] for ring in rings for p in ring]
    min_x, max_x = min(all_x), max(all_x)
    min_y, max_y = min(all_y), max(all_y)
    span_x = max(max_x - min_x, 1e-6)
    span_y = max(max_y - min_y, 1e-6)
    scale = min(240.0 / span_x, 140.0 / span_y)
    off_x = (280.0 - span_x * scale) / 2.0
    off_y = (170.0 - span_y * scale) / 2.0
    norm_rings: List[List[Tuple[float, float]]] = []
    for ring in rings:
        norm_rings.append([
            (round(off_x + (x - min_x) * scale, 1), round(170.0 - off_y - (y - min_y) * scale, 1))
            for x, y in ring
        ])
    return norm_rings, center


def _build_dry_run_sweep(subject_name: str, core: Mapping[str, Any]) -> Tuple[List[Dict[str, Any]], Dict[str, Any], List[Dict[str, Any]]]:
    """Produce clearly marked dry-run sweep buildings, offsite & relocation samples."""
    sample_buildings = [
        {
            "estateId": "SAMPLE-ESTATE-001",
            "estateName": "广州周大福金融中心",
            "estatePropertyType": "写字楼",
            "estateAddress": "广东省广州市天河区珠江新城兴民路 222 号",
            "association_scope": "样例演练：办公地址明细关联楼宇ID",
            "basic_info": {
                "estateDeveloper": "新世界中国地产（样例）",
                "estatePropertyEnterprise": "仲量联行物业管理（样例）",
                "estateBusinessCircle": "珠江新城CBD",
                "estateBuildingArea": "50.8 万平方米",
                "estateCompletionTime": "2016",
                "estateAverageRentPrice": "210-260 元/㎡·月",
            },
            "type_stats": {
                "estateEnterpriseCount": 186,
                "estateEnterpriseSettleInByOfficeAddressCount": 134,
                "estateEnterpriseSettleInByEnterpriseCount": 68,
                "estateOfficeAddressActiveCount": 122,
                "estateEnterpriseActiveCount": 59,
                "estateAbnormalOperationEnterpriseCount": 4,
            },
            "dist_stats": {
                "estateTopIndustriesDistributionStats": [
                    {"firstIndustry": "信息传输、软件和信息技术服务业", "officeAddressCount": 52, "enterpriseCount": 19},
                    {"firstIndustry": "金融业", "officeAddressCount": 38, "enterpriseCount": 24},
                    {"firstIndustry": "租赁和商务服务业", "officeAddressCount": 29, "enterpriseCount": 16},
                    {"firstIndustry": "科学研究和技术服务业", "officeAddressCount": 15, "enterpriseCount": 9},
                ]
            },
            "fence": {
                "estateLngAndLat": {"lng": 113.3282, "lat": 23.1189},
                "estateCoords": {
                    "gridType": "polygon",
                    "coords": [
                        [113.3274, 23.1181], [113.3291, 23.1182], [113.3293, 23.1197],
                        [113.3280, 23.1199], [113.3272, 23.1190], [113.3274, 23.1181],
                    ],
                },
            },
            "yearbook": {
                "estateChangeStat": [
                    {"year": "2022", "foundCount": 14, "settleInCount": 28, "moveOutCount": 11, "lossCount": 3},
                    {"year": "2023", "foundCount": 18, "settleInCount": 34, "moveOutCount": 15, "lossCount": 4},
                    {"year": "2024", "foundCount": 21, "settleInCount": 39, "moveOutCount": 12, "lossCount": 2},
                ]
            },
            "residents": [
                {"name": subject_name, "officeSettleType": "办公地址入驻", "officeAddress": "珠江新城兴民路222号38层（样例）", "regAddress": "广州市黄埔区科学大道18号", "officeSourceType": "官网披露", "industry": "先进制造"},
                {"name": "示例云计算华南研发有限公司", "officeSettleType": "办公地址入驻", "officeAddress": "珠江新城兴民路222号42层（样例）", "regAddress": "深圳市南山区科技园南区", "officeSourceType": "招聘信息", "industry": "软件和信息技术"},
                {"name": "示例粤港澳产业基金管理有限公司", "officeSettleType": "工商注册入驻", "officeAddress": "珠江新城兴民路222号19层（样例）", "regAddress": "珠江新城兴民路222号19层", "officeSourceType": "工商登记", "industry": "金融业"},
                {"name": "示例智能工业互联网研究院", "officeSettleType": "办公地址入驻", "officeAddress": "珠江新城兴民路222号27层（样例）", "regAddress": "佛山市顺德区北滘镇", "officeSourceType": "办公地址", "industry": "科研技术服务"},
                {"name": "示例华南供应链商务服务有限公司", "officeSettleType": "工商注册入驻", "officeAddress": "珠江新城兴民路222号11层（样例）", "regAddress": "珠江新城兴民路222号11层", "officeSourceType": "工商登记", "industry": "商务服务"},
            ],
        },
        {
            "estateId": "SAMPLE-ESTATE-002",
            "estateName": "腾讯滨海大厦",
            "estatePropertyType": "写字楼",
            "estateAddress": "广东省深圳市南山区科技园南区海天二路 33 号",
            "association_scope": "样例演练：办公地址明细关联楼宇ID",
            "basic_info": {
                "estateDeveloper": "自有总部物业（样例）",
                "estatePropertyEnterprise": "自有物业运营（样例）",
                "estateBusinessCircle": "南山高新南区",
                "estateBuildingArea": "35.0 万平方米",
                "estateCompletionTime": "2017",
                "estateAverageRentPrice": "-",
            },
            "type_stats": {
                "estateEnterpriseCount": 45,
                "estateEnterpriseSettleInByOfficeAddressCount": 36,
                "estateEnterpriseSettleInByEnterpriseCount": 14,
                "estateOfficeAddressActiveCount": 34,
                "estateEnterpriseActiveCount": 13,
                "estateAbnormalOperationEnterpriseCount": 1,
            },
            "dist_stats": {
                "estateTopIndustriesDistributionStats": [
                    {"firstIndustry": "信息传输、软件和信息技术服务业", "officeAddressCount": 28, "enterpriseCount": 10},
                    {"firstIndustry": "科学研究和技术服务业", "officeAddressCount": 8, "enterpriseCount": 4},
                ]
            },
            "fence": {
                "estateLngAndLat": {"lng": 113.9345, "lat": 22.5228},
                "estateCoords": {
                    "gridType": "polygon",
                    "coords": [
                        [113.9336, 22.5220], [113.9355, 22.5221], [113.9357, 22.5236],
                        [113.9340, 22.5238], [113.9334, 22.5228], [113.9336, 22.5220],
                    ],
                },
            },
            "yearbook": {
                "estateChangeStat": [
                    {"year": "2022", "foundCount": 5, "settleInCount": 9, "moveOutCount": 3, "lossCount": 0},
                    {"year": "2023", "foundCount": 7, "settleInCount": 11, "moveOutCount": 4, "lossCount": 1},
                    {"year": "2024", "foundCount": 6, "settleInCount": 12, "moveOutCount": 2, "lossCount": 0},
                ]
            },
            "residents": [
                {"name": subject_name, "officeSettleType": "办公地址入驻", "officeAddress": "海天二路33号南塔15层（样例）", "regAddress": "广州市黄埔区科学大道18号", "officeSourceType": "办公地址", "industry": "先进制造"},
                {"name": "示例大湾区AI视觉科技有限公司", "officeSettleType": "办公地址入驻", "officeAddress": "海天二路33号北塔22层（样例）", "regAddress": "深圳市南山区粤海街道", "officeSourceType": "招聘信息", "industry": "软件和信息技术"},
                {"name": "示例科创生态孵化合伙企业", "officeSettleType": "工商注册入驻", "officeAddress": "海天二路33号裙楼3层（样例）", "regAddress": "海天二路33号裙楼3层", "officeSourceType": "工商登记", "industry": "科研技术服务"},
            ],
        },
    ]
    offsite = {
        "has_offsite_office": True,
        "summary": "多省市产研销异地协同布局（样例演练：广东广州/深圳双枢纽+京沪成都分支）",
        "active_regions": ["广东省（广州、深圳）", "北京市", "上海市", "四川省（成都）"],
        "pattern": "注册地与核心研发/营销办公场所跨区协同",
        "source_tag": "样例演练",
    }
    relocations = [
        {
            "index": 1,
            "signal_type": "异地扩编/研发分中心（样例）",
            "target_city": "深圳市 / 广州市",
            "trigger_reason": "近周期高新区域实际办公地址占比高、异地分支活跃",
            "reference_date": "2025-Q2",
            "follow_status": "待拜访",
            "source_tag": "样例演练",
        }
    ]
    return sample_buildings, offsite, relocations


def _normalize_swept_buildings(raw_buildings: List[Mapping[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    buildings_out: List[Dict[str, Any]] = []
    residents_out: List[Dict[str, Any]] = []
    for b in raw_buildings:
        eid = _display(b.get("estateId"))
        ename = _display(b.get("estateName"))
        basic = b.get("basic_info") if isinstance(b.get("basic_info"), dict) else {}
        tstats = b.get("type_stats") if isinstance(b.get("type_stats"), dict) else {}
        dstats = b.get("dist_stats") if isinstance(b.get("dist_stats"), dict) else {}
        fence = b.get("fence") if isinstance(b.get("fence"), dict) else {}
        yearbook = b.get("yearbook") if isinstance(b.get("yearbook"), dict) else {}

        rings, center = _extract_polygon_points(fence)
        yb_rows = []
        for y in (yearbook.get("estateChangeStat") or []):
            if isinstance(y, dict) and y.get("year") not in (None, ""):
                yb_rows.append({
                    "year": str(y["year"]),
                    "found_count": y.get("foundCount"),
                    "settle_in_count": y.get("settleInCount"),
                    "move_out_count": y.get("moveOutCount"),
                    "loss_count": y.get("lossCount"),
                })
        yb_rows.sort(key=lambda r: r["year"])

        ind_rows = []
        for item in (dstats.get("estateTopIndustriesDistributionStats") or [])[:8]:
            if isinstance(item, dict):
                ind_rows.append({
                    "name": _display(item.get("firstIndustry")),
                    "office_count": int(item.get("officeAddressCount") or 0),
                    "reg_count": int(item.get("enterpriseCount") or 0),
                })

        buildings_out.append({
            "estate_id": eid,
            "estate_name": ename,
            "property_type": _display(b.get("estatePropertyType") or basic.get("estatePropertyType")),
            "address": _display(b.get("estateAddress") or basic.get("estateAddress")),
            "association_scope": _display(b.get("association_scope") or "明确ID关联楼宇"),
            "developer": _display(basic.get("estateDeveloper")),
            "property_company": _display(basic.get("estatePropertyEnterprise")),
            "business_circle": _display(basic.get("estateBusinessCircle")),
            "building_area": _display(basic.get("estateBuildingArea")),
            "completion_time": _display(basic.get("estateCompletionTime")),
            "avg_rent_price": _display(basic.get("estateAverageRentPrice")),
            "total_enterprises": tstats.get("estateEnterpriseCount") if tstats.get("estateEnterpriseCount") is not None else basic.get("estateEnterpriseCount", "-"),
            "office_settle_count": tstats.get("estateEnterpriseSettleInByOfficeAddressCount", "-"),
            "reg_settle_count": tstats.get("estateEnterpriseSettleInByEnterpriseCount", "-"),
            "office_active_count": tstats.get("estateOfficeAddressActiveCount", "-"),
            "reg_active_count": tstats.get("estateEnterpriseActiveCount", "-"),
            "abnormal_count": tstats.get("estateAbnormalOperationEnterpriseCount", "-"),
            "fence_center": center,
            "fence_rings": rings,
            "yearbook": yb_rows,
            "industries": ind_rows,
        })

        for r in (b.get("residents") or []):
            if not isinstance(r, dict):
                continue
            settle_raw = _display(r.get("officeSettleType"))
            settle_cls = _classify_settle(settle_raw)
            residents_out.append({
                "index": len(residents_out) + 1,
                "building_name": ename,
                "building_id": eid,
                "association_scope": _display(b.get("association_scope") or "明确ID关联楼宇"),
                "enterprise": _display(r.get("name")),
                "name_id": _text(r.get("nameId")),
                "settle_raw": settle_raw,
                "settle_class": settle_cls,
                "office_address": _display(r.get("officeAddress")),
                "reg_address": _display(r.get("regAddress")),
                "source_type": _display(r.get("officeSourceType")),
                "industry": _display(r.get("industry")),
                "visit_status": "待拜访",
            })
    return buildings_out, residents_out


def build_building_sweep_model(
    payload: Mapping[str, Any],
    *,
    swept_buildings: Optional[List[Mapping[str, Any]]] = None,
    offsite_raw: Any = None,
    relocation_raw: Any = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Assemble GIS/HUD sweep model from report payload + swept building details."""
    subject = payload.get("subject") or {}
    core = payload.get("core_analysis") or {}
    data_source = payload.get("data_source") or {}
    subject_name = _display(subject.get("enterprise") or subject.get("match_raw") or "目标企业")
    is_dry = dry_run or bool(data_source.get("dry_run"))

    office_rows = []
    actual_office_n = 0
    reg_office_n = 0
    for idx, row in enumerate(core.get("office_details") or [], start=1):
        if not isinstance(row, dict):
            continue
        settle_raw = _display(row.get("入驻方式"))
        settle_cls = _classify_settle(settle_raw)
        if settle_cls == "实际办公入驻":
            actual_office_n += 1
        elif settle_cls == "工商注册挂靠":
            reg_office_n += 1
        office_rows.append({
            "index": idx,
            "address": _display(row.get("办公地址")),
            "city": _display(row.get("所在城市")),
            "district": _display(row.get("所在区域")),
            "building_name": _display(row.get("所在楼宇")),
            "building_id": _display(row.get("楼宇ID")),
            "settle_raw": settle_raw,
            "settle_class": settle_cls,
            "source_type": _display(row.get("地址来源")),
            "visit_status": "待拜访",
        })

    province_stats = [
        {"name": _display(r.get("省份")), "value": int(float(str(r.get("办公点数") or 0).replace(",", "")))}
        for r in (core.get("office_province") or [])
        if isinstance(r, dict) and r.get("省份")
    ]
    city_stats = [
        {"name": _display(r.get("城市")), "value": int(float(str(r.get("办公地址数量") or 0).replace(",", "")))}
        for r in (core.get("office_stats") or [])
        if isinstance(r, dict) and r.get("城市")
    ]
    settle_stats = [
        {"name": _display(r.get("入驻方式")), "value": int(float(str(r.get("数量") or 0).replace(",", "")))}
        for r in (core.get("settle_type") or [])
        if isinstance(r, dict) and r.get("入驻方式")
    ]

    if swept_buildings is not None:
        raw_swept = list(swept_buildings)
    elif is_dry:
        raw_swept, dry_offsite, dry_reloc = _build_dry_run_sweep(subject_name, core)
    else:
        raw_swept = []
        dry_offsite = {}
        dry_reloc = []

    swept_list, resident_rows = _normalize_swept_buildings(raw_swept)

    offsite_summary: Dict[str, Any] = {}
    if isinstance(offsite_raw, dict) and offsite_raw and not offsite_raw.get("error"):
        regions = offsite_raw.get("activeRegions") or offsite_raw.get("offsiteCityList") or offsite_raw.get("provinces") or []
        offsite_summary = {
            "has_offsite_office": bool(offsite_raw.get("hasOffsiteOffice", bool(regions))),
            "summary": _display(offsite_raw.get("summary") or offsite_raw.get("layoutDesc") or offsite_raw.get("officeMode")),
            "active_regions": [str(x) for x in regions] if isinstance(regions, list) else [_display(regions)],
            "pattern": _display(offsite_raw.get("pattern") or offsite_raw.get("layoutPattern")),
            "source_tag": "MCP实采",
        }
    elif is_dry and "dry_offsite" in locals():
        offsite_summary = dry_offsite

    relocation_signals: List[Dict[str, Any]] = []
    if isinstance(relocation_raw, dict) and not relocation_raw.get("error"):
        items = relocation_raw.get("resultList") or relocation_raw.get("reasons") or ([relocation_raw] if relocation_raw else [])
        for idx, item in enumerate(items, start=1):
            if isinstance(item, dict):
                relocation_signals.append({
                    "index": idx,
                    "signal_type": _display(item.get("signalType") or item.get("relocationType") or "潜在迁址线索"),
                    "target_city": _display(item.get("targetCity") or item.get("city") or item.get("region")),
                    "trigger_reason": _display(item.get("reason") or item.get("recommendReason") or item.get("desc")),
                    "reference_date": _display(item.get("date") or item.get("triggerDate")),
                    "follow_status": "待拜访",
                    "source_tag": "MCP实采",
                })
    elif isinstance(relocation_raw, list):
        for idx, item in enumerate(relocation_raw, start=1):
            if isinstance(item, dict):
                relocation_signals.append({
                    "index": idx,
                    "signal_type": _display(item.get("signalType") or "潜在迁址线索"),
                    "target_city": _display(item.get("targetCity") or "-"),
                    "trigger_reason": _display(item.get("reason") or item),
                    "reference_date": _display(item.get("date")),
                    "follow_status": "待拜访",
                    "source_tag": "MCP实采",
                })
    elif is_dry and "dry_reloc" in locals():
        relocation_signals = dry_reloc

    building_scope = str(subject.get("building_query_scope") or core.get("building_query_scope") or "explicit_estate_id_association")
    methodology_note = (
        "本作战台严格区分「实际办公入驻（办公地址入驻）」与「工商注册挂靠（工商注册入驻）」；"
        + (
            "楼宇查询为独立地区/类型筛选，不代表目标企业关联；"
            if building_scope == "independent_market_filter" or building_scope == "market_filter"
            else "扫楼清单仅覆盖企业办公明细中明确返回或用户显式指定的楼宇ID，不按同名假设企业归属；"
        )
        + "未披露字段标为“-”，不将未查询维度推断为 0。"
    )
    if is_dry:
        methodology_note = "【样例演练】" + methodology_note

    return {
        "subject_name": subject_name,
        "building_scope": building_scope,
        "address_filtered": bool(subject.get("address_filtered")),
        "methodology_note": methodology_note,
        "kpis": {
            "office_sample_count": len(office_rows),
            "actual_office_count": actual_office_n,
            "reg_office_count": reg_office_n,
            "city_count": len(city_stats),
            "province_count": len(province_stats),
            "swept_building_count": len(swept_list),
            "swept_resident_count": len(resident_rows),
            "relocation_signal_count": len(relocation_signals),
        },
        "office_points": office_rows,
        "province_stats": province_stats,
        "city_stats": city_stats,
        "settle_stats": settle_stats,
        "swept_buildings": swept_list,
        "resident_enterprises": resident_rows,
        "offsite_summary": offsite_summary,
        "relocation_signals": relocation_signals,
    }
