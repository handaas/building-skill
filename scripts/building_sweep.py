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
                "estatePropertyCosts": "35 元/㎡·月",
                "estateTotalLayer": [{"type": "地上", "quantity": 111}, {"type": "地下", "quantity": 5}],
                "estateParkingSpace": [{"type": "total", "quantity": 1705}],
                "estateLiftQuantity": [{"type": "客梯", "quantity": 64}],
                "estateAliasName": ["广州东塔", "国家级CBD示范商务楼宇（样例）"],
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
                    {"type": "信息传输、软件和信息技术服务业", "officeAddressCount": 52, "enterpriseCount": 19},
                    {"type": "金融业", "officeAddressCount": 38, "enterpriseCount": 24},
                    {"type": "租赁和商务服务业", "officeAddressCount": 29, "enterpriseCount": 16},
                    {"type": "科学研究和技术服务业", "officeAddressCount": 15, "enterpriseCount": 9},
                ],
                "estateListEnterpriseStats": [
                    {"type": "高新企业", "officeAddressCount": 26, "enterpriseCount": 12},
                    {"type": "专精特新中小企业", "officeAddressCount": 11, "enterpriseCount": 5},
                    {"type": "专精特新小巨人", "officeAddressCount": 4, "enterpriseCount": 2},
                    {"type": "500强企业", "officeAddressCount": 6, "enterpriseCount": 1},
                    {"type": "规模以上服务业", "officeAddressCount": 31, "enterpriseCount": 14},
                ],
                "estateRegCapitalDistributionStats": [
                    {"type": "1亿以上", "officeAddressCount": 28, "enterpriseCount": 10},
                    {"type": "5000万-1亿", "officeAddressCount": 24, "enterpriseCount": 12},
                    {"type": "1000-5000万", "officeAddressCount": 42, "enterpriseCount": 20},
                    {"type": "100万-1000万", "officeAddressCount": 30, "enterpriseCount": 18},
                    {"type": "100万以下", "officeAddressCount": 10, "enterpriseCount": 8},
                ],
                "estateRegDurationDistributionStats": [
                    {"type": "10年以上", "officeAddressCount": 54, "enterpriseCount": 26},
                    {"type": "5-10年", "officeAddressCount": 44, "enterpriseCount": 22},
                    {"type": "3-5年", "officeAddressCount": 20, "enterpriseCount": 12},
                    {"type": "1-3年", "officeAddressCount": 12, "enterpriseCount": 6},
                    {"type": "1年及以下", "officeAddressCount": 4, "enterpriseCount": 2},
                ],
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


def _fmt_spec_list(raw: Any) -> str:
    if not isinstance(raw, list) or not raw:
        return "-"
    parts: List[str] = []
    for item in raw:
        if isinstance(item, dict):
            tp = _text(item.get("type"))
            val = item.get("quantity") if item.get("quantity") is not None else item.get("value")
            if val in (None, "", "-"):
                continue
            if tp and tp.lower() != "total":
                parts.append(f"{tp} {val}")
            else:
                parts.append(f"共 {val}")
    return " / ".join(parts) if parts else "-"


def _extract_city_from_addr(raw: Any) -> str:
    if isinstance(raw, dict):
        c = _text(raw.get("city") or raw.get("cityName"))
        if c and c != "-":
            return c
        p = _text(raw.get("province"))
        if p in ("北京", "上海", "天津", "重庆", "北京市", "上海市", "天津市", "重庆市"):
            return p if p.endswith("市") else p + "市"
        s = _text(raw.get("value") or raw.get("address"))
    else:
        s = _text(raw)
    if not s or s == "-":
        return ""
    for muni in ("北京市", "上海市", "天津市", "重庆市"):
        if muni in s or muni[:-1] in s[:6]:
            return muni
    m = re.search(r"([\u4e00-\u9fa5]{2,7}?(?:市|自治州|地区|盟))", s)
    if m:
        cand = m.group(1)
        if not cand.endswith(("省", "县")):
            return cand
    for known in ("深圳", "广州", "杭州", "苏州", "南京", "武汉", "成都", "西安", "东莞", "佛山", "合肥", "长沙", "郑州", "青岛", "济南", "厦门", "福州", "宁波", "无锡", "大连", "沈阳", "昆明", "贵阳", "海口", "珠海", "惠州", "中山", "常州", "南通", "嘉兴", "宁德"):
        if known in s[:16]:
            return known + "市"
    return ""


def _parse_dist_rows(raw_list: Any, *, key_candidates: Tuple[str, ...], limit: int = 12) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    if not isinstance(raw_list, list):
        return out
    for item in raw_list:
        if not isinstance(item, dict):
            continue
        label = ""
        for k in key_candidates:
            v = _text(item.get(k))
            if v and v != "-":
                label = v
                break
        if not label:
            continue
        off_c = int(item.get("officeAddressCount") or 0)
        reg_c = int(item.get("enterpriseCount") or 0)
        out.append({
            "name": label,
            "office_count": off_c,
            "reg_count": reg_c,
            "total_count": off_c + reg_c,
        })
    out.sort(key=lambda r: (-r["office_count"], -r["reg_count"], r["name"]))
    return out[:limit]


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

        # Unlock ALL 4 distribution dimensions (real API uses `type` key!)
        ind_rows = _parse_dist_rows(
            dstats.get("estateTopIndustriesDistributionStats"),
            key_candidates=("firstIndustry", "type", "name"),
            limit=10,
        )
        list_enterprise_rows = _parse_dist_rows(
            dstats.get("estateListEnterpriseStats"),
            key_candidates=("lisType", "type", "name"),
            limit=24,
        )
        capital_rows = _parse_dist_rows(
            dstats.get("estateRegCapitalDistributionStats"),
            key_candidates=("regCapitalRange", "type", "name"),
            limit=10,
        )
        duration_rows = _parse_dist_rows(
            dstats.get("estateRegDurationDistributionStats"),
            key_candidates=("foundTerm", "type", "name"),
            limit=10,
        )

        # Unlock commercial hardware & honor aliases from basic_info
        aliases_raw = basic.get("estateAliasName") if isinstance(basic.get("estateAliasName"), list) else []
        honor_aliases = [
            _text(a) for a in aliases_raw
            if any(k in _text(a) for k in ("国家", "示范", "产业基地", "科创", "高新", "文化产业", "创业基地", "创新"))
        ][:5]
        bldg_addr_raw = b.get("estateAddress") or basic.get("estateAddress")
        bldg_city = _extract_city_from_addr(bldg_addr_raw) or _extract_city_from_addr(ename)

        buildings_out.append({
            "estate_id": eid,
            "estate_name": ename,
            "property_type": _display(b.get("estatePropertyType") or basic.get("estatePropertyType")),
            "address": _display(bldg_addr_raw),
            "city": bldg_city or "-",
            "association_scope": _display(b.get("association_scope") or "明确ID关联楼宇"),
            "developer": _display(basic.get("estateDeveloper")),
            "property_company": _display(basic.get("estatePropertyEnterprise")),
            "business_circle": _display(basic.get("estateBusinessCircle")),
            "building_area": _display(basic.get("estateBuildingArea")),
            "completion_time": _display(basic.get("estateCompletionTime")),
            "avg_rent_price": _display(basic.get("estateAverageRentPrice")),
            "property_costs": _display(basic.get("estatePropertyCosts")),
            "total_layers": _fmt_spec_list(basic.get("estateTotalLayer")),
            "parking_spaces": _fmt_spec_list(basic.get("estateParkingSpace")),
            "lift_quantity": _fmt_spec_list(basic.get("estateLiftQuantity")),
            "honor_aliases": honor_aliases,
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
            "list_enterprises": list_enterprise_rows,
            "capital_distribution": capital_rows,
            "duration_distribution": duration_rows,
        })

        for r in (b.get("residents") or []):
            if not isinstance(r, dict):
                continue
            settle_raw = _display(r.get("officeSettleType"))
            settle_cls = _classify_settle(settle_raw)
            off_raw = r.get("officeAddress")
            reg_raw = r.get("regAddress")
            off_city = _extract_city_from_addr(off_raw) or bldg_city
            reg_city = _extract_city_from_addr(reg_raw)
            is_cross_city_onsite = bool(
                settle_cls == "实际办公入驻"
                and off_city and reg_city
                and off_city != reg_city
            )
            residents_out.append({
                "index": len(residents_out) + 1,
                "building_name": ename,
                "building_id": eid,
                "building_city": bldg_city or off_city or "-",
                "association_scope": _display(b.get("association_scope") or "明确ID关联楼宇"),
                "enterprise": _display(r.get("name")),
                "name_id": _text(r.get("nameId")),
                "settle_raw": settle_raw,
                "settle_class": settle_cls,
                "office_address": _display(off_raw),
                "reg_address": _display(reg_raw),
                "office_city": off_city or "-",
                "reg_city": reg_city or "-",
                "is_cross_city_onsite": is_cross_city_onsite,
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
    analysis_mode: Optional[str] = None,
) -> Dict[str, Any]:
    """Assemble GIS/HUD sweep model from report payload + swept building details."""
    subject = payload.get("subject") or {}
    core = payload.get("core_analysis") or {}
    data_source = payload.get("data_source") or {}
    mode = str(analysis_mode or subject.get("analysis_mode") or "enterprise")
    is_building_mode = mode in ("building", "building_compare", "region_scan")
    subject_name = _display(subject.get("enterprise") or subject.get("target_name") or subject.get("matchKeyword") or subject.get("match_raw") or ("目标楼宇" if is_building_mode else "目标企业"))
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
        inner_off = offsite_raw.get("result") if isinstance(offsite_raw.get("result"), dict) else offsite_raw
        provs_list = [str(x) for x in (inner_off.get("activeProvince") or inner_off.get("provinces") or []) if str(x or "").strip()]
        cities_list = [str(x) for x in (inner_off.get("activeCity") or inner_off.get("offsiteCityList") or []) if str(x or "").strip()]
        districts_list = [str(x) for x in (inner_off.get("activeDistrict") or []) if str(x or "").strip()]
        regions = cities_list or provs_list or list(inner_off.get("activeRegions") or [])
        is_nationwide = bool(inner_off.get("isNationwideLayout")) or len(provs_list) >= 5
        reg_prov_inactive = bool(inner_off.get("regAddressProvinceNotActive"))
        reg_city_inactive = bool(inner_off.get("regAddressCityNotActive"))
        reg_dist_inactive = bool(inner_off.get("regAddressDistrictNotActive"))
        prod_sep = bool(inner_off.get("isProductionSeparation"))
        prod_int = bool(inner_off.get("isProductionIntegration"))
        reg_addr_str = _display(inner_off.get("address"))
        if prod_sep:
            pattern = "产研/产销异地分离型"
        elif prod_int:
            pattern = "产研一体集聚型"
        elif is_nationwide:
            pattern = f"全国网格化多省布局（{len(provs_list)} 省 / {len(cities_list)} 城 / {len(districts_list)} 区县）"
        elif len(cities_list) >= 2:
            pattern = f"跨城多点协同布局（{len(cities_list)} 城 / {len(districts_list)} 区县）"
        else:
            pattern = _display(inner_off.get("pattern") or inner_off.get("layoutPattern") or "本地单点聚焦型")
        reg_alert_bits = []
        if reg_prov_inactive:
            reg_alert_bits.append("注册省份非活跃")
        elif reg_city_inactive:
            reg_alert_bits.append("注册城市非活跃")
        elif reg_dist_inactive:
            reg_alert_bits.append("注册区县非活跃")
        reg_activity_note = "；".join(reg_alert_bits) if reg_alert_bits else "注册地与实际办公活跃区一致"
        summary_str = _text(inner_off.get("summary") or inner_off.get("layoutDesc") or inner_off.get("officeMode"))
        if not summary_str:
            summary_str = (
                f"活跃覆盖 {len(provs_list)} 省 / {len(cities_list)} 城 / {len(districts_list)} 区县；"
                f"格局：{pattern}；注册地核验：{reg_activity_note}。"
            )
        offsite_summary = {
            "has_offsite_office": bool(inner_off.get("hasOffsiteOffice", len(cities_list) > 1 or reg_city_inactive or reg_prov_inactive)),
            "is_nationwide_layout": is_nationwide,
            "active_provinces": provs_list,
            "active_cities": cities_list,
            "active_districts": districts_list,
            "active_regions": regions,
            "reg_address": reg_addr_str,
            "reg_province_not_active": reg_prov_inactive,
            "reg_city_not_active": reg_city_inactive,
            "reg_district_not_active": reg_dist_inactive,
            "reg_activity_note": reg_activity_note,
            "is_production_separation": prod_sep,
            "is_production_integration": prod_int,
            "summary": summary_str,
            "pattern": pattern,
            "source_tag": "公开数据实采",
        }
    elif is_dry and "dry_offsite" in locals():
        offsite_summary = dry_offsite

    relocation_signals: List[Dict[str, Any]] = []
    _envelope_only_keys = {"error", "_error", "text", "message", "msg", "code", "status", "success", "total", "count"}
    if isinstance(relocation_raw, dict) and not relocation_raw.get("error") and not relocation_raw.get("_error"):
        raw_txt_blob = " ".join(str(relocation_raw.get(k) or "") for k in ("text", "message", "msg"))
        if "查询数据为空" not in raw_txt_blob and not (set(relocation_raw.keys()) <= _envelope_only_keys):
            items = relocation_raw.get("resultList") or relocation_raw.get("reasons") or ([relocation_raw] if relocation_raw else [])
            for idx, item in enumerate(items, start=1):
                if isinstance(item, dict) and not (set(item.keys()) <= _envelope_only_keys):
                    t_city = _display(item.get("targetCity") or item.get("city") or item.get("region"))
                    t_reason = _display(item.get("reason") or item.get("recommendReason") or item.get("desc"))
                    if t_city == "-" and t_reason == "-":
                        continue
                    relocation_signals.append({
                        "index": idx,
                        "signal_type": _display(item.get("signalType") or item.get("relocationType") or "潜在迁址线索"),
                        "target_city": t_city,
                        "trigger_reason": t_reason,
                        "reference_date": _display(item.get("date") or item.get("triggerDate")),
                        "follow_status": "待拜访",
                        "source_tag": "公开数据实采",
                    })
    elif isinstance(relocation_raw, list):
        for idx, item in enumerate(relocation_raw, start=1):
            if isinstance(item, dict) and not (set(item.keys()) <= _envelope_only_keys):
                t_city = _display(item.get("targetCity") or item.get("city") or "-")
                t_reason = _display(item.get("reason") or item.get("recommendReason") or item.get("desc"))
                if t_city == "-" and t_reason == "-":
                    continue
                relocation_signals.append({
                    "index": idx,
                    "signal_type": _display(item.get("signalType") or "潜在迁址线索"),
                    "target_city": t_city,
                    "trigger_reason": t_reason,
                    "reference_date": _display(item.get("date")),
                    "follow_status": "待拜访",
                    "source_tag": "公开数据实采",
                })
    elif is_dry and "dry_reloc" in locals():
        relocation_signals = dry_reloc

    building_scope = str(subject.get("building_query_scope") or core.get("building_query_scope") or ("building_direct" if is_building_mode else "explicit_estate_id_association"))
    if mode == "region_scan":
        methodology_note = (
            "本看板按「区域在册载体总量 → 多维去重优选载体榜 → 头部标杆载体深度体检」三级漏斗呈现："
            "优选榜覆盖目标城市多区县高规模载体名录，并选取头部标杆载体深入拆解商办硬件、23类榜单名企、资本与成立年限分布、近3年迁入迁出年鉴及驻楼企业明细；"
            "严格区分「实际办公入驻」与「工商注册挂靠」，未披露字段标为“-”。"
        )
    elif is_building_mode:
        methodology_note = (
            "本看板以目标楼宇/园区载体为中心，聚合商办硬件、23类榜单名企、资本与成立年限分布、近3年迁入迁出年鉴及驻楼企业明细；"
            "严格区分「实际办公入驻」与「工商注册挂靠」，未披露字段标为“-”，不将未查询维度推断为 0。"
        )
    else:
        methodology_note = (
            "本看板严格区分「实际办公入驻（办公地址入驻）」与「工商注册挂靠（工商注册入驻）」；"
            + (
                "楼宇查询为独立地区/类型筛选，不代表目标企业关联；"
                if building_scope == "independent_market_filter" or building_scope == "market_filter"
                else "园区走访名录仅覆盖企业办公明细中明确返回或用户显式指定的楼宇ID，不按同名假设企业归属；"
            )
            + "未披露字段标为“-”，不将未查询维度推断为 0。"
        )
    if is_dry:
        methodology_note = "【样例演练】" + methodology_note

    total_ent_sum = sum(
        int(b["total_enterprises"]) for b in swept_list if isinstance(b.get("total_enterprises"), int) or str(b.get("total_enterprises") or "").isdigit()
    )
    total_off_sum = sum(
        int(b["office_settle_count"]) for b in swept_list if isinstance(b.get("office_settle_count"), int) or str(b.get("office_settle_count") or "").isdigit()
    )
    return {
        "analysis_mode": mode,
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
            "swept_total_enterprises": total_ent_sum,
            "swept_actual_office_total": total_off_sum,
            "relocation_signal_count": len(relocation_signals),
        },
        "office_points": office_rows,
        "province_stats": province_stats,
        "city_stats": city_stats,
        "settle_stats": settle_stats,
        "swept_buildings": swept_list,
        "resident_enterprises": resident_rows,
        "offsite_summary": {} if is_building_mode else offsite_summary,
        "relocation_signals": [] if is_building_mode else relocation_signals,
    }
