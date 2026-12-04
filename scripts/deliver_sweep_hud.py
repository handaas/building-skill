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
    "广州": "广东省", "深圳": "广东省", "佛山": "广东省", "东莞": "广东省", "珠海": "广东省", "惠州": "广东省",
    "杭州": "浙江省", "宁波": "浙江省", "温州": "浙江省", "嘉兴": "浙江省",
    "南京": "江苏省", "苏州": "江苏省", "无锡": "江苏省", "常州": "江苏省",
    "成都": "四川省", "绵阳": "四川省", "武汉": "湖北省", "长沙": "湖南省",
    "西安": "陕西省", "郑州": "河南省", "合肥": "安徽省", "福州": "福建省", "厦门": "福建省",
    "济南": "山东省", "青岛": "山东省", "沈阳": "辽宁省", "大连": "辽宁省",
    "哈尔滨": "黑龙江省", "长春": "吉林省", "昆明": "云南省", "贵阳": "贵州省",
    "南宁": "广西壮族自治区", "海口": "海南省", "石家庄": "河北省", "太原": "山西省",
    "南昌": "江西省", "呼和浩特": "内蒙古自治区", "兰州": "甘肃省", "银川": "宁夏回族自治区",
    "西宁": "青海省", "乌鲁木齐": "新疆维吾尔自治区", "拉萨": "西藏自治区",
}


def _esc(val: Any) -> str:
    return html.escape(str(val if val is not None else "-"), quote=True)


def _norm_prov(name: str) -> str:
    return re.sub(r"(省|市|壮族自治区|回族自治区|维吾尔自治区|自治区|特别行政区)$", "", str(name or "").strip())


def _project_lon_lat(lon: float, lat: float) -> Tuple[float, float]:
    x = (lon - 73.0) / (136.0 - 73.0) * 620.0 + 20.0
    y = 450.0 - (lat - 17.5) / (54.0 - 17.5) * 420.0
    return round(x, 1), round(y, 1)


def _render_china_map_svg(model: Mapping[str, Any], geo_path: pathlib.Path) -> str:
    """Project bundled china-geo.json into an offline deterministic SVG map."""
    if not geo_path.exists():
        return '<div class="empty-tip">未找到离线地图底图资产，请核对 assets/china-geo.json。</div>'
    geo_data = json.loads(geo_path.read_text(encoding="utf-8"))
    features = ((geo_data.get("china") or {}).get("features")) or []

    prov_values: Dict[str, int] = {}
    for row in model.get("province_stats") or []:
        key = _norm_prov(row.get("name", ""))
        if key:
            prov_values[key] = prov_values.get(key, 0) + int(row.get("value") or 0)
    city_bubbles: Dict[str, Dict[str, Any]] = {}
    for row in model.get("city_stats") or []:
        cname = str(row.get("name") or "")
        val = int(row.get("value") or 0)
        matched_prov = next((p for c_prefix, p in _CITY_TO_PROVINCE.items() if cname.startswith(c_prefix)), "")
        if matched_prov:
            pk = _norm_prov(matched_prov)
            prov_values.setdefault(pk, val)
            entry = city_bubbles.setdefault(pk, {"cities": [], "total": 0})
            entry["cities"].append(f"{cname}({val})")
            entry["total"] += val

    paths_svg: List[str] = []
    markers_svg: List[str] = []
    max_val = max(prov_values.values(), default=1) or 1

    for feat in features:
        props = feat.get("properties") or {}
        pname = str(props.get("name") or "")
        pk = _norm_prov(pname)
        val = prov_values.get(pk, 0)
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

        fill = "rgba(14,165,233,0.42)" if val > 0 else "rgba(30,58,108,0.22)"
        stroke = "#38bdf8" if val > 0 else "#475569"
        paths_svg.append(
            f'<path d="{"".join(d_parts)}" fill="{fill}" stroke="{stroke}" stroke-width="0.9">'
            f'<title>{_esc(pname)}: {val} 处网点</title></path>'
        )

        cp = props.get("cp")
        if val > 0 and isinstance(cp, (list, tuple)) and len(cp) >= 2:
            cx, cy = _project_lon_lat(float(cp[0]), float(cp[1]))
            r = round(5.5 + (val / max_val) * 9.5, 1)
            label_note = "、".join((city_bubbles.get(pk) or {}).get("cities", [])) or f"{_esc(pname)}({val})"
            markers_svg.append(
                f'<circle cx="{cx}" cy="{cy}" r="{r + 4}" fill="rgba(56,189,248,0.22)" />'
                f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="#0ea5e9" stroke="#e0f2fe" stroke-width="1.4">'
                f'<title>{_esc(label_note)}</title></circle>'
                f'<text x="{cx}" y="{cy - r - 3}" text-anchor="middle" font-size="10" font-weight="600" fill="#e0f2fe" stroke="#0b172a" stroke-width="2" paint-order="stroke">{_esc(pk)} {val}</text>'
            )

    return (
        '<svg viewBox="0 0 660 470" width="100%" height="360" xmlns="http://www.w3.org/2000/svg" '
        'style="background:radial-gradient(circle at 50% 45%,#112647,#071122);border-radius:10px;border:1px solid #1e3a5f;">'
        + "".join(paths_svg)
        + "".join(markers_svg)
        + '<text x="16" y="454" font-size="10" fill="#94a3b8">注：区域高亮与气泡基于本次办公地址省市分布绘制（未披露地理坐标不自动补点）</text>'
        + "</svg>"
    )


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

    return (
        '<div class="fence-card">'
        f'<div class="fence-head"><strong>{_esc(building.get("estate_name"))}</strong>'
        f'<span class="badge">{_esc(building.get("property_type"))}</span></div>'
        f'<div class="fence-sub">{_esc(building.get("address"))}</div>'
        f'<div class="fence-metrics">'
        f'<span>实际办公入驻：<b>{_esc(building.get("office_settle_count"))}</b></span>'
        f'<span>工商注册入驻：<b>{_esc(building.get("reg_settle_count"))}</b></span>'
        f'<span>在租均价：<b>{_esc(building.get("avg_rent_price"))}</b></span>'
        f'</div>'
        f'{svg_html}'
        f'<div class="fence-foot">商圈：{_esc(building.get("business_circle"))} | 物业：{_esc(building.get("property_company"))} | {_esc(building.get("association_scope"))}</div>'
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


def _chart_specs(model: Mapping[str, Any]) -> List[tuple[str, str, Dict[str, Any]]]:
    specs: List[tuple[str, str, Dict[str, Any]]] = []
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
    yb_source = next((b for b in (model.get("swept_buildings") or []) if b.get("yearbook")), None)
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
    """Render offline GIS/HUD building sweep command center HTML with L3/L4 forensics & opt-in hiding."""
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    ds_enabled = ds.get("enabled_modules") or {}
    forensics = core.get("building_forensics") if isinstance(core.get("building_forensics"), Mapping) else {}
    hygiene = ds.get("data_hygiene") if isinstance(ds.get("data_hygiene"), Mapping) else {}

    sweep_enabled = bool(
        forensics.get("sweep_enabled")
        if "sweep_enabled" in forensics
        else ds_enabled.get("sweep_enabled", True)
    )
    deep_probe_enabled = bool(
        forensics.get("deep_probe_enabled")
        if "deep_probe_enabled" in forensics
        else ds_enabled.get("deep_probe_enabled", bool(forensics.get("tenant_probes")))
    )

    model = core.get("building_sweep") or build_building_sweep_model(
        payload,
        swept_buildings=None if sweep_enabled else [],
        dry_run=bool(ds.get("dry_run")),
    )
    kpis = model.get("kpis") or {}
    fkpis = forensics.get("summary_kpis") if isinstance(forensics.get("summary_kpis"), Mapping) else {}
    swept: List[Dict[str, Any]] = list(model.get("swept_buildings") or []) if sweep_enabled else []
    residents: List[Dict[str, Any]] = list(model.get("resident_enterprises") or []) if sweep_enabled else []
    offices: List[Dict[str, Any]] = list(model.get("office_points") or [])
    offsite = (model.get("offsite_summary") or {}) if sweep_enabled else {}
    relocs: List[Dict[str, Any]] = list(model.get("relocation_signals") or []) if sweep_enabled else []

    subject_name = str(model.get("subject_name") or "目标企业")
    geo_path = pathlib.Path(__file__).resolve().parents[1] / "assets" / "china-geo.json"
    map_svg = _render_china_map_svg(model, geo_path)
    fence_cards = "".join(_render_fence_card(b, idx) for idx, b in enumerate(swept[:4])) or (
        '<div class="empty-tip">本次查询未指定扫楼楼宇ID，或企业办公明细未返回明确楼宇ID（可用 <code>--building-id</code> 指定扫楼目标）。</div>'
    )

    chart_blocks = [_chart_block(t, k, s) for t, k, s in _chart_specs(model)]
    charts_html = f'<section class="charts-grid">{"".join(chart_blocks)}</section>' if chart_blocks else ""

    building_opts = sorted({str(r.get("building_name") or "") for r in residents if r.get("building_name") not in (None, "", "-")})
    settle_opts = sorted({str(r.get("settle_class") or "") for r in residents if r.get("settle_class") not in (None, "", "-")})

    hygiene_box = (
        f'<div class="intel-box"><strong>MCP 首步数据质检：</strong>{_esc(hygiene.get("summary_text"))}</div>'
        if hygiene.get("summary_text") else ""
    )
    offsite_box = (
        f'<div class="intel-box"><strong>异地办公识别：</strong>{_esc(offsite.get("summary"))}｜活跃区域：{_esc("、".join(offsite.get("active_regions") or []) or "-")}</div>'
        if (sweep_enabled and offsite) else ""
    )
    reloc_box = (
        '<div class="intel-box"><strong>潜在迁址线索：</strong>'
        + "；".join(f"{_esc(x.get('signal_type'))}（{_esc(x.get('target_city'))}：{_esc(x.get('trigger_reason'))}）" for x in relocs)
        + "</div>"
        if (sweep_enabled and relocs) else ""
    )

    init_res_html = "".join(
        f"<tr><td>{r['index']}</td><td><strong>{_esc(r['enterprise'])}</strong></td>"
        f"<td>{_esc(r['building_name'])}</td>"
        f"<td><span class='badge {'badge-real' if r['settle_class']=='实际办公入驻' else ''}'>{_esc(r['settle_class'])}</span></td>"
        f"<td>{_esc(r['industry'])}</td><td>{_esc(r['office_address'])}</td><td>{_esc(r['reg_address'])}</td></tr>"
        for r in residents[:80]
    ) or "<tr><td colspan='7'>暂无驻楼扫楼名录记录（请查看下方企业自有办公网点明细表）</td></tr>"

    init_off_html = "".join(
        f"<tr><td>{o['index']}</td><td>{_esc(o['address'])}</td><td>{_esc(o['city'])}</td>"
        f"<td>{_esc(o['building_name'])}</td><td><span class='badge'>{_esc(o['settle_class'])}</span></td><td>{_esc(o['source_type'])}</td></tr>"
        for o in offices[:60]
    ) or "<tr><td colspan='6'>暂无办公网点明细</td></tr>"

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
                '<section class="table-card"><div class="panel-title">L3 楼宇存续、空置风险与年鉴净流向研判</div>'
                '<table><thead><tr><th>楼宇名称</th><th>入驻总数</th><th>实际办公占比</th><th>存续与异常提示</th><th>年鉴净流向</th><th>健康评级</th></tr></thead>'
                f'<tbody>{v_tr}</tbody></table></section>'
            )
        ind_rows = list(forensics.get("industry_clusters") or [])
        if ind_rows:
            i_tr = "".join(
                f"<tr><td><strong>{_esc(x['industry'])}</strong></td><td>{_esc(x['office_count'])}</td>"
                f"<td>{_esc(x['reg_count'])}</td><td>{_esc(x['share_hint'])}</td></tr>"
                for x in ind_rows
            )
            l3_panels.append(
                f'<section class="table-card"><div class="panel-title">L3 驻楼行业锚定集群（CR3：{_esc(fkpis.get("industry_cr3_pct", "-"))}）</div>'
                '<table><thead><tr><th>行业大类</th><th>实际办公数</th><th>注册入驻数</th><th>占比推算与锚定标识</th></tr></thead>'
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
                '<section class="table-card"><div class="panel-title">L3 同楼关联/兄弟实体聚类提示</div>'
                '<table><thead><tr><th>所在楼宇</th><th>聚类依据</th><th>主体数</th><th>关联主体清单</th><th>拜访提示</th></tr></thead>'
                f'<tbody>{s_tr}</tbody></table></section>'
            )

    # L4 Cross-MCP Tenant Risk & Bidding Penetration (STRICTLY hidden when deep_probe_enabled=False)
    l4_panel = ""
    if deep_probe_enabled and forensics:
        t_probes = list(forensics.get("tenant_probes") or [])
        if t_probes:
            tp_tr = "".join(
                f"<tr><td><strong>{_esc(x.get('name'))}</strong></td><td>{_esc(x.get('building'))}</td>"
                f"<td>{_esc(x.get('settle_class'))}</td><td>{_esc(x.get('risk_score'))} / {_esc(x.get('risk_level'))}</td>"
                f"<td>{_esc(x.get('risk_flags'))}</td><td><strong>{_esc(x.get('bid_total'))}</strong></td>"
                f"<td><span class='badge'>{_esc(x.get('sweep_priority'))}</span></td></tr>"
                for x in t_probes
            )
            l4_panel = (
                f'<section class="table-card"><div class="panel-title">L4 重点驻楼企业司法风险与标讯活跃度穿透（已探测 {len(t_probes)} 家）</div>'
                '<table><thead><tr><th>企业名称</th><th>所在楼宇</th><th>入驻方式</th><th>风险评分/等级</th><th>司法风险提示</th><th>标讯数</th><th>扫楼建议</th></tr></thead>'
                f'<tbody>{tp_tr}</tbody></table></section>'
            )
        else:
            l4_panel = (
                '<section class="table-card"><div class="panel-title">L4 重点驻楼企业司法风险与标讯活跃度穿透</div>'
                f'<div class="empty-tip">已跨风险/标讯 MCP 穿透 {_esc(fkpis.get("probed_tenants", 0))} 家主体，暂未检出司法红线或招投标命中。</div></section>'
            )

    # Conditional KPI cards & HUD sections (Zero Empty Shell)
    topbar_sub = f"覆盖城市：{kpis.get('city_count', 0)} 个"
    if sweep_enabled:
        topbar_sub += f" | 扫楼目标楼宇：{kpis.get('swept_building_count', 0)} 栋 | 驻楼名录：{kpis.get('swept_resident_count', 0)} 家"
    if deep_probe_enabled and forensics:
        topbar_sub += f" | L4 穿透：{fkpis.get('probed_tenants', 0)} 家"
    topbar_sub += f" | 状态：{'样例演练' if ds.get('dry_run') else '真实采集'}"

    kpi_cards = [
        f'<div class="kpi"><div class="label">企业办公网点样本</div><div class="val">{kpis.get("office_sample_count", 0)} 处</div><div class="hint">实际办公 {kpis.get("actual_office_count", 0)} · 工商挂靠 {kpis.get("reg_office_count", 0)}</div></div>',
        f'<div class="kpi"><div class="label">全国城市 / 省份分布</div><div class="val">{kpis.get("city_count", 0)} 城 / {kpis.get("province_count", 0)} 省</div><div class="hint">省市独立口径统计</div></div>',
    ]
    if sweep_enabled:
        kpi_cards.append(f'<div class="kpi"><div class="label">扫楼深入画像楼宇</div><div class="val">{kpis.get("swept_building_count", 0)} 栋</div><div class="hint">明确ID或指定楼宇</div></div>')
        kpi_cards.append(f'<div class="kpi"><div class="label">驻楼可拜访企业</div><div class="val" id="kpiResCount">{kpis.get("swept_resident_count", 0)} 家</div><div class="hint">按当前筛选动态更新</div></div>')
    if deep_probe_enabled and forensics:
        kpi_cards.append(f'<div class="kpi"><div class="label">L4 驻楼风控/标讯穿透</div><div class="val">{fkpis.get("probed_tenants", 0)} 家</div><div class="hint">风险预警 {fkpis.get("high_risk_tenants", 0)} · 活跃标讯 {fkpis.get("active_bid_tenants", 0)}</div></div>')

    hud_grid_html = (
        '<section class="hud-grid">'
        f'<div class="panel"><div class="panel-title">全国办公网点地理热力分布（离线GeoJSON SVG）</div>{map_svg}</div>'
        f'<div class="panel"><div class="panel-title">扫楼目标楼宇与电子围栏轮廓</div><div class="fence-list">{fence_cards}</div></div>'
        '</section>'
        if sweep_enabled
        else f'<section class="panel"><div class="panel-title">全国办公网点地理热力分布（离线GeoJSON SVG）</div>{map_svg}</section>'
    )

    b_opts_html = "".join(f'<option value="{_esc(x)}">{_esc(x)}</option>' for x in building_opts)
    s_opts_html = "".join(f'<option value="{_esc(x)}">{_esc(x)}</option>' for x in settle_opts)
    sweep_table_html = (
        '<section class="filter-bar">'
        f'<div class="fgroup"><label>所在楼宇</label><select id="fBuilding"><option value="">全部扫楼楼宇</option>{b_opts_html}</select></div>'
        f'<div class="fgroup"><label>入驻方式</label><select id="fSettle"><option value="">全部方式</option>{s_opts_html}</select></div>'
        '<div class="fgroup" style="flex:1;min-width:220px;"><label>企业/行业/地址关键词</label><input id="fKw" type="text" placeholder="搜索驻楼企业名称、楼层地址或行业..."></div>'
        '</section>'
        '<section class="table-card">'
        f'<div class="panel-title">写字楼扫楼入驻企业作战名录（<span id="tblCount">{len(residents)}</span> 家）</div>'
        '<table><thead><tr><th>#</th><th>企业名称</th><th>所在楼宇</th><th>入驻分类</th><th>所属行业</th><th>实际入驻地址</th><th>注册地址</th></tr></thead>'
        f'<tbody id="tblBody">{init_res_html}</tbody></table>'
        '</section>'
        if sweep_enabled else ""
    )

    sweep_buttons_html = (
        '<button class="btn" id="btnReset" type="button">重置筛选</button>'
        '<button class="btn" id="btnCsv" type="button">导出扫楼 CSV</button>'
        if sweep_enabled else ""
    )

    res_json = json.dumps(residents, ensure_ascii=False).replace("<", "\\u003c").replace("</script", "<\\/script")
    vendor_path = pathlib.Path(__file__).resolve().parents[1] / "assets" / "vendor" / "echarts.min.js"
    vendor_js = vendor_path.read_text(encoding="utf-8") if vendor_path.exists() else ""

    html_doc = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(subject_name)} · 办公网点与扫楼作战大屏</title>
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
.fence-card{{border:1px solid var(--border);border-radius:8px;padding:10px 12px;background:rgba(15,23,42,.18);}}
.fence-head{{display:flex;justify-content:space-between;align-items:center;gap:8px;}}
.fence-sub,.fence-foot{{font-size:11px;color:var(--muted);margin:4px 0;}}
.fence-metrics{{display:flex;flex-wrap:wrap;gap:12px;font-size:12px;margin:6px 0;}}
.empty-fence,.empty-tip{{font-size:12px;color:var(--muted);padding:12px;text-align:center;border:1px dashed var(--border);border-radius:8px;}}
.charts-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(420px,1fr));gap:14px;}}
.chart-card{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:14px;}}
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
@media print{{.filter-bar,.actions{{display:none !important;}}}}
</style>
</head>
<body>
<header class="topbar">
  <div>
    <h1>{_esc(subject_name)} · 办公网点与空间作战大屏</h1>
    <div class="sub">{_esc(topbar_sub)}</div>
  </div>
  <div class="actions">
    <button class="btn" id="btnTheme" type="button">切换晴空/夜战HUD</button>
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
  {hud_grid_html}
  {charts_html}
  {"".join(l3_panels)}
  {l4_panel}
  {sweep_table_html}
  <section class="table-card">
    <div class="panel-title">目标企业自身办公网点清单（{len(offices)} 处）</div>
    <table>
      <thead><tr><th>#</th><th>办公地址</th><th>城市</th><th>所在楼宇</th><th>入驻方式</th><th>地址来源</th></tr></thead>
      <tbody>{init_off_html}</tbody>
    </table>
  </section>
</main>
<script>
const ALL_RESIDENTS = {res_json};
(function(){{
  const btnTheme = document.getElementById('btnTheme');
  if (btnTheme) btnTheme.onclick=()=>document.body.classList.toggle('theme-light');
  const elB=document.getElementById('fBuilding'), elS=document.getElementById('fSettle'),
        elKw=document.getElementById('fKw'), tbody=document.getElementById('tblBody');
  if (!elB || !elS || !elKw || !tbody) return;
  let filtered = ALL_RESIDENTS.slice();
  function esc(s){{return String(s??'').replace(/[&<>"]/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}}[c]));}}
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
    tbody.innerHTML = filtered.length ? filtered.map(r=>`<tr><td>${{r.index}}</td><td><strong>${{esc(r.enterprise)}}</strong></td><td>${{esc(r.building_name)}}</td><td><span class="badge ${{r.settle_class==='实际办公入驻'?'badge-real':''}}">${{esc(r.settle_class)}}</span></td><td>${{esc(r.industry)}}</td><td>${{esc(r.office_address)}}</td><td>${{esc(r.reg_address)}}</td></tr>`).join('') : "<tr><td colspan='7'>无匹配筛选条件的驻楼企业</td></tr>";
  }}
  [elB,elS,elKw].forEach(el=>el.addEventListener('input',render));
  const btnReset = document.getElementById('btnReset');
  if (btnReset) btnReset.onclick=()=>{{elB.value='';elS.value='';elKw.value='';render();}};
  const btnCsv = document.getElementById('btnCsv');
  if (btnCsv) btnCsv.onclick=()=>{{
    const head=['序号','企业名称','所在楼宇','楼宇ID','入驻分类','所属行业','入驻地址','注册地址','拜访状态'];
    const lines=[head.join(',')].concat(filtered.map(r=>[r.index,r.enterprise,r.building_name,r.building_id,r.settle_class,r.industry,r.office_address,r.reg_address,r.visit_status].map(v=>'"'+String(v??'').replace(/"/g,'""')+'"').join(',')));
    const blob=new Blob(['\\uFEFF'+lines.join('\\n')],{{type:'text/csv;charset=utf-8;'}});
    const a=document.createElement('a'); a.href=URL.createObjectURL(blob); a.download='写字楼扫楼企业筛选名录.csv'; a.click();
  }};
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
      frame.setAttribute('data-chart-state','interactive');
      var st=frame.querySelector('.chart-status');
      if(st) st.textContent='交互视图已就绪';
    }}catch(e){{}}
  }});
}})();
</script>
</body>
</html>"""
    return embed_static_charts(html_doc, vendor_path)
