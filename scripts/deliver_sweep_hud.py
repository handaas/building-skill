#!/usr/bin/env python3
"""Offline GIS/HUD Building Sweep Cockpit HTML generator for building-skill."""
from __future__ import annotations

import html
import json
import pathlib
import re
from typing import Any, Dict, List, Mapping, Tuple

from building_sweep import build_building_sweep_model
from static_charts import embed_static_charts


_CITY_TO_PROVINCE = {
    "北京": "北京市", "上海": "上海市", "天津": "天津市", "重庆": "重庆市",
    "广州": "广东省", "深圳": "广东省", "佛山": "广东省", "东莞": "广东省", "珠海": "广东省",
    "惠州": "广东省", "中山": "广东省", "江门": "广东省", "汕头": "广东省", "湛江": "广东省",
    "茂名": "广东省", "肇庆": "广东省", "清远": "广东省", "韶关": "广东省", "揭阳": "广东省", "梅州": "广东省",
    "杭州": "浙江省", "宁波": "浙江省", "温州": "浙江省", "嘉兴": "浙江省", "绍兴": "浙江省", "金华": "浙江省", "台州": "浙江省", "湖州": "浙江省",
    "南京": "江苏省", "苏州": "江苏省", "无锡": "江苏省", "常州": "江苏省", "南通": "江苏省", "昆山": "江苏省", "徐州": "江苏省", "扬州": "江苏省", "镇江": "江苏省",
    "成都": "四川省", "绵阳": "四川省", "宜宾": "四川省", "泸州": "四川省", "德阳": "四川省",
    "武汉": "湖北省", "宜昌": "湖北省", "襄阳": "湖北省",
    "长沙": "湖南省", "株洲": "湖南省", "衡阳": "湖南省", "岳阳": "湖南省",
    "西安": "陕西省", "咸阳": "陕西省", "宝鸡": "陕西省", "榆林": "陕西省",
    "郑州": "河南省", "洛阳": "河南省", "南阳": "河南省",
    "合肥": "安徽省", "芜湖": "安徽省", "蚌埠": "安徽省",
    "福州": "福建省", "厦门": "福建省", "泉州": "福建省", "漳州": "福建省",
    "济南": "山东省", "青岛": "山东省", "烟台": "山东省", "潍坊": "山东省", "威海": "山东省", "临沂": "山东省", "济宁": "山东省",
    "沈阳": "辽宁省", "大连": "辽宁省", "鞍山": "辽宁省",
    "哈尔滨": "黑龙江省", "大庆": "黑龙江省",
    "长春": "吉林省", "吉林": "吉林省",
    "昆明": "云南省", "大理": "云南省",
    "贵阳": "贵州省", "贵安": "贵州省", "遵义": "贵州省",
    "南宁": "广西壮族自治区", "桂林": "广西壮族自治区", "柳州": "广西壮族自治区",
    "海口": "海南省", "三亚": "海南省",
    "石家庄": "河北省", "廊坊": "河北省", "保定": "河北省", "唐山": "河北省", "邯郸": "河北省", "秦皇岛": "河北省", "沧州": "河北省", "邢台": "河北省", "雄安": "河北省",
    "太原": "山西省", "大同": "山西省", "长治": "山西省",
    "南昌": "江西省", "九江": "江西省", "赣州": "江西省",
    "呼和浩特": "内蒙古自治区", "包头": "内蒙古自治区", "鄂尔多斯": "内蒙古自治区",
    "兰州": "甘肃省", "银川": "宁夏回族自治区", "西宁": "青海省", "乌鲁木齐": "新疆维吾尔自治区", "拉萨": "西藏自治区",
    "香港": "香港特别行政区", "澳门": "澳门特别行政区", "台北": "台湾省",
}


def _esc(val: Any) -> str:
    return html.escape(str(val if val is not None else "-"), quote=True)


def _norm_prov(name: str) -> str:
    return re.sub(r"(省|市|壮族自治区|回族自治区|维吾尔自治区|自治区|特别行政区)$", "", str(name or "").strip())


def _project_lon_lat(lon: float, lat: float) -> Tuple[float, float]:
    x = (lon - 73.0) / (136.0 - 73.0) * 620.0 + 20.0
    y = 450.0 - (lat - 17.5) / (54.0 - 17.5) * 420.0
    return round(x, 1), round(y, 1)


def _city_to_prov_key(city_name: str) -> str:
    cname = str(city_name or "").strip()
    if not cname or cname == "-":
        return ""
    matched = next((p for c_prefix, p in _CITY_TO_PROVINCE.items() if cname.startswith(c_prefix)), "")
    return _norm_prov(matched) if matched else ""


def _render_china_map_svg(
    model: Mapping[str, Any],
    geo_path: pathlib.Path,
    *,
    affiliate_expansion: Mapping[str, Any] | None = None,
    sweep_enabled: bool = True,
) -> str:
    """Project bundled china-geo.json into a Dual-Layer offline deterministic SVG map.

    Layer 1 (Cyan): Direct parent office footprint (`province_stats` + `city_stats`).
    Layer 2 (Amber): Wholly-owned subsidiaries (`affiliate_expansion`) + official `offsite_summary.active_provinces`.
    """
    if not geo_path.exists():
        return '<div class="empty-tip">未加载离线底图资产，暂不展示全国地图分布。</div>'
    geo_data = json.loads(geo_path.read_text(encoding="utf-8"))
    features = ((geo_data.get("china") or {}).get("features")) or []

    # Layer 1: Direct parent entity footprint
    prov_values: Dict[str, int] = {}
    for row in model.get("province_stats") or []:
        key = _norm_prov(row.get("name", ""))
        if key:
            prov_values[key] = prov_values.get(key, 0) + int(row.get("value") or 0)
    city_bubbles: Dict[str, Dict[str, Any]] = {}
    for row in model.get("city_stats") or []:
        cname = str(row.get("name") or "")
        val = int(row.get("value") or 0)
        pk = _city_to_prov_key(cname)
        if pk:
            entry = city_bubbles.setdefault(pk, {"cities": [], "total": 0})
            entry["cities"].append(f"{cname}({val})")
            entry["total"] += val

    # Layer 2: Wholly-owned operating subsidiaries + official offsite active provinces
    sub_provs: Dict[str, List[str]] = {}
    offsite_only_provs: set[str] = set()
    aff = affiliate_expansion if isinstance(affiliate_expansion, Mapping) else {}
    if aff.get("probed"):
        for sp in aff.get("subsidiary_profiles") or []:
            if not isinstance(sp, Mapping):
                continue
            for cname in sp.get("cities") or []:
                pk = _city_to_prov_key(str(cname))
                if pk:
                    lst = sub_provs.setdefault(pk, [])
                    if str(cname) not in lst:
                        lst.append(str(cname))
        for cname in aff.get("net_new_cities") or []:
            pk = _city_to_prov_key(str(cname))
            if pk:
                lst = sub_provs.setdefault(pk, [])
                if str(cname) not in lst:
                    lst.append(str(cname))
    if sweep_enabled:
        offsite = model.get("offsite_summary") if isinstance(model.get("offsite_summary"), Mapping) else {}
        for p_raw in offsite.get("active_provinces") or []:
            pk = _norm_prov(str(p_raw))
            if pk:
                offsite_only_provs.add(pk)

    has_layer2 = bool(sub_provs or (offsite_only_provs - set(prov_values)))
    mapped: dict[str, int] = {}
    paths_svg: List[str] = []
    markers_svg: List[str] = []
    max_val = max(prov_values.values(), default=1) or 1

    for feat in features:
        props = feat.get("properties") or {}
        pname = str(props.get("name") or "")
        pk = _norm_prov(pname)
        val = prov_values.get(pk, 0)
        sub_cities = sub_provs.get(pk) or []
        is_offsite_hit = pk in offsite_only_provs
        geom = feat.get("geometry") or {}
        gtype = geom.get("type")
        coords = geom.get("coordinates") or []
        polys = [coords] if gtype == "Polygon" else (coords if gtype == "MultiPolygon" else [])

        d_parts: List[str] = []
        for poly in polys:
            for ring in poly:
                pts = []
                for pt in ring:
                    if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                        try:
                            if float(pt[1]) < 16.5:
                                continue
                            px, py = _project_lon_lat(float(pt[0]), float(pt[1]))
                            pts.append(f"{px},{py}")
                        except (TypeError, ValueError):
                            continue
                if len(pts) >= 3:
                    d_parts.append("M" + "L".join(pts) + "Z")
        if not d_parts:
            continue
        if val > 0:
            mapped[pk] = val

        if val > 0:
            fill = "rgba(14,165,233,0.44)"
            stroke = "#38bdf8"
            tip = f"{pname}: 主主体 {val} 处网点" + (f"；全资子公司覆盖 {'、'.join(sub_cities[:4])}" if sub_cities else "")
        elif sub_cities:
            fill = "rgba(245,158,11,0.34)"
            stroke = "#fbbf24"
            tip = f"{pname}: 全资子公司补全（{'、'.join(sub_cities[:5])}）"
        elif is_offsite_hit:
            fill = "rgba(245,158,11,0.22)"
            stroke = "#f59e0b"
            tip = f"{pname}: 异地办公识别确认活跃省份"
        else:
            fill = "rgba(30,58,108,0.22)"
            stroke = "#475569"
            tip = f"{pname}: 未检出网点"

        paths_svg.append(
            f'<path d="{"".join(d_parts)}" fill="{fill}" stroke="{stroke}" stroke-width="0.9">'
            f'<title>{_esc(tip)}</title></path>'
        )

        cp = props.get("cp")
        if not (isinstance(cp, (list, tuple)) and len(cp) >= 2):
            continue
        cx, cy = _project_lon_lat(float(cp[0]), float(cp[1]))
        if val > 0:
            r = round(5.5 + (val / max_val) * 9.5, 1)
            label_note = "、".join((city_bubbles.get(pk) or {}).get("cities", [])) or f"{pname}({val})"
            if sub_cities:
                label_note += f" ｜ 全资子公司：{'、'.join(sub_cities[:4])}"
            ring_svg = f'<circle cx="{cx}" cy="{cy}" r="{r + 5}" fill="none" stroke="#fbbf24" stroke-width="1.3" stroke-dasharray="3,2" />' if sub_cities else ""
            markers_svg.append(
                f'<circle cx="{cx}" cy="{cy}" r="{r + 4}" fill="rgba(56,189,248,0.22)" />'
                f'{ring_svg}'
                f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="#0ea5e9" stroke="#e0f2fe" stroke-width="1.4">'
                f'<title>{_esc(label_note)}</title></circle>'
                f'<text x="{cx}" y="{cy - r - 3}" text-anchor="middle" font-size="10" font-weight="600" fill="#e0f2fe" stroke="#0b172a" stroke-width="2" paint-order="stroke">{_esc(pk)} {val}</text>'
            )
        elif sub_cities or is_offsite_hit:
            r = 5.2 if sub_cities else 4.0
            tag_txt = f"{pk} +{len(sub_cities)}城" if sub_cities else f"{pk} 活跃"
            title_txt = f"全资子公司补全：{'、'.join(sub_cities[:5])}" if sub_cities else f"异地办公识别活跃省份：{pname}"
            markers_svg.append(
                f'<circle cx="{cx}" cy="{cy}" r="{r + 3.5}" fill="rgba(245,158,11,0.22)" />'
                f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="#f59e0b" stroke="#fef3c7" stroke-width="1.2">'
                f'<title>{_esc(title_txt)}</title></circle>'
                f'<text x="{cx}" y="{cy - r - 2.5}" text-anchor="middle" font-size="9.5" font-weight="600" fill="#fde68a" stroke="#0b172a" stroke-width="2" paint-order="stroke">{_esc(tag_txt)}</text>'
            )

    legend_svg = (
        '<g transform="translate(14,14)">'
        '<rect x="0" y="0" width="356" height="24" rx="6" fill="rgba(7,17,34,0.82)" stroke="#1e3a5f" stroke-width="0.9"/>'
        '<circle cx="14" cy="12" r="4.5" fill="#0ea5e9" stroke="#e0f2fe" stroke-width="1"/>'
        '<text x="24" y="15.5" font-size="10" fill="#e0f2fe" font-weight="600">主主体直属网点省份</text>'
        '<circle cx="146" cy="12" r="4.5" fill="#f59e0b" stroke="#fef3c7" stroke-width="1"/>'
        '<text x="156" y="15.5" font-size="10" fill="#fde68a" font-weight="600">全资子公司 / 异地活跃补全省份</text>'
        '</g>'
        if has_layer2 else ""
    )
    foot_note = (
        "注：青色为主主体直属省市网点，琥珀色为全资运营子公司穿透及异地办公活跃补全省份（双层分口径叠加）"
        if has_layer2
        else "注：区域高亮与气泡基于本次办公地址省市分布绘制（未披露地理坐标不自动补点）"
    )
    svg = (
        '<svg viewBox="0 0 660 470" width="100%" height="360" xmlns="http://www.w3.org/2000/svg" '
        'style="background:radial-gradient(circle at 50% 45%,#112647,#071122);border-radius:10px;border:1px solid #1e3a5f;">'
        + "".join(paths_svg)
        + "".join(markers_svg)
        + legend_svg
        + f'<text x="16" y="454" font-size="10" fill="#94a3b8">{_esc(foot_note)}</text>'
        + "</svg>"
    )
    from chart_evidence import describe_reading, interpret
    observation = "".join(interpret({"type": "bar", "names": list(mapped), "values": list(mapped.values()), "unit": "处"}))
    reading = "图示直属办公网点中，" + observation if observation else "暂无可比较的省级直属办公网点数量。"
    return describe_reading(svg, reading + "异地活跃与子公司覆盖单独标记。")


def _render_fence_card(building: Mapping[str, Any], idx: int) -> str:
    rings = building.get("fence_rings") or []
    poly_svg_items = []
    for ring in rings:
        pts_str = " ".join(f"{x},{y}" for x, y in ring)
        poly_svg_items.append(
            f'<polygon points="{pts_str}" fill="rgba(56,189,248,0.24)" stroke="#38bdf8" stroke-width="2" />'
        )
    center = building.get("fence_center")
    center_note = f"参考坐标：{center[0]:.4f}, {center[1]:.4f}" if center else "电子围栏多边形轮廓"
    if poly_svg_items:
        svg_html = (
            '<svg viewBox="0 0 280 170" width="100%" height="170" xmlns="http://www.w3.org/2000/svg" '
            'style="background:#081427;border-radius:8px;border:1px solid #1e3a5f;">'
            + '<defs><pattern id="gridFence' + str(idx) + '" width="20" height="20" patternUnits="userSpaceOnUse"><path d="M 20 0 L 0 0 0 20" fill="none" stroke="rgba(148,163,184,0.12)" stroke-width="0.6"/></pattern></defs>'
            + f'<rect width="280" height="170" fill="url(#gridFence{idx})"/>'
            + "".join(poly_svg_items)
            + '<circle cx="140" cy="85" r="4" fill="#fbbf24"/>'
            + f'<text x="10" y="160" font-size="9" fill="#94a3b8">{_esc(center_note)}（相对边界几何视图）</text>'
            + "</svg>"
        )
    else:
        svg_html = '<div class="empty-fence">接口未返回该楼宇电子围栏多边形坐标</div>'

    prop_fee = str(building.get("property_costs") or "-")
    fee_chip = f'<span>物业费：<b>{_esc(prop_fee)}</b></span>' if prop_fee and prop_fee != "-" else ""
    foot_parts = [
        part
        for part in (
            f"商圈：{_esc(building.get('business_circle'))}" if str(building.get("business_circle") or "").strip() not in ("", "-") else "",
            f"物业：{_esc(building.get('property_company'))}" if str(building.get("property_company") or "").strip() not in ("", "-") else "",
            _esc(building.get("association_scope")) if str(building.get("association_scope") or "").strip() not in ("", "-") else "",
        )
        if part
    ]
    foot_html = f'<div class="fence-foot">{" | ".join(foot_parts)}</div>' if foot_parts else ""
    return (
        '<div class="fence-card">'
        f'<div class="fence-head"><strong>{_esc(building.get("estate_name"))}</strong>'
        f'<span class="badge">{_esc(building.get("property_type"))}</span></div>'
        f'<div class="fence-sub">{_esc(building.get("address"))}</div>'
        f'<div class="fence-metrics">'
        f'<span>实际办公入驻：<b>{_esc(building.get("office_settle_count"))}</b></span>'
        f'<span>工商注册入驻：<b>{_esc(building.get("reg_settle_count"))}</b></span>'
        f'<span>在租均价：<b>{_esc(building.get("avg_rent_price"))}</b></span>'
        f'{fee_chip}'
        f'</div>'
        f'{svg_html}'
        f'{foot_html}'
        '</div>'
    )


def _chart_block(title: str, chart_type: str, spec: Dict[str, Any]) -> str:
    spec_json = html.escape(json.dumps(spec, ensure_ascii=False), quote=True)
    return (
        '<div class="chart-card">'
        f'<div class="panel-title">{_esc(title)}</div>'
        f'<div class="chart-canvas" data-chart="{_esc(chart_type)}" data-spec="{spec_json}"></div>'
        '</div>'
    )


def _chart_specs(
    model: Mapping[str, Any],
    *,
    is_building_mode: bool = False,
    forensics: Mapping[str, Any] | None = None,
) -> List[tuple[str, str, Dict[str, Any]]]:
    specs: List[tuple[str, str, Dict[str, Any]]] = []
    swept = list(model.get("swept_buildings") or [])
    if is_building_mode:
        # 1. Multi-building scale comparison bar (when 2+ buildings)
        if len(swept) >= 2:
            b_names = [str(b.get("estate_name") or "-")[:12] for b in swept[:6]]
            b_vals = [float(int(b["total_enterprises"])) if str(b.get("total_enterprises") or "").isdigit() else 0.0 for b in swept[:6]]
            if any(v > 0 for v in b_vals):
                specs.append((
                    "目标楼宇/园区公开入驻企业总数横向对比",
                    "bar",
                    {"type": "bar", "orient": "h", "names": b_names[::-1], "values": b_vals[::-1]},
                ))
        # 2. Top resident industries bar (real type-parsed counts)
        ind_rows = list((forensics or {}).get("industry_clusters") or [])
        if ind_rows:
            top_ind = ind_rows[:8]
            specs.append((
                "驻楼一级行业集群分布 Top 8（实际办公优先）",
                "bar",
                {
                    "type": "bar",
                    "orient": "h",
                    "names": [str(x.get("industry") or "-")[:14] for x in top_ind][::-1],
                    "values": [float(int(x.get("office_count") or 0) or int(x.get("reg_count") or 0)) for x in top_ind][::-1],
                },
            ))
        # 3. Elite honor list bar (高企/专精特新/瞪羚/500强/规上)
        elite_agg: Dict[str, int] = {}
        for b in swept:
            for item in (b.get("list_enterprises") or []):
                nm = str(item.get("name") or "")
                cnt = max(int(item.get("office_count") or 0), int(item.get("reg_count") or 0))
                if nm and nm != "-" and cnt > 0:
                    elite_agg[nm] = elite_agg.get(nm, 0) + cnt
        if elite_agg:
            top_el = sorted(elite_agg.items(), key=lambda kv: -kv[1])[:8]
            specs.append((
                "驻楼榜单名企密度分布（高企/专精特新/规上/500强）",
                "bar",
                {
                    "type": "bar",
                    "orient": "h",
                    "names": [k[:14] for k, _ in top_el][::-1],
                    "values": [float(v) for _, v in top_el][::-1],
                },
            ))
        # 4. Capital structure donut (7 bands)
        cap_agg: Dict[str, int] = {}
        for b in swept:
            for item in (b.get("capital_distribution") or []):
                nm = str(item.get("name") or "")
                cnt = int(item.get("office_count") or 0) or int(item.get("total_count") or 0)
                if nm and nm != "-" and cnt > 0:
                    cap_agg[nm] = cap_agg.get(nm, 0) + cnt
        if cap_agg and len(specs) < 4:
            specs.append((
                "驻楼企业注册资本层级结构",
                "pie",
                {
                    "type": "pie",
                    "donut": True,
                    "data": [{"name": k, "value": float(v)} for k, v in cap_agg.items()],
                },
            ))
        # 5. Migration yearbook line chart
        yb_source = next((b for b in swept if b.get("yearbook")), None)
        if yb_source:
            yb = yb_source["yearbook"]
            specs.append((
                f"{yb_source.get('estate_name')} 历年迁入/新增/迁出趋势",
                "line",
                {
                    "type": "line",
                    "x": [str(r["year"]) for r in yb],
                    "series": [
                        {"name": "迁入", "data": [int(r.get("settle_in_count") or 0) for r in yb]},
                        {"name": "新增", "data": [int(r.get("found_count") or 0) for r in yb]},
                        {"name": "迁出", "data": [int(r.get("move_out_count") or 0) for r in yb]},
                    ],
                },
            ))
        return specs

    cities = model.get("city_stats") or []
    if cities:
        specs.append((
            "企业全国办公城市分布 Top 10",
            "bar",
            {
                "type": "bar",
                "orient": "h",
                "names": [str(x["name"])[:12] for x in cities[:10]][::-1],
                "values": [float(x["value"]) for x in cities[:10]][::-1],
            },
        ))
    settles = model.get("settle_stats") or []
    if settles:
        specs.append((
            "入驻方式结构（实际办公 vs 工商挂靠）",
            "pie",
            {
                "type": "pie",
                "donut": True,
                "data": [{"name": str(x["name"]), "value": float(x["value"])} for x in settles],
            },
        ))
    yb_source = next((b for b in swept if b.get("yearbook")), None)
    if yb_source:
        yb = yb_source["yearbook"]
        specs.append((
            f"{yb_source.get('estate_name')} 历年迁入/迁出趋势",
            "line",
            {
                "type": "line",
                "x": [str(r["year"]) for r in yb],
                "series": [
                    {"name": "迁入", "data": [int(r.get("settle_in_count") or 0) for r in yb]},
                    {"name": "新增", "data": [int(r.get("found_count") or 0) for r in yb]},
                    {"name": "迁出", "data": [int(r.get("move_out_count") or 0) for r in yb]},
                ],
            },
        ))
    return specs


def render_sweep_hud_html(payload: Mapping[str, Any]) -> str:
    """Render offline GIS/HUD building sweep command center HTML with multi-mode adaptive switching."""
    subj = payload.get("subject") or {}
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    ds_enabled = ds.get("enabled_modules") or {}
    forensics = core.get("building_forensics") if isinstance(core.get("building_forensics"), Mapping) else {}
    hygiene = ds.get("data_hygiene") if isinstance(ds.get("data_hygiene"), Mapping) else {}

    mode = str(subj.get("analysis_mode") or ds_enabled.get("analysis_mode") or forensics.get("analysis_mode") or "enterprise")
    is_building_mode = mode in ("building", "building_compare", "region_scan")
    mode_label = str(subj.get("mode_label") or "")
    intent_reason = str(subj.get("intent_reason") or "")

    sweep_enabled = True if is_building_mode else bool(
        forensics.get("sweep_enabled")
        if "sweep_enabled" in forensics
        else ds_enabled.get("sweep_enabled", True)
    )
    deep_probe_enabled = bool(
        forensics.get("deep_probe_enabled")
        if "deep_probe_enabled" in forensics
        else ds_enabled.get("deep_probe_enabled", bool(forensics.get("tenant_probes")))
    )
    aff_exp = core.get("affiliate_expansion") if isinstance(core.get("affiliate_expansion"), Mapping) else {}
    aff_enabled = (not is_building_mode) and bool(
        ds_enabled.get("affiliate_expand_enabled", bool(aff_exp.get("enabled")))
    ) and bool(aff_exp.get("probed"))

    model = core.get("building_sweep") or build_building_sweep_model(
        payload,
        swept_buildings=None if sweep_enabled else [],
        dry_run=bool(ds.get("dry_run")),
        analysis_mode=mode,
    )
    kpis = model.get("kpis") or {}
    fkpis = forensics.get("summary_kpis") if isinstance(forensics.get("summary_kpis"), Mapping) else {}
    swept: List[Dict[str, Any]] = list(model.get("swept_buildings") or []) if sweep_enabled else []
    residents: List[Dict[str, Any]] = list(model.get("resident_enterprises") or []) if sweep_enabled else []
    offices: List[Dict[str, Any]] = list(model.get("office_points") or [])
    offsite = (model.get("offsite_summary") or {}) if sweep_enabled else {}
    relocs: List[Dict[str, Any]] = list(model.get("relocation_signals") or []) if sweep_enabled else []

    subject_name = str(model.get("subject_name") or ("目标楼宇" if is_building_mode else "目标企业"))
    geo_path = pathlib.Path(__file__).resolve().parents[1] / "assets" / "china-geo.json"
    map_svg = (
        ""
        if is_building_mode
        else _render_china_map_svg(
            model,
            geo_path,
            affiliate_expansion=aff_exp if aff_enabled else None,
            sweep_enabled=sweep_enabled,
        )
    )
    fence_cards = "".join(_render_fence_card(b, idx) for idx, b in enumerate(swept[:4])) or (
        '<div class="empty-tip">当前未关联明确楼宇编号，暂不展示楼宇电子围栏轮廓。</div>'
    )

    chart_blocks = [_chart_block(t, k, s) for t, k, s in _chart_specs(model, is_building_mode=is_building_mode, forensics=forensics)]
    charts_html = f'<section class="charts-grid">{"".join(chart_blocks)}</section>' if chart_blocks else ""

    building_opts = sorted({str(r.get("building_name") or "") for r in residents if r.get("building_name") not in (None, "", "-")})
    settle_opts = sorted({str(r.get("settle_class") or "") for r in residents if r.get("settle_class") not in (None, "", "-")})

    hygiene_box = (
        f'<div class="intel-box"><strong>首步数据核查：</strong>{_esc(hygiene.get("summary_text"))}</div>'
        if hygiene.get("summary_text") else ""
    )
    offsite_box = ""
    if sweep_enabled and offsite:
        o_provs = list(offsite.get("active_provinces") or [])
        o_cities = list(offsite.get("active_cities") or [])
        o_dists = list(offsite.get("active_districts") or [])
        o_reg = str(offsite.get("reg_activity_note") or "")
        o_reg_html = f" ｜ 注册地核验：<b>{_esc(o_reg)}</b>" if o_reg else ""
        o_regions = "、".join((o_cities or list(offsite.get("active_regions") or []))[:10])
        if len(o_cities) > 10:
            o_regions += f" 等 {len(o_cities)} 城"
        o_stat = f"活跃 {len(o_provs)} 省 / {len(o_cities)} 城 / {len(o_dists)} 区县" if (o_provs or o_cities) else ""
        o_stat_part = f"（{_esc(o_stat)}）" if o_stat else ""
        o_reg_part = f" ｜ 活跃城市：{_esc(o_regions)}" if o_regions else ""
        offsite_box = (
            f'<div class="intel-box"><strong>官方异地办公与实体布局识别：</strong>{_esc(offsite.get("summary"))}'
            f'{o_stat_part}{o_reg_html}{o_reg_part}</div>'
        )
    reloc_box = (
        '<div class="intel-box"><strong>官方潜在迁址线索：</strong>'
        + "；".join(f"{_esc(x.get('signal_type'))}（{_esc(x.get('target_city'))}：{_esc(x.get('trigger_reason'))}）" for x in relocs)
        + "</div>"
        if (sweep_enabled and relocs) else ""
    )

    def _res_onsite_pill(r: Mapping[str, Any]) -> str:
        if r.get("is_cross_city_onsite"):
            rc = str(r.get("reg_city") or "异地")
            oc = str(r.get("office_city") or "本城")
            return f' <span class="badge badge-onsite" title="跨城驻场：{ _esc(rc) } → { _esc(oc) }">异地驻场</span>'
        return ""

    init_res_html = "".join(
        f"<tr><td>{r['index']}</td><td><strong>{_esc(r['enterprise'])}</strong>{_res_onsite_pill(r)}</td>"
        f"<td>{_esc(r['building_name'])}</td>"
        f"<td><span class='badge {'badge-real' if r['settle_class']=='实际办公入驻' else ''}'>{_esc(r['settle_class'])}</span></td>"
        f"<td>{_esc(r['industry'])}</td><td>{_esc(r['office_address'])}</td><td>{_esc(r['reg_address'])}</td></tr>"
        for r in residents
    ) or "<tr><td colspan='7'>暂无驻楼走访名录记录（请查看下方企业自有办公网点明细表）</td></tr>"

    init_off_html = "".join(
        f"<tr><td>{o['index']}</td><td>{_esc(o['address'])}</td><td>{_esc(o['city'])}</td>"
        f"<td>{_esc(o['building_name'])}</td><td><span class='badge'>{_esc(o['settle_class'])}</span></td><td>{_esc(o['source_type'])}</td></tr>"
        for o in offices
    ) or "<tr><td colspan='6'>暂无办公网点明细</td></tr>"

    # Commercial Scenario Action Playbooks (up to 6 concrete scenario cards)
    playbooks = list(forensics.get("scenario_playbooks") or []) if forensics else []
    if not sweep_enabled:
        playbooks = [p for p in playbooks if "扫楼" not in str(p.get("scenario") or "") and "走访" not in str(p.get("scenario") or "") and "楼宇配套与入驻企业" not in str(p.get("scenario") or "") and "驻场" not in str(p.get("scenario") or "")]
    scenarios_panel = ""
    if playbooks:
        sc_cards = "".join(
            f'<article class="sc-card sc-{_esc(p.get("tone") or "navy")}">'
            f'<div class="sc-head"><strong class="sc-title">{_esc(str(p.get("scenario") or "").replace("商办资产含金量与选址/招商评级", "选址条件与招商情况"))}</strong>'
            f'<span class="sc-aud">{_esc(p.get("audience"))}</span></div>'
            f'<div class="sc-sig"><strong>依据　</strong>{_esc(p.get("signal"))}</div>'
            f'<div class="sc-act"><strong>建议　</strong>{_esc(p.get("action"))}</div>'
            '</article>'
            for p in playbooks[:6]
        )
        scenarios_panel = (
            '<section class="table-card" id="sec-scenarios">'
            f'<div class="panel-title">现场走访与核查事项（{len(playbooks[:6])} 项）</div>'
            f'<div class="sc-grid">{sc_cards}</div>'
            '</section>'
        )

    # Commercial Building Prestige & 3-Year Asset Health Panel (STRICTLY hidden when not sweep_enabled)
    prestige_panel = ""
    if sweep_enabled and forensics:
        p_profiles = list(forensics.get("building_prestige_profiles") or [])
        if p_profiles:
            p_cards = []
            for p in p_profiles:
                yb_tr_txt = str(p.get("yearbook_trend") or "")
                if p.get("is_accelerating_outflow") or "净流出" in yb_tr_txt:
                    outflow_cls = "badge-warn"
                elif "扩张" in yb_tr_txt or "净流入" in yb_tr_txt:
                    outflow_cls = "badge-real"
                else:
                    outflow_cls = ""
                alias_str = str(p.get("honor_aliases") or "-")
                alias_html = (
                    f'<div class="prestige-alias"><strong>园区荣誉/资质抬头：</strong>{_esc(alias_str)}</div>'
                    if alias_str and alias_str != "-" else ""
                )
                p_cards.append(
                    '<article class="prestige-card">'
                    f'<div class="prestige-head"><div><strong>{_esc(p.get("building"))}</strong> '
                    f'<span class="badge">{_esc(p.get("property_type"))}</span></div>'
                    f'<div class="prestige-badges">'
                    f'<span class="badge badge-tier">{_esc(p.get("prestige_tier"))}</span>'
                    f'<span class="badge {outflow_cls}">{_esc(p.get("yearbook_trend"))}</span>'
                    '</div></div>'
                    f'<div class="prestige-kpis">'
                    f'<span>高企 <b>{_esc(p.get("high_tech_count", 0))}</b> 家</span>'
                    f'<span>专精特新/小巨人 <b>{_esc(p.get("giant_count", 0))}</b> 家</span>'
                    f'<span>500强/独角兽 <b>{_esc(p.get("top500_count", 0))}</b> 家</span>'
                    f'<span>≥1000万高资本占比 <b>{_esc(p.get("high_capital_ratio"))}</b></span>'
                    f'<span>≥5年成熟企业占比 <b>{_esc(p.get("mature_tenant_ratio"))}</b></span>'
                    '</div>'
                    f'<div class="prestige-row"><strong>榜单名企结构：</strong>{_esc(p.get("elite_summary"))}</div>'
                    f'<div class="prestige-row"><strong>近 3 年迁移轨迹：</strong>{_esc(p.get("yearbook_series"))}</div>'
                    f'<div class="prestige-row"><strong>商办硬件与租金参数：</strong>{_esc(p.get("hardware_spec"))}</div>'
                    f'{alias_html}'
                    '</article>'
                )
            prestige_panel = (
                '<section class="table-card" id="sec-prestige">'
                f'<div class="panel-title">商办楼宇配套与入驻企业、榜单名企密度与近 3 年资产景气度（覆盖 {len(p_profiles)} 栋目标楼宇/园区）</div>'
                f'<div class="prestige-grid">{"".join(p_cards)}</div>'
                '</section>'
            )

    # Cross-City On-Site Ecosystem Partners Panel (STRICTLY hidden when not sweep_enabled or empty)
    partners_panel = ""
    if sweep_enabled and forensics:
        op_rows = list(forensics.get("onsite_ecosystem_partners") or [])
        if op_rows:
            op_tr = "".join(
                f"<tr><td><strong>{_esc(p.get('enterprise'))}</strong></td>"
                f"<td>{_esc(p.get('building'))}</td>"
                f"<td><span class='badge badge-onsite'>{_esc(p.get('reg_city'))} → {_esc(p.get('office_city'))}</span></td>"
                f"<td><span class='badge'>{_esc(p.get('role_hint'))}</span></td>"
                f"<td>{_esc(p.get('office_address'))}</td>"
                f"<td>{_esc(p.get('reg_address'))}</td></tr>"
                for p in op_rows
            )
            partners_panel = (
                '<section class="table-card" id="sec-partners">'
                f'<div class="panel-title">异地驻场外包与生态伙伴发现（识别 {len(op_rows)} 家注册地在外城但常驻目标园区的外部企业）</div>'
                '<div class="intel-box" style="margin-bottom:10px;"><strong>挖掘逻辑：</strong>比对园区实际驻楼名录的「实际驻场城市」与「工商注册城市」，自动剔除目标主体及集团全资/控股实体后，定位常驻大客户园区的驻场交付、人力外包与生态集成服务商。</div>'
                '<table><thead><tr><th>驻场企业名称</th><th>驻场园区/楼宇</th><th>注册城 → 驻场城</th><th>驻场性质</th><th>园区实际驻场地址</th><th>异地工商注册地址</th></tr></thead>'
                f'<tbody>{op_tr}</tbody></table></section>'
            )

    # Expansion / Relocation Leads & Offsite Entity Substance Panel
    leads_panel = ""
    if forensics:
        exp_leads = list(forensics.get("expansion_and_relocation_leads") or [])
        if not sweep_enabled:
            exp_leads = [x for x in exp_leads if "园区加速净流出" not in str(x.get("signal_kind") or "")]
        shell_risk = forensics.get("offsite_and_shell_risk") if isinstance(forensics.get("offsite_and_shell_risk"), Mapping) else {}
        if exp_leads or shell_risk:
            sub_box = ""
            if shell_risk:
                sr_lvl = str(shell_risk.get("risk_level") or "正常参考")
                sr_cls = "badge-warn" if sr_lvl == "中关注" else "badge-real"
                sub_box = (
                    '<div class="substance-bar">'
                    f'<div class="sub-head"><strong>注册地址与实际办公地址核对：</strong>'
                    f'<span class="badge {sr_cls}">{_esc(shell_risk.get("verdict"))}</span>'
                    f'<span class="badge">{_esc(shell_risk.get("layout_pattern"))}</span>'
                    f'<span class="badge">{_esc(shell_risk.get("reg_activity_note"))}</span></div>'
                    f'<div class="sub-note">{_esc(shell_risk.get("note"))}</div>'
                    '</div>'
                )
            leads_tbl = ""
            if exp_leads:
                ld_tr = "".join(
                    f"<tr><td><span class='badge {'badge-warn' if 'P0' in str(x.get('priority') or '') else 'badge-real'}'>{_esc(x.get('priority'))}</span></td>"
                    f"<td><strong>{_esc(x.get('signal_kind'))}</strong></td>"
                    f"<td>{_esc(x.get('target'))}</td>"
                    f"<td>{_esc(x.get('evidence'))}</td>"
                    f"<td>{_esc(x.get('commercial_action'))}</td></tr>"
                    for x in exp_leads
                )
                leads_tbl = (
                    '<table><thead><tr><th>优先级</th><th>线索类型</th><th>目标区域/载体</th><th>量化事实依据</th><th>推荐商业切入动作</th></tr></thead>'
                    f'<tbody>{ld_tr}</tbody></table>'
                )
            leads_panel = (
                '<section class="table-card" id="sec-leads">'
                f'<div class="panel-title">空间扩张先导商机与实体风控核验（捕获 {len(exp_leads)} 项高价值商机线索）</div>'
                f'{sub_box}{leads_tbl}</section>'
            )

    # Multi-Building Horizontal Benchmarking PK Matrix (shown when 2+ buildings compared)
    compare_panel = ""
    cmp_rows = list(forensics.get("building_comparison") or []) if (sweep_enabled and forensics) else []
    if is_building_mode and len(cmp_rows) >= 2:
        cmp_tr = "".join(
            f"<tr><td><strong>{_esc(r.get('building'))}</strong><div class='sub-mini'>{_esc(r.get('city'))} · {_esc(r.get('property_type'))}</div></td>"
            f"<td><span class='badge badge-tier'>{_esc(r.get('prestige_tier'))}</span></td>"
            f"<td><strong>{int(r.get('total_enterprises') or 0):,}</strong><div class='sub-mini'>办公 {int(r.get('office_settle_count') or 0):,}（{_esc(r.get('actual_office_ratio'))}）</div></td>"
            f"<td>高企 <b>{_esc(r.get('high_tech_count', 0))}</b><div class='sub-mini'>专精特新 {_esc(r.get('giant_count', 0))} · 500强 {_esc(r.get('top500_count', 0))}</div></td>"
            f"<td>{_esc(r.get('high_capital_ratio'))}<div class='sub-mini'>成熟 {_esc(r.get('mature_tenant_ratio'))}</div></td>"
            f"<td>{_esc(r.get('avg_rent_price'))}<div class='sub-mini'>物业 {_esc(r.get('property_costs'))}</div></td>"
            f"<td><span class='badge {'badge-warn' if (r.get('is_accelerating_outflow') or '净流出' in str(r.get('yearbook_trend') or '')) else ('badge-real' if ('扩张' in str(r.get('yearbook_trend') or '') or '净流入' in str(r.get('yearbook_trend') or '')) else '')}'>{_esc(r.get('yearbook_trend'))}</span><div class='sub-mini'>{_esc(r.get('yearbook_series'))}</div></td>"
            f"<td><span class='badge badge-real'>{_esc(r.get('highlight_text'))}</span></td></tr>"
            for r in cmp_rows
        )
        compare_panel = (
            '<section class="table-card" id="sec-compare">'
            f'<div class="panel-title">多楼宇/园区横向对标 PK 矩阵（已深度对标 {len(cmp_rows)} 栋核心载体）</div>'
            '<table><thead><tr><th>楼宇/园区</th><th>楼宇参考等级</th><th>入驻总数 / 实际办公</th><th>科创名企密度</th>'
            '<th>≥1000万资本 / 成熟度</th><th>均租 / 物业费</th><th>近 3 年迁移趋势</th><th>综合对标亮点</th></tr></thead>'
            f'<tbody>{cmp_tr}</tbody></table></section>'
        )

    # Regional / Candidate Building Leaderboard (primary interactive leaderboard in region_scan; reference list in other building modes)
    rf = core.get("region_funnel") if isinstance(core.get("region_funnel"), Mapping) else {}
    candidates_panel = ""
    cand_rows = list(core.get("building_query") or [])
    cand_js_rows: List[Dict[str, Any]] = []
    if is_building_mode and (len(cand_rows) > 1 or (mode == "region_scan" and cand_rows)):
        if mode == "region_scan":
            cand_display = cand_rows
            reg_tot_val = int(rf.get("region_total") or len(cand_rows))
            for idx, c in enumerate(cand_display, start=1):
                cnt_raw = c.get("入驻企业数数值")
                if cnt_raw is None:
                    cnt_s = str(c.get("入驻企业数") or "").replace(",", "").strip()
                    cnt_num = int(cnt_s) if cnt_s.isdigit() else 0
                else:
                    cnt_num = int(cnt_raw or 0)
                source_status = str(c.get("深度体检状态") or ("已深度体检" if idx <= len(swept) else "候选名录"))
                status_txt = {"已深度体检": "已核查", "候选名录": "候选园区"}.get(source_status, source_status)
                cand_js_rows.append({
                    "index": idx,
                    "name": str(c.get("楼宇名称") or "-"),
                    "district": str(c.get("所在区县") or "-"),
                    "property_type": str(c.get("楼宇类型") or "-"),
                    "count_num": cnt_num,
                    "count_text": f"{cnt_num:,}" if cnt_num > 0 else str(c.get("入驻企业数") or "-"),
                    "status": status_txt,
                    "address": str(c.get("楼宇地址") or "-"),
                    "estate_id": str(c.get("楼宇ID") or "-"),
                })

            dist_list = list(rf.get("district_distribution") or [])
            dist_chips_html = ""
            if dist_list:
                chips = "".join(
                    f'<div class="aff-chip"><strong>{_esc(d.get("district"))}：</strong>'
                    f'{int(d.get("carrier_count") or 0)} 个载体（累计入驻 {int(d.get("enterprise_sum") or 0):,} 家'
                    f' · 代表：{_esc(d.get("top_carrier") or "-")}）</div>'
                    for d in dist_list[:8]
                )
                dist_chips_html = f'<div class="aff-chips">{chips}</div>'

            dist_opts = sorted({x["district"] for x in cand_js_rows if x["district"] and x["district"] != "-"})
            dist_opts_html = "".join(f'<option value="{_esc(d)}">{_esc(d)}</option>' for d in dist_opts)
            c_tr = "".join(
                f"<tr><td>{x['index']}</td><td><strong>{_esc(x['name'])}</strong></td>"
                f"<td>{_esc(x['district'])}</td><td>{_esc(x['property_type'])}</td>"
                f"<td><strong>{_esc(x['count_text'])}</strong></td>"
                f"<td><span class='badge {'badge-real' if x['status'] == '已核查' else ''}'>{_esc(x['status'])}</span></td>"
                f"<td>{_esc(x['address'])}</td><td><code>{_esc(x['estate_id'])}</code></td></tr>"
                for x in cand_js_rows
            )
            candidates_panel = (
                '<section class="table-card" id="sec-candidates">'
                f'<div class="panel-title">园区候选名单（区域在册 {reg_tot_val:,} 个 · 去重展示 <span id="candCount">{len(cand_js_rows)}</span>/{len(cand_rows)} 个 · 已核查 {len(swept)} 栋）</div>'
                f'{dist_chips_html}'
                '<div class="filter-bar" style="margin:8px 0 12px;padding:10px 12px;">'
                f'<div class="fgroup"><label>所在区县</label><select id="fCandDist"><option value="">全部区县</option>{dist_opts_html}</select></div>'
                '<div class="fgroup"><label>入驻企业规模</label><select id="fCandScale">'
                '<option value="0">全部规模</option>'
                '<option value="500">≥ 500 家（超大型旗舰园）</option>'
                '<option value="100">≥ 100 家（百企高密度园）</option>'
                '<option value="20">≥ 20 家（成规模载体）</option>'
                '</select></div>'
                '<div class="fgroup"><label>核查状态</label><select id="fCandStatus">'
                '<option value="">全部状态</option><option value="已核查">已核查</option><option value="候选园区">候选园区</option>'
                '</select></div>'
                '<div class="fgroup" style="flex:1;min-width:200px;"><label>园区/地址关键词</label><input id="fCandKw" type="text" placeholder="搜索园区名称、区县或街道地址..."></div>'
                '<div class="fgroup" style="min-width:auto;"><label>&nbsp;</label><button class="btn-inline" id="btnCandCsv" type="button">导出区域载体榜 CSV</button></div>'
                '</div>'
                '<table><thead><tr><th>#</th><th>楼宇/园区名称</th><th>所在区县</th><th>物业类型</th><th>入驻企业总数</th><th>核查状态</th><th>详细地址</th><th>楼宇 ID</th></tr></thead>'
                f'<tbody id="candBody">{c_tr}</tbody></table></section>'
            )
        else:
            c_tr = "".join(
                f"<tr><td>{idx}</td><td><strong>{_esc(c.get('楼宇名称'))}</strong></td><td>{_esc(c.get('所在区县') or '-')}</td><td>{_esc(c.get('楼宇类型'))}</td>"
                f"<td><strong>{_esc(c.get('入驻企业数'))}</strong></td><td>{_esc(c.get('楼宇地址'))}</td><td><code>{_esc(c.get('楼宇ID'))}</code></td></tr>"
                for idx, c in enumerate(cand_rows[:24], start=1)
            )
            cand_title = f"同园区/检索候选楼宇参考清单（去重命中 {len(cand_rows)} 栋）"
            candidates_panel = (
                '<section class="table-card" id="sec-candidates">'
                f'<div class="panel-title">{_esc(cand_title)}</div>'
                '<table><thead><tr><th>#</th><th>楼宇/园区名称</th><th>所在区县</th><th>物业类型</th><th>入驻企业数</th><th>所在地址</th><th>楼宇 ID</th></tr></thead>'
                f'<tbody>{c_tr}</tbody></table></section>'
            )

    # L3 Forensics panels (shown when sweep_enabled and data exists)
    l3_panels: List[str] = []
    if sweep_enabled and forensics:
        vac_rows = list(forensics.get("vacancy_and_risk") or [])
        if vac_rows:
            v_tr = "".join(
                f"<tr><td><strong>{_esc(x['building'])}</strong></td><td>{_esc(x['total_enterprises'])}</td>"
                f"<td>{_esc(x['actual_office_ratio'])}</td><td>{_esc(x['abnormal_or_inactive_hint'])}</td>"
                f"<td>{_esc(x['yearbook_net_flow'])}</td><td><span class='badge'>{_esc(x['risk_level'])}</span></td></tr>"
                for x in vac_rows
            )
            l3_panels.append(
                '<section class="table-card"><div class="panel-title">企业存续、办公情况与净流向</div>'
                '<table><thead><tr><th>楼宇名称</th><th>入驻总数</th><th>实际办公占比</th><th>存续与异常提示</th><th>年鉴净流向</th><th>健康评级</th></tr></thead>'
                f'<tbody>{v_tr}</tbody></table></section>'
            )
        ind_rows = list(forensics.get("industry_clusters") or [])
        if ind_rows:
            i_tr = "".join(
                f"<tr><td><strong>{_esc(x['industry'])}</strong></td><td>{_esc(x['office_count'])}</td>"
                f"<td>{_esc(x['reg_count'])}</td><td>{_esc(str(x['share_hint']).replace('主力锚定业态', '主要行业'))}</td></tr>"
                for x in ind_rows
            )
            l3_panels.append(
                f'<section class="table-card"><div class="panel-title">入驻企业行业分布（前三行业占比 {_esc(fkpis.get("industry_cr3_pct", "-"))}）</div>'
                '<table><thead><tr><th>行业大类</th><th>实际办公数</th><th>注册入驻数</th><th>行业占比（推算）</th></tr></thead>'
                f'<tbody>{i_tr}</tbody></table></section>'
            )
        sib_rows = list(forensics.get("sibling_clusters") or [])
        if sib_rows:
            s_tr = "".join(
                f"<tr><td><strong>{_esc(x['building'])}</strong></td><td><span class='badge'>{_esc(x['basis'])}</span></td>"
                f"<td>{_esc(x['member_count'])} 家</td><td>{_esc(x['members'])}</td><td>{_esc(x['note'])}</td></tr>"
                for x in sib_rows
            )
            l3_panels.append(
                '<section class="table-card"><div class="panel-title">同楼关联/兄弟实体聚类提示</div>'
                '<table><thead><tr><th>所在楼宇</th><th>聚类依据</th><th>主体数</th><th>关联主体清单</th><th>拜访提示</th></tr></thead>'
                f'<tbody>{s_tr}</tbody></table></section>'
            )

    # Wholly-owned operating subsidiary spatial expansion panel (STRICTLY hidden when --no-affiliate-expand)
    affiliate_panel = ""
    if aff_enabled:
        sub_profiles = list(aff_exp.get("subsidiary_profiles") or [])
        net_cities = list(aff_exp.get("net_new_cities") or [])
        net_blds = list(aff_exp.get("net_new_buildings") or [])
        aff_chips = ""
        if net_cities:
            c_list = "、".join(net_cities[:14]) + (f" 等 {len(net_cities)} 城" if len(net_cities) > 14 else "")
            aff_chips += f'<div class="aff-chip"><strong>净新增城市（{len(net_cities)} 座）：</strong>{_esc(c_list)}</div>'
        if net_blds:
            b_list = "、".join(net_blds[:10]) + (f" 等 {len(net_blds)} 栋" if len(net_blds) > 10 else "")
            aff_chips += f'<div class="aff-chip"><strong>净新增楼宇/产业园（{len(net_blds)} 栋）：</strong>{_esc(b_list)}</div>'
        if sub_profiles:
            def _fmt_c(cs: Any) -> str:
                lst = list(cs or [])
                if not lst:
                    return "-"
                return "、".join(lst[:6]) + (f" 等{len(lst)}城" if len(lst) > 6 else "")

            sub_tr = "".join(
                f"<tr><td><strong>{_esc(s.get('name'))}</strong></td>"
                f"<td><span class='badge'>{_esc(s.get('ratio') or '100%')}</span></td>"
                f"<td>{_esc(s.get('found_date') or '-')}</td>"
                f"<td>{_esc(s.get('reg_capital') or '-')}</td>"
                f"<td><strong>{_esc(s.get('office_records', 0))}</strong></td>"
                f"<td>{_esc(_fmt_c(s.get('cities')))}</td>"
                f"<td>{_esc('、'.join((s.get('net_new_buildings') or [])[:4]) or '-')}</td>"
                f"<td>{_esc(s.get('sample_address') or '-')}</td></tr>"
                for s in sub_profiles
            )
            sub_tbl = (
                '<table><thead><tr><th>全资运营子公司</th><th>持股</th><th>成立日期</th><th>注册资本</th>'
                '<th>办公记录</th><th>覆盖城市</th><th>净新增楼宇/产业园</th><th>代表办公/注册地址</th></tr></thead>'
                f'<tbody>{sub_tr}</tbody></table>'
            )
        else:
            sub_tbl = '<div class="empty-tip">已扫描对外投资清单，当前未检出符合成熟运营条件的 100% 全资子公司。</div>'
        affiliate_panel = (
            f'<section class="table-card" id="sec-affiliates">'
            f'<div class="panel-title">全资运营子公司空间穿透（集团分层口径 · 已穿透 {aff_exp.get("probed_subsidiaries_count", 0)} 家成熟运营实体，补全 +{aff_exp.get("added_office_records", 0)} 条网点）</div>'
            f'<div class="intel-box" style="margin-bottom:10px;"><strong>口径分层与防壳说明：</strong>主主体直属网点与全资子公司网点严格分层呈现，不混淆单主体与集团口径。{_esc(aff_exp.get("strategy") or "")}（扫描对外投资 {aff_exp.get("total_invest_scanned", 0)} 条，存续全资运营主体 {aff_exp.get("wholly_operating_total", 0)} 家，已过滤投资/控股壳 {aff_exp.get("wholly_shells_filtered", 0)} 家）。</div>'
            f'{f"<div class=aff-chips>{aff_chips}</div>" if aff_chips else ""}'
            f'{sub_tbl}</section>'
        )

    # L4 Tenant Risk & Bidding Penetration (STRICTLY hidden when deep_probe_enabled=False)
    l4_panel = ""
    if deep_probe_enabled and forensics:
        t_probes = list(forensics.get("tenant_probes") or [])
        if t_probes:
            tp_tr = "".join(
                f"<tr><td><strong>{_esc(x.get('name'))}</strong></td><td>{_esc(x.get('building'))}</td>"
                f"<td>{_esc(x.get('settle_class'))}</td>"
                f"<td><span class='badge {'badge-internal' if x.get('is_group_affiliate') else 'badge-real'}'>{_esc(x.get('entity_relation') or '外部潜在客源')}</span></td>"
                f"<td><span class='badge {'badge-warn' if x.get('current_high_risk') or x.get('is_high_risk') else ''}'>{_esc(x.get('current_risk_flags') or x.get('risk_flags'))}</span></td>"
                f"<td>{_esc(x.get('historical_risk_flags') or '无历史涉诉')}</td>"
                f"<td><strong>{_esc(x.get('bid_total'))}</strong></td>"
                f"<td><span class='badge'>{_esc(x.get('sweep_priority'))}</span></td></tr>"
                for x in t_probes
            )
            l4_panel = (
                f'<section class="table-card"><div class="panel-title">重点驻楼企业司法记录与招投标情况（共核查 {len(t_probes)} 家）</div>'
                '<table><thead><tr><th>企业名称</th><th>所在楼宇</th><th>入驻方式</th><th>关联属性</th><th>当前/近12月风险</th><th>历史风险（12月前）</th><th>标讯数</th><th>走访建议</th></tr></thead>'
                f'<tbody>{tp_tr}</tbody></table></section>'
            )
        else:
            l4_panel = (
                '<section class="table-card"><div class="panel-title">重点驻楼企业司法风险与标讯活跃度核查</div>'
                f'<div class="empty-tip">已对 {_esc(fkpis.get("probed_tenants", 0))} 家重点驻楼企业开展公开司法与招投标核验，暂未检出风险预警或招投标命中。</div></section>'
            )

    # Conditional KPI cards & HUD sections (Zero Empty Shell, Mode-Adaptive)
    mode_title_map = {
        "building": f"{subject_name} · 楼宇资产深度体检与园区走访看板",
        "building_compare": f"{subject_name} · 多楼宇横向对标与选址评估看板",
        "region_scan": f"{subject_name} · 区域载体筛选与园区分布看板",
    }
    page_h1 = mode_title_map.get(mode, f"{subject_name} · 办公网点与园区空间分布看板")

    elite_ht = int(fkpis.get("elite_high_tech_total") or 0)
    elite_gi = int(fkpis.get("elite_giant_total") or 0)
    op_cnt = int(fkpis.get("onsite_partner_count") or 0)

    if is_building_mode:
        tot_ent_sum = int(kpis.get("swept_total_enterprises") or 0)
        tot_off_sum = int(kpis.get("swept_actual_office_total") or 0)
        if mode == "region_scan":
            reg_tot = int(rf.get("region_total") or len(cand_rows))
            cand_n = int(rf.get("candidate_pool_count") or len(cand_rows))
            dist_n = int(rf.get("district_count") or 0)
            scale_100_n = int(rf.get("scale_100_plus_count") or 0)
            topbar_sub = (
                f"区域在册载体总量：{reg_tot:,} 个"
                f" | 优选去重载体榜：{cand_n} 个（覆盖 {dist_n} 区县）"
                f" | 头部深度体检：{kpis.get('swept_building_count', 0)} 栋（入驻 {tot_ent_sum:,} 家）"
            )
            if deep_probe_enabled and forensics:
                topbar_sub += f" | 关联核查：{fkpis.get('probed_tenants', 0)} 家"
            topbar_sub += f" | 状态：{'样例演练' if ds.get('dry_run') else '真实采集'}"

            kpi_cards = [
                f'<div class="kpi"><div class="label">区域在册载体总量</div><div class="val">{reg_tot:,} 个</div><div class="hint">目标城市/区域同类型全部在册楼盘</div></div>',
                f'<div class="kpi"><div class="label">优选去重载体名录</div><div class="val">{cand_n} 个</div><div class="hint">覆盖 {dist_n} 个区县 · 百企以上高密度 {scale_100_n} 个</div></div>',
                f'<div class="kpi"><div class="label">重点核查的楼宇</div><div class="val">{kpis.get("swept_building_count", 0)} 栋</div><div class="hint">深度覆盖公开入驻 {tot_ent_sum:,} 家 · 实际办公 {tot_off_sum:,} 家</div></div>',
                f'<div class="kpi"><div class="label">标杆载体科创密度</div><div class="val">高企 {elite_ht}</div><div class="hint">专精特新/瞪羚 {elite_gi} 家 · 行业CR3 {_esc(fkpis.get("industry_cr3_pct", "-"))}</div></div>',
                f'<div class="kpi"><div class="label">已采驻楼走访名录</div><div class="val" id="kpiResCount">{kpis.get("swept_resident_count", 0)} 家</div><div class="hint">含跨城驻场伙伴 {op_cnt} 家 · 按筛选更新</div></div>',
            ]
            if deep_probe_enabled and forensics:
                kpi_cards.append(f'<div class="kpi"><div class="label">租户司法记录与招投标情况</div><div class="val">{fkpis.get("probed_tenants", 0)} 家</div><div class="hint">风险预警 {fkpis.get("high_risk_tenants", 0)} · 活跃标讯 {fkpis.get("active_bid_tenants", 0)}</div></div>')
        else:
            topbar_sub = (
                f"深度画像载体：{kpis.get('swept_building_count', 0)} 栋"
                f" | 公开入驻企业：{tot_ent_sum:,} 家 | 走访名录：{kpis.get('swept_resident_count', 0)} 家"
            )
            if deep_probe_enabled and forensics:
                topbar_sub += f" | 关联核查：{fkpis.get('probed_tenants', 0)} 家"
            topbar_sub += f" | 状态：{'样例演练' if ds.get('dry_run') else '真实采集'}"

            kpi_cards = [
                f'<div class="kpi"><div class="label">深度画像楼宇/园区</div><div class="val">{kpis.get("swept_building_count", 0)} 栋</div><div class="hint">涵盖硬件参数、租户结构与3年迁移年鉴</div></div>',
                f'<div class="kpi"><div class="label">累计公开入驻企业</div><div class="val">{tot_ent_sum:,} 家</div><div class="hint">实际办公入驻 {tot_off_sum:,} 家</div></div>',
                f'<div class="kpi"><div class="label">榜单科创名企密度</div><div class="val">高企 {elite_ht}</div><div class="hint">专精特新/瞪羚 {elite_gi} 家 · 行业CR3 {_esc(fkpis.get("industry_cr3_pct", "-"))}</div></div>',
                f'<div class="kpi"><div class="label">驻楼企业走访名录</div><div class="val" id="kpiResCount">{kpis.get("swept_resident_count", 0)} 家</div><div class="hint">含跨城驻场伙伴 {op_cnt} 家 · 按筛选更新</div></div>',
            ]
            if deep_probe_enabled and forensics:
                kpi_cards.append(f'<div class="kpi"><div class="label">租户司法记录与招投标情况</div><div class="val">{fkpis.get("probed_tenants", 0)} 家</div><div class="hint">风险预警 {fkpis.get("high_risk_tenants", 0)} · 活跃标讯 {fkpis.get("active_bid_tenants", 0)}</div></div>')

        fence_cols_cls = "fence-grid-2" if len(swept) >= 2 else "fence-list"
        hud_grid_html = (
            '<section class="panel" id="sec-fences">'
            f'<div class="panel-title">目标楼宇电子围栏 GIS 轮廓与基础参数（共 {len(swept)} 栋）</div>'
            f'<div class="{fence_cols_cls}">{fence_cards}</div>'
            '</section>'
        )
        own_office_section = ""
    else:
        topbar_sub = f"覆盖城市：{kpis.get('city_count', 0)} 个"
        if aff_enabled:
            topbar_sub += f" | 全资子公司补全：+{aff_exp.get('added_office_records', 0)} 处 / 净增 {len(aff_exp.get('net_new_cities') or [])} 城 / {len(aff_exp.get('net_new_buildings') or [])} 楼"
        if sweep_enabled:
            topbar_sub += f" | 走访目标楼宇：{kpis.get('swept_building_count', 0)} 栋 | 驻楼名录：{kpis.get('swept_resident_count', 0)} 家"
        if deep_probe_enabled and forensics:
            topbar_sub += f" | 关联核查：{fkpis.get('probed_tenants', 0)} 家"
        topbar_sub += f" | 状态：{'样例演练' if ds.get('dry_run') else '真实采集'}"

        kpi_cards = [
            f'<div class="kpi"><div class="label">主主体直属办公网点</div><div class="val">{kpis.get("office_sample_count", 0)} 处</div><div class="hint">实际办公 {kpis.get("actual_office_count", 0)} · 工商挂靠 {kpis.get("reg_office_count", 0)}</div></div>',
            f'<div class="kpi"><div class="label">全国城市 / 省份分布</div><div class="val">{kpis.get("city_count", 0)} 城 / {kpis.get("province_count", 0)} 省</div><div class="hint">主主体全国独立口径统计</div></div>',
        ]
        if aff_enabled:
            kpi_cards.append(
                f'<div class="kpi"><div class="label">全资子公司穿透补全</div>'
                f'<div class="val">+{aff_exp.get("added_office_records", 0)} 处</div>'
                f'<div class="hint">穿透 {aff_exp.get("probed_subsidiaries_count", 0)} 家 · 净增 {len(aff_exp.get("net_new_cities") or [])} 城 / {len(aff_exp.get("net_new_buildings") or [])} 楼</div></div>'
            )
        if sweep_enabled:
            elite_hint = f"含高企 {elite_ht} · 专精特新 {elite_gi} 家" if (elite_ht or elite_gi) else "明确ID或指定楼宇"
            res_hint = f"含跨城驻场伙伴 {op_cnt} 家 · 按筛选动态更新" if op_cnt else "按当前筛选动态更新"
            kpi_cards.append(f'<div class="kpi"><div class="label">深度画像目标楼宇</div><div class="val">{kpis.get("swept_building_count", 0)} 栋</div><div class="hint">{elite_hint}</div></div>')
            kpi_cards.append(f'<div class="kpi"><div class="label">驻楼可拜访企业</div><div class="val" id="kpiResCount">{kpis.get("swept_resident_count", 0)} 家</div><div class="hint">{res_hint}</div></div>')
        if deep_probe_enabled and forensics:
            kpi_cards.append(f'<div class="kpi"><div class="label">驻楼企业司法记录与招投标情况</div><div class="val">{fkpis.get("probed_tenants", 0)} 家</div><div class="hint">外部风险预警 {fkpis.get("high_risk_tenants", 0)} · 活跃标讯 {fkpis.get("active_bid_tenants", 0)}</div></div>')

        hud_grid_html = (
            '<section class="hud-grid">'
            f'<div class="panel"><div class="panel-title">全国办公网点双层热力分布（主主体直属 + 全资子公司/异地活跃补全）</div>{map_svg}</div>'
            f'<div class="panel"><div class="panel-title">目标楼宇与电子围栏轮廓</div><div class="fence-list">{fence_cards}</div></div>'
            '</section>'
            if sweep_enabled
            else f'<section class="panel"><div class="panel-title">全国办公网点区域热力分布</div>{map_svg}</section>'
        )
        own_office_section = (
            '<section class="table-card">'
            f'<div class="panel-title">目标企业自身办公网点清单（{len(offices)} 处）</div>'
            '<table><thead><tr><th>#</th><th>办公地址</th><th>城市</th><th>所在楼宇</th><th>入驻方式</th><th>地址来源</th></tr></thead>'
            f'<tbody>{init_off_html}</tbody></table></section>'
            if offices else ""
        )

    b_opts_html = "".join(f'<option value="{_esc(x)}">{_esc(x)}</option>' for x in building_opts)
    s_opts_html = "".join(f'<option value="{_esc(x)}">{_esc(x)}</option>' for x in settle_opts)
    sweep_table_html = (
        '<section class="filter-bar">'
        f'<div class="fgroup"><label>所在楼宇</label><select id="fBuilding"><option value="">全部目标楼宇</option>{b_opts_html}</select></div>'
        f'<div class="fgroup"><label>入驻方式</label><select id="fSettle"><option value="">全部方式</option>{s_opts_html}</select></div>'
        '<div class="fgroup" style="flex:1;min-width:220px;"><label>企业/行业/地址关键词</label><input id="fKw" type="text" placeholder="搜索驻楼企业名称、楼层地址或行业..."></div>'
        '</section>'
        '<section class="table-card">'
        f'<div class="panel-title">写字楼驻楼企业走访名录（<span id="tblCount">{len(residents)}</span> 家）</div>'
        '<table><thead><tr><th>#</th><th>企业名称</th><th>所在楼宇</th><th>入驻分类</th><th>所属行业</th><th>实际入驻地址</th><th>注册地址</th></tr></thead>'
        f'<tbody id="tblBody">{init_res_html}</tbody></table>'
        '</section>'
        if (sweep_enabled and residents) else ""
    )

    sweep_buttons_html = (
        '<button class="btn" id="btnReset" type="button">重置筛选</button>'
        '<button class="btn" id="btnCsv" type="button">导出走访名录 CSV</button>'
        if sweep_enabled else ""
    )

    res_json = json.dumps(residents, ensure_ascii=False).replace("<", "\\u003c").replace("</script", "<\\/script")
    cand_json = json.dumps(cand_js_rows, ensure_ascii=False).replace("<", "\\u003c").replace("</script", "<\\/script")
    candidates_panel_top = candidates_panel if mode == "region_scan" else ""
    candidates_panel_bottom = "" if mode == "region_scan" else candidates_panel
    vendor_path = pathlib.Path(__file__).resolve().parents[1] / "assets" / "vendor" / "echarts.min.js"
    vendor_js = vendor_path.read_text(encoding="utf-8") if vendor_path.exists() else ""

    html_doc = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(page_h1)}</title>
<style>
:root {{
  --bg:#071122; --card:#0d1b33; --ink:#e2e8f0; --muted:#94a3b8;
  --navy:#1d4ed8; --accent:#38bdf8; --border:#1e3a5f; --badge:#172b4d; --badge-fg:#7dd3fc;
}}
body.theme-light {{
  --bg:#f3f6fb; --card:#ffffff; --ink:#0f172a; --muted:#64748b;
  --navy:#0f3a6e; --accent:#0284c7; --border:#d7e2ef; --badge:#e8f2fc; --badge-fg:#0b4f94;
}}
*{{box-sizing:border-box;}}
body{{margin:0;font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif;background:var(--bg);color:var(--ink);line-height:1.5;}}
.topbar{{background:linear-gradient(120deg,#081c3a,#0f3c73);color:#fff;padding:18px 26px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;border-bottom:1px solid #1e4b85;}}
.topbar h1{{margin:0;font-size:20px;letter-spacing:.3px;}}
.sub{{font-size:12px;opacity:.88;margin-top:4px;}}
.actions{{display:flex;gap:8px;flex-wrap:wrap;}}
.btn{{border:1px solid rgba(255,255,255,.35);background:rgba(255,255,255,.12);color:#fff;padding:7px 12px;border-radius:6px;cursor:pointer;font-size:12px;}}
.btn:hover{{background:rgba(255,255,255,.24);}}
.btn-inline{{border:1px solid var(--border);background:var(--navy);color:#fff;padding:7px 12px;border-radius:6px;cursor:pointer;font-size:12px;white-space:nowrap;}}
.btn-inline:hover{{opacity:.9;}}
.wrap{{max-width:1380px;margin:0 auto;padding:18px 20px 40px;display:flex;flex-direction:column;gap:16px;}}
.notice,.intel-box{{background:var(--card);border-left:4px solid var(--accent);border-radius:8px;padding:10px 14px;font-size:12px;color:var(--muted);border-top:1px solid var(--border);border-right:1px solid var(--border);border-bottom:1px solid var(--border);}}
.kpi-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;}}
.kpi{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:14px 16px;}}
.kpi .label{{font-size:12px;color:var(--muted);}}
.kpi .val{{font-size:22px;font-weight:700;color:var(--accent);margin:4px 0;}}
.kpi .hint{{font-size:11px;color:var(--muted);}}
.hud-grid{{display:grid;grid-template-columns:1.2fr 1fr;gap:14px;}}
@media(max-width:980px){{.hud-grid{{grid-template-columns:1fr;}}}}
.panel{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:14px;}}
.panel-title{{font-size:14px;font-weight:700;margin-bottom:10px;color:var(--ink);}}
.fence-list{{display:grid;grid-template-columns:1fr;gap:12px;}}
.fence-grid-2{{display:grid;grid-template-columns:repeat(auto-fit,minmax(420px,1fr));gap:12px;}}
@media(max-width:640px){{.fence-grid-2{{grid-template-columns:1fr;}}}}
.sub-mini{{font-size:11px;color:var(--muted);margin-top:2px;}}
.fence-card{{border:1px solid var(--border);border-radius:8px;padding:10px 12px;background:rgba(15,23,42,.18);}}
.fence-head{{display:flex;justify-content:space-between;align-items:center;gap:8px;}}
.fence-sub,.fence-foot{{font-size:11px;color:var(--muted);margin:4px 0;}}
.fence-metrics{{display:flex;flex-wrap:wrap;gap:12px;font-size:12px;margin:6px 0;}}
.empty-fence,.empty-tip{{font-size:12px;color:var(--muted);padding:12px;text-align:center;border:1px dashed var(--border);border-radius:8px;}}
.charts-grid{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;}}
@media(max-width:900px){{.charts-grid{{grid-template-columns:1fr;}}}}
.chart-card{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:14px;}}
.chart-frame{{background:#f8fafc;border-radius:8px;padding:6px 6px 2px;border:1px solid #dbe5f0;}}
.filter-bar{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:12px 14px;display:flex;flex-wrap:wrap;gap:10px;align-items:end;}}
.fgroup{{display:flex;flex-direction:column;gap:4px;min-width:160px;}}
.fgroup label{{font-size:11px;color:var(--muted);font-weight:600;}}
.fgroup select,.fgroup input{{padding:7px 10px;border:1px solid var(--border);border-radius:6px;background:var(--bg);color:var(--ink);font-size:12px;}}
.table-card{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:14px;overflow-x:auto;}}
table{{width:100%;border-collapse:collapse;font-size:12px;}}
th{{background:var(--navy);color:#fff;text-align:left;padding:8px 10px;white-space:nowrap;}}
td{{padding:8px 10px;border-bottom:1px solid var(--border);vertical-align:top;}}
.badge{{display:inline-block;padding:2px 8px;border-radius:999px;background:var(--badge);color:var(--badge-fg);font-size:11px;font-weight:600;white-space:nowrap;}}
.badge-real{{background:#064e3b;color:#6ee7b7;}}
.badge-internal{{background:#451a03;color:#fde68a;border:1px solid #92400e;}}
.badge-warn{{background:#451a03;color:#fde68a;border:1px solid #b45309;}}
.badge-tier{{background:#1e3a8a;color:#bfdbfe;border:1px solid #3b82f6;}}
.badge-onsite{{background:#3b0764;color:#e9d5ff;border:1px solid #9333ea;}}
body.theme-light .badge-real{{background:#dcfce7;color:#166534;}}
body.theme-light .badge-internal{{background:#fef3c7;color:#92400e;border-color:#fde68a;}}
body.theme-light .badge-warn{{background:#fef3c7;color:#92400e;border-color:#fde68a;}}
body.theme-light .badge-tier{{background:#dbeafe;color:#1e40af;border-color:#93c5fd;}}
body.theme-light .badge-onsite{{background:#f3e8ff;color:#6b21a8;border-color:#d8b4fe;}}
.sc-grid{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:11px;}}
@media(max-width:860px){{.sc-grid{{grid-template-columns:1fr;}}}}
.sc-card{{background:var(--bg);border:1px solid var(--border);border-left:4px solid var(--accent);border-radius:9px;padding:11px 13px;display:flex;flex-direction:column;gap:6px;}}
.sc-card.sc-ok{{border-left-color:#16a34a;}} .sc-card.sc-warn{{border-left-color:#d97706;}} .sc-card.sc-navy{{border-left-color:#2563eb;}}
.sc-head{{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;}}
.sc-title{{font-size:13px;color:var(--ink);}}
.sc-aud{{font-size:10.5px;font-weight:700;padding:2px 8px;border-radius:999px;background:var(--badge);color:var(--badge-fg);white-space:nowrap;}}
.sc-sig,.sc-act{{font-size:12px;color:var(--ink);line-height:1.58;}}
.sc-sig strong,.sc-act strong{{color:var(--accent);}}
body.theme-light .sc-sig strong,body.theme-light .sc-act strong{{color:var(--navy);}}
.prestige-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(460px,1fr));gap:12px;}}
@media(max-width:640px){{.prestige-grid{{grid-template-columns:1fr;}}}}
.prestige-card{{background:var(--bg);border:1px solid var(--border);border-top:3px solid var(--accent);border-radius:9px;padding:12px 14px;display:flex;flex-direction:column;gap:7px;}}
.prestige-head{{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;}}
.prestige-badges{{display:flex;gap:6px;flex-wrap:wrap;}}
.prestige-kpis{{display:flex;flex-wrap:wrap;gap:10px;padding:7px 10px;border-radius:7px;background:var(--card);border:1px solid var(--border);font-size:11.5px;color:var(--muted);}}
.prestige-kpis b{{color:var(--accent);font-size:12.5px;}}
.prestige-row,.prestige-alias{{font-size:12px;color:var(--ink);line-height:1.55;}}
.prestige-alias{{padding:5px 9px;border-radius:6px;background:rgba(56,189,248,.09);border-left:3px solid var(--accent);}}
.substance-bar{{background:var(--bg);border:1px solid var(--border);border-left:4px solid var(--accent);border-radius:8px;padding:10px 12px;margin-bottom:10px;}}
.sub-head{{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:5px;font-size:12.5px;}}
.sub-note{{font-size:12px;color:var(--ink);line-height:1.55;}}
.aff-chips{{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:10px;margin-bottom:10px;}}
.aff-chip{{background:var(--bg);border:1px solid var(--border);border-left:3px solid var(--accent);border-radius:8px;padding:8px 11px;font-size:12px;color:var(--ink);line-height:1.55;}}
@media print{{.filter-bar,.actions{{display:none !important;}}.sc-grid{{grid-template-columns:repeat(2,minmax(0,1fr)) !important;}}.sc-card,.prestige-card,.substance-bar{{break-inside:avoid !important;page-break-inside:avoid !important;}}.badge-real{{background:#dcfce7 !important;color:#166534 !important;}}.badge-internal,.badge-warn{{background:#fef3c7 !important;color:#92400e !important;}}.badge-tier{{background:#dbeafe !important;color:#1e40af !important;}}.badge-onsite{{background:#f3e8ff !important;color:#6b21a8 !important;}}}}
</style>
</head>
<body>
<header class="topbar">
  <div>
    <h1>{_esc(page_h1)}</h1>
    <div class="sub">{_esc(topbar_sub)}</div>
  </div>
  <div class="actions">
    <button class="btn" id="btnTheme" type="button">切换显示主题</button>
    {sweep_buttons_html}
    <button class="btn" onclick="window.print()" type="button">打印 / 存PDF</button>
  </div>
</header>
<main class="wrap">
  <div class="notice"><strong>合规口径：</strong>{_esc(model.get('methodology_note'))}</div>
  {hygiene_box}
  {offsite_box}
  {reloc_box}
  <section class="kpi-grid">{"".join(kpi_cards)}</section>
  {scenarios_panel}
  {compare_panel}
  {candidates_panel_top}
  {hud_grid_html}
  {charts_html}
  {affiliate_panel}
  {prestige_panel}
  {partners_panel}
  {leads_panel}
  {"".join(l3_panels)}
  {l4_panel}
  {sweep_table_html}
  {candidates_panel_bottom}
  {own_office_section}
</main>
<script>
const ALL_RESIDENTS = {res_json};
const ALL_CANDIDATES = {cand_json};
(function(){{
  const btnTheme = document.getElementById('btnTheme');
  if (btnTheme) btnTheme.onclick=()=>{{
    const light = document.body.classList.toggle('theme-light');
    document.body.classList.toggle('theme-dark', !light);
  }};
  function esc(s){{return String(s??'').replace(/[&<>"]/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}}[c]));}}
  const elB=document.getElementById('fBuilding'), elS=document.getElementById('fSettle'),
        elKw=document.getElementById('fKw'), tbody=document.getElementById('tblBody');
  if (elB && elS && elKw && tbody) {{
    let filtered = ALL_RESIDENTS.slice();
    function render(){{
      const b=elB.value, s=elS.value, kw=elKw.value.trim().toLowerCase();
      filtered = ALL_RESIDENTS.filter(r=>{{
        if(b && r.building_name!==b) return false;
        if(s && r.settle_class!==s) return false;
        if(kw && !((r.enterprise+' '+r.office_address+' '+r.reg_address+' '+r.industry).toLowerCase().includes(kw))) return false;
        return true;
      }});
      const kEl = document.getElementById('kpiResCount'); if (kEl) kEl.textContent=filtered.length+' 家';
      const tEl = document.getElementById('tblCount'); if (tEl) tEl.textContent=filtered.length;
      tbody.innerHTML = filtered.length ? filtered.map(r=>`<tr><td>${{r.index}}</td><td><strong>${{esc(r.enterprise)}}</strong>${{r.is_cross_city_onsite?' <span class="badge badge-onsite">异地驻场</span>':''}}</td><td>${{esc(r.building_name)}}</td><td><span class="badge ${{r.settle_class==='实际办公入驻'?'badge-real':''}}">${{esc(r.settle_class)}}</span></td><td>${{esc(r.industry)}}</td><td>${{esc(r.office_address)}}</td><td>${{esc(r.reg_address)}}</td></tr>`).join('') : "<tr><td colspan='7'>无匹配筛选条件的驻楼企业</td></tr>";
    }}
    [elB,elS,elKw].forEach(el=>el.addEventListener('input',render));
    const btnReset = document.getElementById('btnReset');
    if (btnReset) btnReset.onclick=()=>{{elB.value='';elS.value='';elKw.value='';render();}};
    const btnCsv = document.getElementById('btnCsv');
    if (btnCsv) btnCsv.onclick=()=>{{
      const head=['序号','企业名称','是否异地驻场','所在楼宇','楼宇ID','入驻分类','所属行业','入驻地址','注册地址','拜访状态'];
      const lines=[head.join(',')].concat(filtered.map(r=>[r.index,r.enterprise,r.is_cross_city_onsite?('是('+r.reg_city+'->'+r.office_city+')'):'否',r.building_name,r.building_id,r.settle_class,r.industry,r.office_address,r.reg_address,r.visit_status].map(v=>'"'+String(v??'').replace(/"/g,'""')+'"').join(',')));
      const blob=new Blob(['\\uFEFF'+lines.join('\\n')],{{type:'text/csv;charset=utf-8;'}});
      const a=document.createElement('a'); a.href=URL.createObjectURL(blob); a.download='写字楼驻楼企业筛选名录.csv'; a.click();
    }};
  }}
  const cDist=document.getElementById('fCandDist'), cScale=document.getElementById('fCandScale'),
        cStat=document.getElementById('fCandStatus'), cKw=document.getElementById('fCandKw'),
        cBody=document.getElementById('candBody');
  if (cDist && cScale && cStat && cKw && cBody && ALL_CANDIDATES.length) {{
    let cFiltered = ALL_CANDIDATES.slice();
    function renderCand(){{
      const d=cDist.value, minS=parseInt(cScale.value||'0',10)||0, st=cStat.value, kw=cKw.value.trim().toLowerCase();
      cFiltered = ALL_CANDIDATES.filter(x=>{{
        if(d && x.district!==d) return false;
        if(minS>0 && (x.count_num||0)<minS) return false;
        if(st && x.status!==st) return false;
        if(kw && !((x.name+' '+x.district+' '+x.address+' '+x.property_type).toLowerCase().includes(kw))) return false;
        return true;
      }});
      const cntEl = document.getElementById('candCount'); if (cntEl) cntEl.textContent=cFiltered.length;
      cBody.innerHTML = cFiltered.length ? cFiltered.map(x=>`<tr><td>${{x.index}}</td><td><strong>${{esc(x.name)}}</strong></td><td>${{esc(x.district)}}</td><td>${{esc(x.property_type)}}</td><td><strong>${{esc(x.count_text)}}</strong></td><td><span class="badge ${{x.status==='已核查'?'badge-real':''}}">${{esc(x.status)}}</span></td><td>${{esc(x.address)}}</td><td><code>${{esc(x.estate_id)}}</code></td></tr>`).join('') : "<tr><td colspan='8'>无匹配筛选条件的区域载体</td></tr>";
    }}
    [cDist,cScale,cStat,cKw].forEach(el=>el.addEventListener('input',renderCand));
    [cDist,cScale,cStat].forEach(el=>el.addEventListener('change',renderCand));
    const btnCandCsv = document.getElementById('btnCandCsv');
    if (btnCandCsv) btnCandCsv.onclick=()=>{{
      const head=['排名','楼宇/园区名称','所在区县','物业类型','入驻企业总数','核查状态','详细地址','楼宇ID'];
      const lines=[head.join(',')].concat(cFiltered.map(x=>[x.index,x.name,x.district,x.property_type,x.count_num,x.status,x.address,x.estate_id].map(v=>'"'+String(v??'').replace(/"/g,'""')+'"').join(',')));
      const blob=new Blob(['\\uFEFF'+lines.join('\\n')],{{type:'text/csv;charset=utf-8;'}});
      const a=document.createElement('a'); a.href=URL.createObjectURL(blob); a.download='区域优选载体全量排行榜.csv'; a.click();
    }};
  }}
}})();
</script>
<script>{vendor_js}</script>
<script>
(function(){{
  if(typeof echarts==='undefined'||typeof handaasChartOption!=='function') return;
  document.querySelectorAll('.chart-frame').forEach(function(frame){{
    var el=frame.querySelector('.chart-canvas');
    if(!el) return;
    try{{
      var spec=JSON.parse(el.getAttribute('data-spec')||'{{}}');
      var opt=handaasChartOption(spec);
      if(!opt) return;
      var chart=echarts.init(el,null,{{renderer:'svg'}});
      chart.setOption(opt);
      frame.setAttribute('data-chart-state','ready');
      var st=frame.querySelector('.chart-status');
      if(st) st.textContent='交互视图已就绪';
    }}catch(e){{}}
  }});
}})();
</script>
</body>
</html>"""
    return embed_static_charts(html_doc, vendor_path)
