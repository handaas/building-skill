#!/usr/bin/env python3
"""Bespoke V2 multi-format deliverables for building-skill dedicated scenarios (`--mode footprint`).

Generates all synchronized V2 outputs (100% self-contained inside building-skill):
  1. Flagship Dual-Mode HTML (Interactive Board + 4 Offline ECharts SVGs + Offline China Map SVG + @media print A4)
  2. Multi-Sheet Excel Workbook (.xlsx)
  3. Editable Word Report (.docx) with full-bleed cover & 2x Retina figures
  4. Executive IM Markdown Brief (.md)
"""
from __future__ import annotations

import html as _html
import io
import json
import pathlib
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import docx
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from building_scenarios import get_scenario_meta, norm_province_short
from risk_time_split import render_risk_dual_track_html
from static_charts import embed_static_charts
from v2_visual_kit import (
    V2_ENHANCE_CSS,
    highlight_conclusion_html,
    highlight_conclusion_markdown,
    sanitize_scope_copy,
)

# --------------------------------------------------------------------------- #
# Glossary & Styling Constants
# --------------------------------------------------------------------------- #

_FOOTPRINT_GLOSSARY: List[Tuple[str, str]] = [
    ("全国异地办公活跃省市", "基于公开多源办公活动轨迹识别的企业跨省市活跃落点（省、市、区县三级），可捕捉工商注册地址之外的研发、销售、交付与分支网点。"),
    ("纯异地活跃新增城市", "出现在企业异地办公活跃城市清单中、但尚未出现在固定在册办公网点城市统计中的城市，常代表轻资产驻点、项目制交付或新拓区域市场。"),
    ("网点、子公司及中标", "该省同时有在册办公网点、在营对外投资子公司及中标或中标候选记录。"),
    ("招聘先导办公落点", "地址来源标注为「招聘信息」的实际办公地点，通常领先工商分支登记变更 6–12 个月反映新设研发、交付或区域销售团队扩张。"),
    ("近期及历史司法记录", "分别列示当前仍存续或近 12 个月新增的事项，以及更早或已结束的记录。"),
    ("对外投资注销过滤与精度保留", "构建区域子公司实体版图时自动剔除已注销/吊销主体，并严格保留接口原始持股比例精度，不进行四舍五入或推算合并。"),
]

_NAVY_HEX = "0F3A6E"
_SUB_HEX = "1E5A9C"
_ZEBRA_HEX = "F4F8FD"
_NOTE_HEX = "FFFBEB"
_ACCENT_HEX = "0284C7"
_INK_HEX = "0F172A"
_SLATE_HEX = "334155"
_MUTED_HEX = "64748B"
_RISK_HEX = "B91C1C"
_WARN_HEX = "B45309"
_UP_HEX = "047857"

_TONE_DOCX: Dict[str, Tuple[str, str]] = {
    "navy": (_NAVY_HEX, "E8F1FA"),
    "accent": (_ACCENT_HEX, "E8F1FA"),
    "warn": (_WARN_HEX, "FEF3C7"),
    "risk": (_RISK_HEX, "FEE2E2"),
    "ok": (_UP_HEX, "ECFDF5"),
}


def _esc(val: Any) -> str:
    return _html.escape(str(val if val is not None else "-"), quote=True)


def _clean_text(val: Any, default: str = "-") -> str:
    if val in (None, "", [], {}):
        return default
    if isinstance(val, (list, tuple)):
        txt = "、".join(str(x).strip() for x in val if x not in (None, "", [], {}))
    else:
        txt = str(val)
    txt = sanitize_scope_copy(txt)
    txt = txt.replace("直接导出配套 Excel 走访名录与 CSV", "参考走访名单")
    txt = txt.replace("导出配套 CSV/Excel 走访名录", "参考走访名单")
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt or default


# --------------------------------------------------------------------------- #
# Offline 30-Province China Expansion Synergy Map SVG (Zero External CDN)
# --------------------------------------------------------------------------- #

def _project_lon_lat(lon: float, lat: float) -> Tuple[float, float]:
    x = (lon - 73.0) / (136.0 - 73.0) * 620.0 + 20.0
    y = 450.0 - (lat - 17.5) / (54.0 - 17.5) * 420.0
    return round(x, 1), round(y, 1)


def _render_footprint_china_map_svg(model: Mapping[str, Any]) -> str:
    geo_path = pathlib.Path(__file__).resolve().parents[1] / "assets" / "china-geo.json"
    if not geo_path.is_file():
        return ""
    geo_data = json.loads(geo_path.read_text(encoding="utf-8"))
    features = ((geo_data.get("china") or {}).get("features")) or []

    prov_by_key = {str(r.get("province") or ""): r for r in (model.get("province_matrix") or [])}
    max_off = max((int(r.get("office_stats_count") or 0) for r in prov_by_key.values()), default=1) or 1

    tier_style = {
        "网点、子公司及中标": ("rgba(14,165,233,0.52)", "#0369a1", "#0284c7"),
        "办公及中标记录": ("rgba(22,163,74,0.36)", "#15803d", "#16a34a"),
        "有网点或子公司": ("rgba(245,158,11,0.38)", "#b45309", "#d97706"),
        "其他办公或标讯记录": ("rgba(148,163,184,0.34)", "#475569", "#64748b"),
    }

    mapped: dict[str, int] = {}
    paths_svg: List[str] = []
    markers_svg: List[str] = []

    for feat in features:
        props = feat.get("properties") or {}
        pname = str(props.get("name") or "")
        pk = norm_province_short(pname)
        info = prov_by_key.get(pk)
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
        if info and info.get("office_stats_count") is not None:
            mapped[pk] = int(info["office_stats_count"])

        if info:
            tier = str(info.get("synergy_tier") or "其他办公或标讯记录")
            fill, stroke, dot = tier_style.get(tier, ("rgba(148,163,184,0.30)", "#475569", "#64748b"))
            tip = (
                f"{pname}（{tier}）：在册网点 {info.get('office_stats_count', 0)} 处、"
                f"异地活跃 {info.get('offsite_cities_count', 0)} 城、在营子公司 {info.get('active_sub_count', 0)} 家、"
                f"标讯中标/候选 {info.get('bidding_wins', 0)} 条"
            )
        else:
            fill, stroke, dot = "#e2e8f0", "#cbd5e1", "#94a3b8"
            tip = f"{pname}：未检出公开办公或异地活跃记录"

        paths_svg.append(
            f'<path d="{"".join(d_parts)}" fill="{fill}" stroke="{stroke}" stroke-width="0.9">'
            f'<title>{_esc(tip)}</title></path>'
        )

        cp = props.get("cp")
        if info and isinstance(cp, (list, tuple)) and len(cp) >= 2:
            cx, cy = _project_lon_lat(float(cp[0]), float(cp[1]))
            ocnt = int(info.get("office_stats_count") or 0)
            r = round(4.0 + (ocnt / max_off) * 7.5, 1) if ocnt > 0 else 3.5
            lbl = f"{pk} {ocnt}" if ocnt > 0 else f"{pk}"
            markers_svg.append(
                f'<circle cx="{cx}" cy="{cy}" r="{r + 2.5}" fill="{dot}" fill-opacity="0.22"/>'
                f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{dot}" stroke="#ffffff" stroke-width="1.2">'
                f'<title>{_esc(tip)}</title></circle>'
                f'<text x="{cx}" y="{cy - r - 2.5}" text-anchor="middle" font-size="9.2" font-weight="700" '
                f'fill="#0f172a" stroke="#ffffff" stroke-width="2.2" paint-order="stroke">{_esc(lbl)}</text>'
            )

    legend_svg = (
        '<g transform="translate(14,12)">'
        '<rect x="0" y="0" width="632" height="26" rx="6" fill="rgba(255,255,255,0.92)" stroke="#cbd5e1" stroke-width="0.9"/>'
        '<circle cx="16" cy="13" r="4.5" fill="#0284c7"/><text x="26" y="16.5" font-size="10" fill="#0f172a" font-weight="700">网点、子公司及中标</text>'
        '<circle cx="204" cy="13" r="4.5" fill="#16a34a"/><text x="214" y="16.5" font-size="10" fill="#0f172a" font-weight="700">办公及中标记录</text>'
        '<circle cx="322" cy="13" r="4.5" fill="#d97706"/><text x="332" y="16.5" font-size="10" fill="#0f172a" font-weight="700">有网点或子公司</text>'
        '<circle cx="436" cy="13" r="4.5" fill="#64748b"/><text x="446" y="16.5" font-size="10" fill="#0f172a" font-weight="700">其他办公或标讯</text>'
        '<rect x="546" y="8" width="10" height="10" rx="2" fill="#e2e8f0" stroke="#cbd5e1"/><text x="560" y="16.5" font-size="10" fill="#64748b">未检出</text>'
        '</g>'
    )
    svg = (
        '<svg viewBox="0 0 660 470" width="100%" height="380" xmlns="http://www.w3.org/2000/svg" '
        'style="background:linear-gradient(180deg,#f8fbff,#eef5fc);border-radius:10px;border:1px solid #dbe5f0;">'
        + "".join(paths_svg)
        + "".join(markers_svg)
        + legend_svg
        + '<text x="16" y="456" font-size="10" fill="#475569">注：气泡半径与数字对应各省全量在册固定办公网点数；着色区分四类跨省记录类型（离线矢量底图）。</text>'
        + "</svg>"
    )
    from chart_evidence import describe_reading, interpret
    observation = "".join(interpret({"type": "bar", "names": list(mapped), "values": list(mapped.values()), "unit": "处"}))
    reading = "图示在册办公网点中，" + observation if observation else "暂无可比较的省级在册办公网点数量。"
    return describe_reading(svg, reading + "色块同时区分办公、实体和招采活动。")


# --------------------------------------------------------------------------- #
# 1. Flagship Dual-Mode HTML Renderer (`--mode footprint`)
# --------------------------------------------------------------------------- #

_INTERACTIVE_JS = r"""
function filterTableRows(inputId, bodyId, selId, selCol){
  var q = (document.getElementById(inputId) ? document.getElementById(inputId).value : '').trim().toLowerCase();
  var sv = (selId && document.getElementById(selId)) ? document.getElementById(selId).value : '';
  var tbody = document.getElementById(bodyId);
  if(!tbody) return;
  var filtering = !!(q || sv);
  var shown = 0;
  tbody.querySelectorAll('tr').forEach(function(tr){
    var okQ = !q || tr.textContent.toLowerCase().indexOf(q) >= 0;
    var okS = true;
    if(sv && typeof selCol === 'number'){
      var td = tr.children[selCol];
      okS = td ? td.textContent.trim().indexOf(sv) >= 0 : false;
    }
    var okFold = filtering || tr.getAttribute('data-expanded') === '1' || !tr.classList.contains('row-extra');
    var vis = okQ && okS && okFold;
    tr.style.display = vis ? 'table-row' : 'none';
    if(vis) shown++;
  });
  var pill = document.getElementById(bodyId + '_cnt');
  if(pill) pill.textContent = '当前显示 ' + shown + ' 条';
}

function toggleFoldRows(bodyId, btn){
  var tbody = document.getElementById(bodyId);
  if(!tbody) return;
  var nextOpen = btn.getAttribute('data-open') !== '1';
  btn.setAttribute('data-open', nextOpen ? '1' : '0');
  tbody.querySelectorAll('tr.row-extra').forEach(function(tr){
    tr.setAttribute('data-expanded', nextOpen ? '1' : '0');
    tr.style.display = nextOpen ? 'table-row' : 'none';
  });
  var tot = btn.getAttribute('data-total') || '';
  var lim = btn.getAttribute('data-limit') || '20';
  btn.textContent = nextOpen ? ('收起至前 ' + lim + ' 条') : ('展开全部 ' + tot + ' 条');
  var vis = 0;
  tbody.querySelectorAll('tr').forEach(function(tr){
    if(window.getComputedStyle(tr).display !== 'none') vis++;
  });
  var pill = document.getElementById(bodyId + '_cnt');
  if(pill) pill.textContent = '当前显示 ' + vis + ' 条';
}

function exportTableCsv(tableId, filename){
  var tbl = document.getElementById(tableId);
  if(!tbl) return;
  var rows = [];
  tbl.querySelectorAll('tr').forEach(function(tr){
    if(tr.style.display === 'none' && !tr.classList.contains('row-extra')) return;
    var cols = [];
    tr.querySelectorAll('th,td').forEach(function(cell){
      var t = (cell.textContent || '').replace(/\s+/g, ' ').trim().replace(/"/g, '""');
      cols.push('"' + t + '"');
    });
    if(cols.length) rows.push(cols.join(','));
  });
  var blob = new Blob(['\uFEFF' + rows.join('\n')], {type: 'text/csv;charset=utf-8;'});
  var a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  setTimeout(function(){ URL.revokeObjectURL(a.href); a.remove(); }, 300);
}

(function(){
  if(typeof echarts === 'undefined' || typeof handaasChartOption !== 'function') return;
  var charts = [];
  document.querySelectorAll('.chart-frame').forEach(function(frame){
    var c = frame.querySelector('.chart-canvas');
    if(!c) return;
    try{
      var spec = JSON.parse(c.getAttribute('data-spec') || 'null');
      var opt = handaasChartOption(spec);
      if(!opt) return;
      var inst = echarts.init(c);
      inst.setOption(opt);
      frame.setAttribute('data-chart-state', 'ready');
      charts.push(inst);
    }catch(e){}
  });
  if(charts.length){
    window.addEventListener('resize', function(){
      charts.forEach(function(ch){ try{ ch.resize(); }catch(e){} });
    });
  }
})();
"""


def _sec_head_html(num: str, title: str, sub: str = "", badge: str = "") -> str:
    b_html = f'<span class="v2-badge">{_esc(badge)}</span>' if badge else ""
    s_html = f'<p class="bv-sec-sub">{_esc(sanitize_scope_copy(sub))}</p>' if sub else ""
    return (
        '<div class="bv-sec-head"><div>'
        f'<div class="bv-sec-title-row"><span class="bv-sec-num">{_esc(num)}</span><h2 class="bv-sec-h2">{_esc(title)}</h2></div>'
        f'{s_html}</div>{b_html}</div>'
    )


def _chart_card_html(title: str, subtitle: str, spec: Mapping[str, Any]) -> str:
    spec_json = _html.escape(json.dumps(spec, ensure_ascii=False), quote=True)
    sub = f'<div class="chart-sub">{_esc(subtitle)}</div>' if subtitle else ""
    return (
        '<div class="chart-card">'
        f'<div class="panel-title"><span>{_esc(title)}</span><span class="badge">离线矢量图</span></div>'
        f'{sub}'
        f'<div class="chart-canvas" data-chart="{_esc(spec.get("type", "bar"))}" data-spec="{spec_json}"></div>'
        '</div>'
    )


def render_footprint_cockpit_html(payload: Mapping[str, Any]) -> str:
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    m = core.get("footprint_expansion") or {}
    ent = str(m.get("enterprise") or (payload.get("subject") or {}).get("enterprise") or "目标企业")
    gen_date = str(ds.get("generated_at") or "")[:10] or "-"
    is_dry = bool(ds.get("dry_run"))
    kpis = m.get("kpis") or {}
    off = m.get("offsite_footprint") or {}
    cf = m.get("caliber_formal") or {}
    hyg = m.get("data_hygiene") or {}
    dual = payload.get("risk_dual_track") or m.get("risk_dual_track") or {}
    charts = m.get("charts") or {}

    provs = list(m.get("province_matrix") or [])
    cities = list(m.get("city_leaderboard") or [])
    offices = list(m.get("office_ledger") or [])
    subs = list(m.get("subsidiary_ledger") or [])
    bids = list(m.get("bidding_ledger") or [])
    net_extra = list(off.get("net_offsite_only_cities") or [])

    sec_n = 0

    def _next_sec(title: str, sub: str = "", badge: str = "") -> str:
        nonlocal sec_n
        sec_n += 1
        return _sec_head_html(f"{sec_n:02d}", title, sub, badge)

    blocks: List[str] = []

    # Top Executive Strip (v2-exec marker keeps enhance_flagship_html idempotent)
    ec_parts = []
    for c in (m.get("executive_highlights") or [])[:4]:
        tone = str(c.get("tone") or "navy")
        t_cls = f" tone-{tone}" if tone in ("accent", "warn", "ok", "risk") else ""
        ec_parts.append(
            f'<article class="exec-card{t_cls}">'
            f'<div class="exec-head"><span class="exec-tag">{_esc(c.get("tag", "主要发现"))}</span>'
            f'<strong class="exec-title">{_esc(c.get("title", ""))}</strong></div>'
            f'<div class="exec-body">{highlight_conclusion_html(c.get("body", ""))}</div>'
            '</article>'
        )
    blocks.append(
        '<section class="exec-strip" id="v2-exec">'
        '<div class="exec-strip-head">'
        '<span class="exec-strip-pill">主要发现</span>'
        f'<span class="exec-strip-meta">数据生成日期：{_esc(gen_date)} ｜ 全国跨省扩张五维交叉核验</span>'
        '</div>'
        f'<div class="exec-grid">{"".join(ec_parts)}</div>'
        '</section>'
    )

    # 01 Caliber Bento (Zero empty attention box!)
    attn_pts = [p for p in (cf.get("attention_points") or []) if str(p or "").strip()]
    attn_cards = "".join(
        f'<div class="bv-attn-item"><span class="bv-attn-num">{i:02d}</span><span>{highlight_conclusion_html(pt)}</span></div>'
        for i, pt in enumerate(attn_pts, start=1)
    )
    attn_html = (
        f'<div class="bv-cal-attn"><div class="bv-cal-k">需要注意的点</div><div class="bv-attn-grid">{attn_cards}</div></div>'
        if attn_cards else ""
    )
    blocks.append(
        '<section class="v2-sec" id="sec-caliber">'
        + _next_sec("口径与边界", "明确全国异地办公统计、多页明细样本、对外投资与标讯交叉边界及空项客观披露", "数据范围 · 参考依据 · 注意事项")
        + '<div class="bv-bento-caliber"><div class="bv-cal-top">'
        + f'<div class="bv-cal-box"><div class="bv-cal-k">数据范围</div><div class="bv-cal-v">{highlight_conclusion_html(cf.get("data_scope"))}</div></div>'
        + f'<div class="bv-cal-box ref"><div class="bv-cal-k">参考依据</div><div class="bv-cal-v">{highlight_conclusion_html(cf.get("reference_basis"))}</div></div>'
        + f'</div>{attn_html}</div></section>'
    )

    # 02 Data Issues & Hygiene
    funnel_html = (
        '<div class="bv-funnel">'
        f'<div class="bv-fcard"><div class="bv-flbl">原始核查记录</div><div class="bv-fval">{int(hyg.get("raw_records") or 0)} 条</div></div>'
        f'<div class="bv-fcard ok"><div class="bv-flbl">清洗有效可用</div><div class="bv-fval">{int(hyg.get("clean_records") or 0)} 条</div></div>'
        f'<div class="bv-fcard info"><div class="bv-flbl">去重归并拦截</div><div class="bv-fval">{int(hyg.get("dedup_removed") or 0)} 条</div></div>'
        f'<div class="bv-fcard warn"><div class="bv-flbl">注销过滤/壳标注</div><div class="bv-fval">{int(hyg.get("anomaly_count") or 0)} 处</div></div>'
        '</div>'
    )
    issue_cards = "".join(
        '<article class="bv-issue-card">'
        f'<div class="bv-issue-head"><span class="bv-issue-title">{_esc(fa.get("问题类型"))}</span><span class="bv-issue-badge">已核查处理</span></div>'
        f'<div class="bv-issue-find"><strong>发现情况：</strong>{highlight_conclusion_html(fa.get("发现情况"))}</div>'
        f'<div class="bv-issue-fix"><strong>处理方式：</strong>{highlight_conclusion_html(fa.get("处理方式"))}</div>'
        '</article>'
        for fa in (hyg.get("findings_and_actions") or [])
    )
    blocks.append(
        '<section class="v2-sec" id="sec-hygiene">'
        + _next_sec("数据问题发现以及处理方式", str(hyg.get("summary_text") or ""), "透明披露 · 自动净化")
        + funnel_html
        + f'<div class="bv-issue-grid">{issue_cards}</div></section>'
    )

    # 03 Risk Time Split Dual-Track (Current vs Historical)
    dual_html = render_risk_dual_track_html(dual)
    if dual_html:
        blocks.append(
            '<section class="v2-sec" id="v2-risk-dual">'
            + _next_sec("当前及历史司法记录", "分列当前存续、近12个月新增和历史司法记录", "近期及历史记录")
            + dual_html
            + '</section>'
        )

    # 04 KPI Strip + China 30-Province Map + 4 Offline ECharts SVGs
    kpi_html = (
        '<div class="kpi-grid">'
        f'<div class="kpi"><div class="label">异地办公活跃覆盖</div><div class="val">{kpis.get("active_province_count", 0)} 省 / {kpis.get("active_city_count", 0)} 城</div><div class="hint">下沉 {kpis.get("active_district_count", 0)} 区县 · {_esc(off.get("reg_activity_note", "-"))}</div></div>'
        f'<div class="kpi"><div class="label">全国在册固定办公网点</div><div class="val">{kpis.get("stats_total_offices", 0)} 处</div><div class="hint">分布 {kpis.get("stats_city_count", 0)} 城 · CR3 约 {kpis.get("cr3_city_pct", 0):.1f}%（{_esc(kpis.get("top3_cities_display", "-"))}）</div></div>'
        f'<div class="kpi"><div class="label">纯异地活跃新增城市</div><div class="val">+{kpis.get("net_offsite_only_cities_count", 0)} 城</div><div class="hint">超出在册办公网点清单的轻资产/项目驻点城市</div></div>'
        f'<div class="kpi"><div class="label">有网点、子公司和中标记录的省份</div><div class="val">{kpis.get("tri_track_province_count", 0)} 省</div><div class="hint">同时有固定办公网点、在营子公司及中标或中标候选记录</div></div>'
        f'<div class="kpi"><div class="label">在营对外投资子公司</div><div class="val">{kpis.get("active_subsidiary_count", 0)} 家</div><div class="hint">全资运营 {kpis.get("wholly_operating_count", 0)} 家 · 已剔除注销 {kpis.get("inactive_subsidiary_filtered", 0)} 家</div></div>'
        f'<div class="kpi"><div class="label">多页标讯样本 / 中标候选</div><div class="val">{kpis.get("bidding_sample_count", 0)} / {kpis.get("bidding_win_count", 0)} 条</div><div class="hint">上游总量 {kpis.get("bidding_upstream_total", 0)} 条 · 披露额 {_esc(kpis.get("bidding_disclosed_amount", "-"))}</div></div>'
        '</div>'
    )
    china_map_svg = _render_footprint_china_map_svg(m)
    map_block = (
        '<div class="map-panel" style="margin-top:14px;">'
        f'<div class="panel-title"><span>全国办公网点、子公司及中标记录分布</span>'
        f'<span class="badge">{_esc(off.get("layout_pattern", "全国多省布局"))}</span></div>'
        f'{china_map_svg}'
        '</div>'
        if china_map_svg else ""
    )
    c4 = charts.get("chart4") or {}
    charts_html = (
        '<div class="chart-grid" style="margin-top:14px;">'
        + _chart_card_html("全国办公网点核心城市分布 TOP 15", "基于全量城市办公地址统计（单位：处）", charts.get("top_cities_bar") or {})
        + _chart_card_html("前12个省份的办公网点、子公司及中标", "对照全量办公网点、近期标讯中标/候选与在营子公司数", charts.get("province_synergy_bar") or {})
        + _chart_card_html("各省办公地点和中标记录类型", "按网点、实体与商机覆盖度将各省分为四级", charts.get("synergy_tier_donut") or {})
        + _chart_card_html(str(c4.get("title") or "风险时效分层对照"), str(c4.get("subtitle") or ""), c4.get("spec") or {})
        + '</div>'
    )
    blocks.append(
        '<section class="v2-sec" id="sec-overview">'
        + _next_sec("全国办公地点与省级分布", "查看办公网点数量、主要城市及各省子公司和中标记录", "办公地点分布")
        + kpi_html
        + map_block
        + charts_html
        + '</section>'
    )

    # 05 Cross-Province Synergy Matrix (only rendered when populated — 0 empty tbody!)
    if provs:
        tier_pill_cls = {
            "网点、子公司及中标": "pill-ok",
            "办公及中标记录": "badge",
            "有网点或子公司": "pill-warn",
            "其他办公或标讯记录": "pill-muted",
        }
        p_rows_html = "".join(
            f'<tr><td><strong>{_esc(r["province"])}</strong></td>'
            f'<td><span class="{tier_pill_cls.get(r["synergy_tier"], "badge")}">{_esc(r["synergy_tier"])}</span></td>'
            f'<td class="num-col">{r["office_stats_count"]}</td>'
            f'<td class="num-col">{r["offsite_cities_count"]} 城</td>'
            f'<td class="num-col">{r["active_sub_count"]} 家<div class="sub-mini">全资运营 {r["wholly_sub_count"]}</div></td>'
            f'<td class="num-col">{r["bidding_wins"]} / {r["bidding_total"]}</td>'
            f'<td class="num-col">{r["recruiting_leads_count"]}</td>'
            f'<td>{_esc(r["top_cities_display"])}</td>'
            f'<td>{_esc(r["top_subsidiaries"])}</td></tr>'
            for r in provs
        )
        tier_opts = "".join(
            f'<option value="{_esc(t)}">仅看 {_esc(t)}</option>'
            for t in ("网点、子公司及中标", "办公及中标记录", "有网点或子公司", "其他办公或标讯记录")
        )
        blocks.append(
            '<section class="v2-sec" id="sec-provinces">'
            + _next_sec("各省办公地点、子公司及中标", "按省分列异地办公城市、固定办公网点、在营子公司及中标记录", f"覆盖 {len(provs)} 省")
            + '<div class="card-head-row"><div></div>'
            + f'<button class="btn-mini" onclick="exportTableCsv(\'provTable\',\'省级办公及中标记录_{_esc(ent)}.csv\')">导出 CSV</button></div>'
            + '<div class="filter-bar">'
            + '<input id="provFilter" type="search" placeholder="筛选省份、代表城市或子公司名称..." oninput="filterTableRows(\'provFilter\',\'provBody\',\'provTierSel\',1)">'
            + f'<select id="provTierSel" onchange="filterTableRows(\'provFilter\',\'provBody\',\'provTierSel\',1)"><option value="">全部记录类型</option>{tier_opts}</select>'
            + f'<span class="cnt-pill" id="provBody_cnt">当前显示 {len(provs)} 条</span></div>'
            + '<table id="provTable"><thead><tr><th>省份</th><th>记录类型</th><th>全量网点数</th><th>异地活跃城</th><th>在营子公司</th><th>中标/标讯样本</th><th>招聘先导点</th><th>主力分布城市</th><th>代表区域实体</th></tr></thead>'
            + f'<tbody id="provBody">{p_rows_html}</tbody></table></section>'
        )

    # 06 City Leaderboard & Net-Extra Offsite Active Cities
    if cities:
        c_lim = 20
        c_tr_parts = []
        for idx, c in enumerate(cities):
            ec = ' class="row-extra"' if idx >= c_lim else ""
            tag_cls = "pill-ok" if c["city_tag"] == "固定网点+异地活跃" else ("pill-warn" if c["city_tag"] == "纯异地活跃新增城" else "badge")
            c_tr_parts.append(
                f'<tr{ec}><td class="num-col">{idx + 1}</td>'
                f'<td><strong>{_esc(c["city"])}</strong></td>'
                f'<td>{_esc(c["province"])}</td>'
                f'<td><span class="{tag_cls}">{_esc(c["city_tag"])}</span></td>'
                f'<td class="num-col">{c["office_count"]}</td>'
                f'<td class="num-col">{c["active_sub_count"]}</td>'
                f'<td class="num-col">{c["bidding_count"]}</td></tr>'
            )
        extra_banner = (
            '<div class="extra-strip"><strong>纯异地活跃新增城市（'
            + str(len(net_extra))
            + ' 城 · 超出固定办公网点名录）：</strong>'
            + "".join(f'<span class="badge" style="margin:2px 4px 2px 0;">{_esc(x)}</span>' for x in net_extra[:24])
            + (f' <span style="font-size:11px;color:var(--muted);">等共 {len(net_extra)} 城</span>' if len(net_extra) > 24 else "")
            + '</div>'
            if net_extra else ""
        )
        c_btn = (
            f'<button class="btn-mini" data-open="0" data-total="{len(cities)}" data-limit="{c_lim}" '
            f'onclick="toggleFoldRows(\'cityBody\',this)">展开全部 {len(cities)} 条</button>'
            if len(cities) > c_lim else ""
        )
        blocks.append(
            '<section class="v2-sec" id="sec-cities">'
            + _next_sec("全国城市网点排行与纯异地活跃新增城", "融合全量在册办公城市统计与异地办公活跃清单，识别轻资产驻点与扩张前哨城市", f"共 {len(cities)} 城")
            + extra_banner
            + '<div class="card-head-row"><div></div>'
            + f'<div style="display:flex;gap:6px;">{c_btn}<button class="btn-mini" onclick="exportTableCsv(\'cityTable\',\'全国城市网点排行_{_esc(ent)}.csv\')">导出 CSV</button></div></div>'
            + '<div class="filter-bar">'
            + '<input id="cityFilter" type="search" placeholder="筛选城市或省份..." oninput="filterTableRows(\'cityFilter\',\'cityBody\',\'cityTagSel\',3)">'
            + '<select id="cityTagSel" onchange="filterTableRows(\'cityFilter\',\'cityBody\',\'cityTagSel\',3)"><option value="">全部城市标签</option>'
            + '<option value="固定网点+异地活跃">固定网点+异地活跃</option><option value="纯异地活跃新增城">纯异地活跃新增城</option><option value="固定在册网点">固定在册网点</option></select>'
            + f'<span class="cnt-pill" id="cityBody_cnt">当前显示 {min(len(cities), c_lim)} 条</span></div>'
            + '<table id="cityTable"><thead><tr><th>#</th><th>城市</th><th>所属省份</th><th>覆盖属性</th><th>在册办公网点</th><th>在营子公司</th><th>标讯样本命中</th></tr></thead>'
            + f'<tbody id="cityBody">{"".join(c_tr_parts)}</tbody></table></section>'
        )

    # 07 Regional Active Subsidiaries Cross-Check
    if subs:
        s_lim = 15
        s_tr_parts = []
        for idx, s in enumerate(subs):
            ec = ' class="row-extra"' if idx >= s_lim else ""
            r_cls = "pill-ok" if s["relation_tier"] == "全资运营子公司" else ("pill-warn" if s["is_shell"] else "badge")
            s_tr_parts.append(
                f'<tr{ec}><td><strong>{_esc(s["name"])}</strong><div class="sub-mini">法定代表人：{_esc(s["legal_rep"])} ｜ 成立：{_esc(s["found_date"])}</div></td>'
                f'<td><span class="{r_cls}">{_esc(s["relation_tier"])}</span></td>'
                f'<td class="num-col">{_esc(s["ratio_display"])}</td>'
                f'<td class="num-col">{_esc(s["reg_capital"])}</td>'
                f'<td>{_esc(s["province"])} · {_esc(s["city"])}</td>'
                f'<td>{_esc(s["address"])}</td></tr>'
            )
        s_btn = (
            f'<button class="btn-mini" data-open="0" data-total="{len(subs)}" data-limit="{s_lim}" '
            f'onclick="toggleFoldRows(\'subBody\',this)">展开全部 {len(subs)} 条</button>'
            if len(subs) > s_lim else ""
        )
        blocks.append(
            '<section class="v2-sec" id="sec-subs">'
            + _next_sec("对外投资区域子公司落地核验", f"已自动过滤 {kpis.get('inactive_subsidiary_filtered', 0)} 家注销主体，严格保留原始持股比例精度", f"在营 {len(subs)} 家")
            + '<div class="card-head-row"><div></div>'
            + f'<div style="display:flex;gap:6px;">{s_btn}<button class="btn-mini" onclick="exportTableCsv(\'subTable\',\'区域子公司落地_{_esc(ent)}.csv\')">导出 CSV</button></div></div>'
            + '<div class="filter-bar">'
            + '<input id="subFilter" type="search" placeholder="筛选子公司名称、省份、城市或注册地址..." oninput="filterTableRows(\'subFilter\',\'subBody\',\'subTierSel\',1)">'
            + '<select id="subTierSel" onchange="filterTableRows(\'subFilter\',\'subBody\',\'subTierSel\',1)"><option value="">全部实体类型</option>'
            + '<option value="全资运营子公司">全资运营子公司</option><option value="控股子公司">控股子公司</option><option value="参股关联实体">参股关联实体</option><option value="全资投资/控股壳">全资投资/控股壳</option></select>'
            + f'<span class="cnt-pill" id="subBody_cnt">当前显示 {min(len(subs), s_lim)} 条</span></div>'
            + '<table id="subTable"><thead><tr><th>对外投资企业名称</th><th>实体分类</th><th>持股比例</th><th>注册资本</th><th>所在省市</th><th>登记/办公地址</th></tr></thead>'
            + f'<tbody id="subBody">{"".join(s_tr_parts)}</tbody></table></section>'
        )

    # 08 Multi-Page Office Address Details & Recruiting Leads
    if offices:
        o_lim = 20
        o_tr_parts = []
        for idx, o in enumerate(offices):
            ec = ' class="row-extra"' if idx >= o_lim else ""
            src_cls = "pill-warn" if o["is_recruiting_lead"] else "badge"
            set_cls = "pill-ok" if o["settle_class"] == "实际办公入驻" else "pill-muted"
            o_tr_parts.append(
                f'<tr{ec}><td class="num-col">{o["index"]}</td>'
                f'<td>{_esc(o["province"])} · {_esc(o["city"])}<div class="sub-mini">{_esc(o["district"])}</div></td>'
                f'<td><strong>{_esc(o["building_name"])}</strong><div class="sub-mini">{_esc(o["address"])}</div></td>'
                f'<td><span class="{set_cls}">{_esc(o["settle_class"])}</span></td>'
                f'<td><span class="{src_cls}">{_esc(o["source_type"])}</span></td>'
                f'<td><code>{_esc(o["building_id"])}</code></td></tr>'
            )
        o_btn = (
            f'<button class="btn-mini" data-open="0" data-total="{len(offices)}" data-limit="{o_lim}" '
            f'onclick="toggleFoldRows(\'offBody\',this)">展开全部 {len(offices)} 条</button>'
            if len(offices) > o_lim else ""
        )
        blocks.append(
            '<section class="v2-sec" id="sec-offices">'
            + _next_sec("多页办公地址明细与招聘先导扩张落点", f"多页采得 {len(offices)}/{kpis.get('detail_upstream_total', len(offices))} 条明细，其中招聘先导新落点 {kpis.get('recruiting_leads_count', 0)} 处", f"共 {len(offices)} 条")
            + '<div class="card-head-row"><div></div>'
            + f'<div style="display:flex;gap:6px;">{o_btn}<button class="btn-mini" onclick="exportTableCsv(\'offTable\',\'多页办公地址明细_{_esc(ent)}.csv\')">导出 CSV</button></div></div>'
            + '<div class="filter-bar">'
            + '<input id="offFilter" type="search" placeholder="筛选楼宇名称、城市、区县或详细地址..." oninput="filterTableRows(\'offFilter\',\'offBody\',\'offSrcSel\',4)">'
            + '<select id="offSrcSel" onchange="filterTableRows(\'offFilter\',\'offBody\',\'offSrcSel\',4)"><option value="">全部地址来源</option>'
            + '<option value="招聘信息">仅看招聘信息（扩张先导）</option><option value="办公地址">仅看办公地址</option><option value="工商登记">仅看工商登记</option></select>'
            + f'<span class="cnt-pill" id="offBody_cnt">当前显示 {min(len(offices), o_lim)} 条</span></div>'
            + '<table id="offTable"><thead><tr><th>#</th><th>省市与区县</th><th>所在楼宇与详细办公地址</th><th>入驻方式</th><th>地址来源</th><th>楼宇ID</th></tr></thead>'
            + f'<tbody id="offBody">{"".join(o_tr_parts)}</tbody></table></section>'
        )

    # 09 Regional Bidding Correlation Ledger
    if bids:
        b_lim = 20
        b_tr_parts = []
        for idx, b in enumerate(bids):
            ec = ' class="row-extra"' if idx >= b_lim else ""
            r_cls = "pill-ok" if b["role"] == "中标" else ("pill-warn" if b["role"] == "候选" else "badge")
            b_tr_parts.append(
                f'<tr{ec}><td style="white-space:nowrap;">{_esc(b["publish_date"])}</td>'
                f'<td><span class="{r_cls}">{_esc(b["role"])}</span></td>'
                f'<td>{_esc(b["province"])}<div class="sub-mini">{_esc(b["city"])}</div></td>'
                f'<td><strong>{_esc(b["title"])}</strong><div class="sub-mini">标的：{_esc(b["subject"])}</div></td>'
                f'<td>{_esc(b["buyer"])}</td>'
                f'<td class="num-col">{_esc(b["amount_display"])}</td></tr>'
            )
        b_btn = (
            f'<button class="btn-mini" data-open="0" data-total="{len(bids)}" data-limit="{b_lim}" '
            f'onclick="toggleFoldRows(\'bidBody\',this)">展开全部 {len(bids)} 条</button>'
            if len(bids) > b_lim else ""
        )
        blocks.append(
            '<section class="v2-sec" id="sec-bidding">'
            + _next_sec("区域商业招投标联动台账", f"多页采集 {kpis.get('bidding_sample_count', len(bids))}/{kpis.get('bidding_upstream_total', len(bids))} 条标讯，校验各省办公布局与商业中标转化", f"中标/候选 {kpis.get('bidding_win_count', 0)} 条")
            + '<div class="card-head-row"><div></div>'
            + f'<div style="display:flex;gap:6px;">{b_btn}<button class="btn-mini" onclick="exportTableCsv(\'bidTable\',\'区域标讯联动_{_esc(ent)}.csv\')">导出 CSV</button></div></div>'
            + '<div class="filter-bar">'
            + '<input id="bidFilter" type="search" placeholder="筛选项目标题、省份、采购方或标的..." oninput="filterTableRows(\'bidFilter\',\'bidBody\',\'bidRoleSel\',1)">'
            + '<select id="bidRoleSel" onchange="filterTableRows(\'bidFilter\',\'bidBody\',\'bidRoleSel\',1)"><option value="">全部角色</option>'
            + '<option value="中标">中标</option><option value="候选">候选</option><option value="招标">招标</option></select>'
            + f'<span class="cnt-pill" id="bidBody_cnt">当前显示 {min(len(bids), b_lim)} 条</span></div>'
            + '<table id="bidTable"><thead><tr><th>发布日期</th><th>角色</th><th>项目地区</th><th>公告标题与标的</th><th>采购甲方</th><th>披露金额</th></tr></thead>'
            + f'<tbody id="bidBody">{"".join(b_tr_parts)}</tbody></table></section>'
        )

    # 10 Glossary
    gloss_items = "".join(
        f'<div class="bv-gloss-item"><div class="bv-gloss-term">{_esc(t)}</div><div class="bv-gloss-def">{_esc(d)}</div></div>'
        for t, d in _FOOTPRINT_GLOSSARY
    )
    blocks.append(
        '<section class="v2-sec" id="sec-glossary">'
        + _sec_head_html("注释", "指标口径与专业术语注释", "便于大客户管理、选址规划与风控团队统一对齐指标定义", "术语注释")
        + f'<div class="bv-gloss-grid">{gloss_items}</div></section>'
        + f'<footer class="v2-print-footer">{_esc(ent)} · 全国异地办公与跨省扩张足迹分析 · 生成日期 {_esc(gen_date)}</footer>'
    )

    nav_links = [
        ("#v2-exec", "主要发现"),
        ("#sec-caliber", "口径与边界"),
        ("#sec-hygiene", "数据清洗"),
        ("#v2-risk-dual", "风险时效"),
        ("#sec-overview", "版图与图谱"),
        ("#sec-provinces", "省级记录"),
        ("#sec-cities", "城市排行"),
        ("#sec-subs", "区域子公司"),
        ("#sec-offices", "办公明细"),
        ("#sec-bidding", "区域标讯"),
        ("#sec-glossary", "术语注释"),
    ]
    nav_html = (
        '<nav class="v2-quicknav" aria-label="板块直达"><div class="v2-quicknav-in">'
        '<span style="font-size:11.5px;font-weight:700;color:var(--muted);">板块直达：</span>'
        + "".join(f'<a class="v2-qlink" href="{h}">{_esc(l)}</a>' for h, l in nav_links)
        + '</div></nav>'
    )

    vendor_path = pathlib.Path(__file__).resolve().parents[1] / "assets" / "vendor" / "echarts.min.js"
    vendor_js = vendor_path.read_text(encoding="utf-8") if vendor_path.exists() else ""

    html_doc = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(ent)} · 全国异地办公与跨省扩张看板</title>
<style>
:root {{
  --bg:#f4f7fb; --card:#ffffff; --ink:#0f172a; --muted:#64748b;
  --navy:#0f3a6e; --accent:#0284c7; --border:#dbe5f0; --badge:#e8f2fc; --badge-fg:#0b4f94;
}}
body.theme-dark {{
  --bg:#09111f; --card:#101c30; --ink:#e2e8f0; --muted:#94a3b8;
  --navy:#1d4ed8; --accent:#38bdf8; --border:#1e304d; --badge:#172b4d; --badge-fg:#93c5fd;
}}
*{{box-sizing:border-box;}}
html{{scroll-behavior:smooth;}}
body{{margin:0;font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei','Noto Sans CJK SC','Noto Sans SC','Source Han Sans SC','WenQuanYi Micro Hei',sans-serif;background:var(--bg);color:var(--ink);line-height:1.55;}}
.topbar{{background:linear-gradient(120deg,#082040,#0f4c81 62%,#0284c7);color:#fff;padding:20px 26px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:14px;}}
.topbar-title-row{{display:flex;align-items:center;gap:10px;flex-wrap:wrap;}}
.topbar h1{{margin:0;font-size:21px;letter-spacing:.2px;}}
.hero-pill{{background:rgba(255,255,255,.16);border:1px solid rgba(255,255,255,.32);color:#fff;padding:2px 10px;border-radius:999px;font-size:11px;font-weight:700;}}
.sub{{font-size:12px;opacity:.9;margin-top:5px;}}
.actions{{display:flex;gap:8px;flex-wrap:wrap;}}
.btn{{border:1px solid rgba(255,255,255,.35);background:rgba(255,255,255,.12);color:#fff;padding:7px 12px;border-radius:6px;cursor:pointer;font-size:12px;font-weight:600;}}
.btn:hover{{background:rgba(255,255,255,.24);}}
.btn-primary{{background:#ffffff;color:#0b2952;border-color:#ffffff;font-weight:700;}}
.btn-mini{{border:1px solid var(--border);background:var(--bg);color:var(--ink);padding:4px 10px;border-radius:6px;cursor:pointer;font-size:12px;font-weight:600;}}
.btn-mini:hover{{background:var(--navy);color:#fff;border-color:var(--navy);}}
.wrap{{max-width:1380px;margin:0 auto;padding:18px 20px 44px;display:flex;flex-direction:column;gap:16px;}}
.kpi-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(205px,1fr));gap:12px;}}
.kpi{{background:var(--bg);border:1px solid var(--border);border-top:3px solid var(--navy);border-radius:10px;padding:12px 14px;}}
.kpi .label{{font-size:12px;color:var(--muted);font-weight:600;}}
.kpi .val{{font-size:20px;font-weight:800;color:var(--navy);margin:4px 0;font-variant-numeric:tabular-nums;}}
body.theme-dark .kpi .val{{color:var(--accent);}}
.kpi .hint{{font-size:11.5px;color:var(--muted);line-height:1.45;}}
.map-panel,.chart-card{{background:var(--bg);border:1px solid var(--border);border-radius:10px;padding:14px 16px;}}
.chart-grid{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;}}
@media (max-width:920px){{.chart-grid{{grid-template-columns:1fr;}}}}
.panel-title{{font-weight:700;color:var(--navy);font-size:14px;margin-bottom:8px;border-bottom:1.5px solid var(--border);padding-bottom:6px;display:flex;justify-content:space-between;align-items:center;gap:8px;}}
body.theme-dark .panel-title{{color:var(--accent);}}
.chart-sub{{font-size:11.5px;color:var(--muted);margin:-2px 0 8px;}}
.chart-canvas{{width:100%;height:305px;}}
.extra-strip{{background:var(--bg);border:1px solid var(--border);border-left:4px solid #d97706;border-radius:8px;padding:10px 12px;margin-bottom:12px;font-size:12px;line-height:1.7;}}
.card-head-row{{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:8px;}}
.filter-bar{{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:10px;}}
.filter-bar input[type="search"],.filter-bar select{{padding:6px 10px;border:1px solid var(--border);border-radius:6px;background:var(--card);color:var(--ink);font-size:12.5px;}}
.filter-bar input[type="search"]{{min-width:240px;}}
.cnt-pill{{font-size:11.5px;color:var(--muted);margin-left:auto;}}
table{{width:100%;border-collapse:collapse;font-size:12.5px;}}
th{{background:var(--navy);color:#fff;text-align:left;padding:8px 10px;font-weight:600;white-space:nowrap;}}
td{{padding:8px 10px;border-bottom:1px solid var(--border);vertical-align:top;}}
tbody tr:nth-child(even){{background:rgba(148,163,184,.05);}}
.sub-mini{{font-size:11px;color:var(--muted);margin-top:2px;}}
.badge{{display:inline-block;padding:2px 8px;border-radius:999px;background:var(--badge);color:var(--badge-fg);font-size:11px;font-weight:600;white-space:nowrap;}}
.pill-ok{{display:inline-block;padding:2px 8px;border-radius:999px;background:#dcfce7;color:#166534;font-size:11px;font-weight:700;white-space:nowrap;}}
.pill-warn{{display:inline-block;padding:2px 8px;border-radius:999px;background:#fef3c7;color:#92400e;font-size:11px;font-weight:700;white-space:nowrap;}}
.pill-muted{{display:inline-block;padding:2px 8px;border-radius:999px;background:#f1f5f9;color:#475569;font-size:11px;font-weight:600;white-space:nowrap;}}
.row-extra{{display:none;}}tr.row-extra[data-expanded="1"],tr.row-extra[data-open="1"]{{display:table-row;}}
.num-col{{text-align:right;font-variant-numeric:tabular-nums;font-weight:600;white-space:nowrap;}}
{V2_ENHANCE_CSS}
@media print{{
  .chart-grid{{grid-template-columns:repeat(2,minmax(0,1fr)) !important;gap:10px !important;}}
  .chart-frame{{height:245px !important;}}
  .btn-mini{{display:none !important;}}
  tr.row-extra{{display:table-row !important;}}
}}
</style>
</head>
<body>
<header class="topbar">
  <div>
    <div class="topbar-title-row">
      <h1>{_esc(ent)} · 全国异地办公与跨省扩张看板</h1>
      <span class="hero-pill">全国异地扩张足迹专项</span>
    </div>
    <div class="sub">生成时间：{_esc(gen_date)} ｜ 数据模式：{'样例演练' if is_dry else '真实数据'} ｜ 活跃覆盖：{kpis.get('active_province_count', 0)} 省 / {kpis.get('active_city_count', 0)} 城 / {kpis.get('active_district_count', 0)} 区县 ｜ 在册网点：{kpis.get('stats_total_offices', 0)} 处</div>
  </div>
  <div class="actions">
    <button class="btn" onclick="document.body.classList.toggle('theme-dark')">深浅切换</button>
    <button class="btn btn-primary" onclick="window.print()">打印 / 导出 PDF</button>
  </div>
</header>
{nav_html}
<main class="wrap">
{"".join(blocks)}
</main>
<script>{vendor_js}</script>
<script>{_INTERACTIVE_JS}</script>
</body>
</html>"""
    return embed_static_charts(html_doc, vendor_path)


# --------------------------------------------------------------------------- #
# 2. Multi-Sheet Excel Workbook Renderer (`--mode footprint`)
# --------------------------------------------------------------------------- #

_XL_NAVY = PatternFill("solid", fgColor=_NAVY_HEX)
_XL_SUB = PatternFill("solid", fgColor=_SUB_HEX)
_XL_ZEBRA = PatternFill("solid", fgColor=_ZEBRA_HEX)
_XL_TITLE_FONT = Font(name="Microsoft YaHei", size=14, bold=True, color=_NAVY_HEX)
_XL_HDR_FONT = Font(name="Microsoft YaHei", size=10, bold=True, color="FFFFFF")
_XL_BODY_FONT = Font(name="Microsoft YaHei", size=10, color="1E293B")
_XL_BOLD_FONT = Font(name="Microsoft YaHei", size=10, bold=True, color=_NAVY_HEX)
_XL_BORDER = Border(
    left=Side(style="thin", color="CBD5E1"),
    right=Side(style="thin", color="CBD5E1"),
    top=Side(style="thin", color="CBD5E1"),
    bottom=Side(style="thin", color="CBD5E1"),
)


def _xl_header(ws, row_idx: int, headers: Sequence[str], fill: PatternFill = _XL_NAVY) -> None:
    ws.row_dimensions[row_idx].height = 25
    for c_i, h in enumerate(headers, start=1):
        cell = ws.cell(row=row_idx, column=c_i, value=h)
        cell.font = _XL_HDR_FONT
        cell.fill = fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = _XL_BORDER


def _xl_rows(ws, start_row: int, rows: Sequence[Sequence[Any]], *, num_cols: set[int] | None = None) -> int:
    num_cols = num_cols or set()
    cur = start_row
    for r_i, vals in enumerate(rows):
        max_l = 1
        for c_i, v in enumerate(vals, start=1):
            cell = ws.cell(row=cur, column=c_i, value=v)
            cell.font = _XL_BODY_FONT
            if r_i % 2 == 1:
                cell.fill = _XL_ZEBRA
            cell.border = _XL_BORDER
            if c_i in num_cols and isinstance(v, (int, float)):
                cell.number_format = "#,##0"
                cell.alignment = Alignment(horizontal="right", vertical="center", wrap_text=True)
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            max_l = max(max_l, min(4, max(1, len(str(v or "")) // 26 + 1)))
        ws.row_dimensions[cur].height = max(20, max_l * 16)
        cur += 1
    return cur


def _xl_widths(ws, widths: Mapping[int, float]) -> None:
    for col_i, w in widths.items():
        ws.column_dimensions[get_column_letter(col_i)].width = w


def build_footprint_workbook(payload: Mapping[str, Any], output_path: pathlib.Path) -> pathlib.Path:
    core = payload.get("core_analysis") or {}
    m = core.get("footprint_expansion") or {}
    ent = str(m.get("enterprise") or "目标企业")
    kpis = m.get("kpis") or {}
    off = m.get("offsite_footprint") or {}
    cf = m.get("caliber_formal") or {}
    hyg = m.get("data_hygiene") or {}
    dual = payload.get("risk_dual_track") or m.get("risk_dual_track") or {}

    wb = Workbook()

    # Sheet 1: 办公地点总览
    ws1 = wb.active
    ws1.title = "办公地点总览"
    ws1["A1"] = f"{ent} · 全国办公地点及跨省分布"
    ws1["A1"].font = _XL_TITLE_FONT
    ws1.merge_cells("A1:D1")
    ws1.row_dimensions[1].height = 28
    _xl_header(ws1, 3, ["核心指标", "数值", "口径说明", "数据定位"])
    kpi_rows = [
        ["发现异地办公记录的省、市及区县", f"{kpis.get('active_province_count', 0)} 省 / {kpis.get('active_city_count', 0)} 城 / {kpis.get('active_district_count', 0)} 区县", off.get("layout_pattern", "-"), "30省省级办公及中标记录"],
        ["全国在册固定办公网点", int(kpis.get("stats_total_offices") or 0), f"覆盖 {kpis.get('stats_city_count', 0)} 城 · CR3 约 {kpis.get('cr3_city_pct', 0):.1f}%（{kpis.get('top3_cities_display', '-')}）", "全国城市网点与新增城"],
        ["有异地办公记录但无在册网点的城市", int(kpis.get("net_offsite_only_cities_count") or 0), "有异地办公记录，未见在册办公网点", "全国城市网点与新增城"],
        ["有网点、子公司和中标记录的省份数", int(kpis.get("tri_track_province_count") or 0), "同时有固定办公网点、在营子公司和中标记录", "30省省级办公及中标记录"],
        ["办公地址样本 / 招聘地点线索", f"{kpis.get('detail_sample_count', 0)} / {kpis.get('recruiting_leads_count', 0)} 处", f"来源记录总数 {kpis.get('detail_upstream_total', 0)} 条 · 关联明确楼宇 {kpis.get('explicit_building_count', 0)} 栋", "多页办公地址明细"],
        ["在营对外投资子公司", int(kpis.get("active_subsidiary_count") or 0), f"全资运营 {kpis.get('wholly_operating_count', 0)} 家 · 已剔除注销 {kpis.get('inactive_subsidiary_filtered', 0)} 家", "区域对外投资子公司"],
        ["区域标讯样本 / 中标候选", f"{kpis.get('bidding_sample_count', 0)} / {kpis.get('bidding_win_count', 0)} 条", f"来源记录总数 {kpis.get('bidding_upstream_total', 0)} 条 · 披露金额 {kpis.get('bidding_disclosed_amount', '-')}", "区域招投标与司法记录"],
        ["近期及历史司法记录", f"当前存续或近 12 个月 {kpis.get('risk_current_count', 0)} 类，历史 {kpis.get('risk_historical_count', 0)} 类", str(dual.get("verdict") or "已核查的公开资料中未发现相关记录"), "区域招投标与司法记录"],
    ]
    cur1 = _xl_rows(ws1, 4, kpi_rows, num_cols={2}) + 1
    ws1.cell(row=cur1, column=1, value="主要发现").font = _XL_BOLD_FONT
    _xl_header(ws1, cur1 + 1, ["核查项目", "结论标题", "相关记录与说明", ""], fill=_XL_SUB)
    _xl_rows(ws1, cur1 + 2, [[c.get("tag", "-"), c.get("title", "-"), _clean_text(c.get("body")), ""] for c in (m.get("executive_highlights") or [])])
    _xl_widths(ws1, {1: 28, 2: 26, 3: 58, 4: 22})

    # Sheet 2: 30省省级办公及中标记录
    ws2 = wb.create_sheet("30省省级办公及中标记录")
    _xl_header(ws2, 1, ["省份", "记录类型", "全量在册网点", "异地活跃城数", "在营子公司", "全资运营子公司数", "中标/候选数", "标讯样本总数", "披露中标额", "招聘地点线索", "主要城市", "代表区域实体"])
    ws2.freeze_panes = "A2"
    p_rows = [
        [
            r["province"], r["synergy_tier"], r["office_stats_count"], r["offsite_cities_count"],
            r["active_sub_count"], r["wholly_sub_count"], r["bidding_wins"], r["bidding_total"],
            r["bidding_amount_display"], r["recruiting_leads_count"], r["top_cities_display"], r["top_subsidiaries"],
        ]
        for r in (m.get("province_matrix") or [])
    ]
    end2 = _xl_rows(ws2, 2, p_rows, num_cols={3, 4, 5, 6, 7, 8, 10}) - 1
    if end2 >= 2:
        ws2.auto_filter.ref = f"A1:L{end2}"
    _xl_widths(ws2, {1: 12, 2: 20, 3: 13, 4: 13, 5: 12, 6: 12, 7: 12, 8: 12, 9: 16, 10: 11, 11: 30, 12: 34})

    # Sheet 3: 全国城市网点与新增城
    ws3 = wb.create_sheet("全国城市网点与新增城")
    _xl_header(ws3, 1, ["排名", "城市", "所属省份", "覆盖属性", "在册办公网点数", "在营子公司数", "招投标样本数"])
    ws3.freeze_panes = "A2"
    c_rows = [
        [idx, c["city"], c["province"], c["city_tag"], c["office_count"], c["active_sub_count"], c["bidding_count"]]
        for idx, c in enumerate(m.get("city_leaderboard") or [], start=1)
    ]
    end3 = _xl_rows(ws3, 2, c_rows, num_cols={1, 5, 6, 7}) - 1
    if end3 >= 2:
        ws3.auto_filter.ref = f"A1:G{end3}"
    _xl_widths(ws3, {1: 8, 2: 18, 3: 12, 4: 20, 5: 15, 6: 14, 7: 14})

    # Sheet 4: 多页办公地址明细
    ws4 = wb.create_sheet("多页办公地址明细")
    _xl_header(ws4, 1, ["序号", "省份", "城市", "区县", "所在楼宇", "楼宇ID", "入驻分类", "地址来源", "是否来自招聘资料", "详细办公地址"])
    ws4.freeze_panes = "A2"
    o_rows = [
        [o["index"], o["province"], o["city"], o["district"], o["building_name"], o["building_id"], o["settle_class"], o["source_type"], "是" if o["is_recruiting_lead"] else "否", o["address"]]
        for o in (m.get("office_ledger") or [])
    ]
    end4 = _xl_rows(ws4, 2, o_rows, num_cols={1}) - 1
    if end4 >= 2:
        ws4.auto_filter.ref = f"A1:J{end4}"
    _xl_widths(ws4, {1: 8, 2: 11, 3: 14, 4: 14, 5: 26, 6: 18, 7: 15, 8: 12, 9: 13, 10: 44})

    # Sheet 5: 区域对外投资子公司
    ws5 = wb.create_sheet("区域对外投资子公司")
    _xl_header(ws5, 1, ["对外投资企业名称", "实体分类", "持股比例", "注册资本", "成立日期", "所在省份", "所在城市", "法定代表人", "经营状态", "登记/办公地址"])
    ws5.freeze_panes = "A2"
    s_rows = [
        [s["name"], s["relation_tier"], s["ratio_display"], s["reg_capital"], s["found_date"], s["province"], s["city"], s["legal_rep"], s["status"], s["address"]]
        for s in (m.get("subsidiary_ledger") or [])
    ]
    end5 = _xl_rows(ws5, 2, s_rows) - 1
    if end5 >= 2:
        ws5.auto_filter.ref = f"A1:J{end5}"
    _xl_widths(ws5, {1: 34, 2: 18, 3: 12, 4: 18, 5: 13, 6: 11, 7: 14, 8: 12, 9: 20, 10: 40})

    # Sheet 6: 区域招投标与司法记录
    ws6 = wb.create_sheet("区域招投标与司法记录")
    ws6["A1"] = f"近期及历史司法记录（日期分界：{dual.get('cutoff_date', '-')} ｜ 核查结论：{dual.get('verdict', '已核查的公开资料中未发现相关记录')}）"
    ws6["A1"].font = _XL_BOLD_FONT
    ws6.merge_cells("A1:G1")
    _xl_header(ws6, 2, ["时效分层", "风险类别", "数量", "最新日期", "明细说明", "", ""], fill=_XL_SUB)
    r_rows: List[List[Any]] = []
    for it in (dual.get("current_items") or []):
        r_rows.append(["当前存续 / 近12个月", it.get("category", "-"), int(it.get("count") or 0), it.get("latest_date", "-"), it.get("label", "-"), "", ""])
    for it in (dual.get("historical_items") or []):
        r_rows.append(["历史已结 / 12个月前", it.get("category", "-"), int(it.get("count") or 0), it.get("latest_date", "-"), it.get("label", "-"), "", ""])
    cur6 = _xl_rows(ws6, 3, r_rows or [["当前及历史", "公开涉诉核查", 0, "-", "所查资料中未见当前或历史涉诉记录", "", ""]], num_cols={3}) + 1

    ws6.cell(row=cur6, column=1, value=f"各地区招投标记录（展示 {len(m.get('bidding_ledger') or [])} 条）").font = _XL_BOLD_FONT
    hdr6 = cur6 + 1
    _xl_header(ws6, hdr6, ["发布日期", "角色", "省份", "城市", "公告标题", "采购甲方", "披露金额"])
    b_rows = [
        [b["publish_date"], b["role"], b["province"], b["city"], b["title"], b["buyer"], b["amount_display"]]
        for b in (m.get("bidding_ledger") or [])
    ]
    _xl_rows(ws6, hdr6 + 1, b_rows or [["-", "-", "-", "-", "暂无标讯明细", "-", "-"]])
    _xl_widths(ws6, {1: 22, 2: 20, 3: 12, 4: 14, 5: 48, 6: 30, 7: 16})

    # Sheet 7: 口径边界与术语注释
    ws7 = wb.create_sheet("统计说明与术语")
    ws7["A1"] = f"{ent} · 统计说明与术语"
    ws7["A1"].font = _XL_TITLE_FONT
    ws7.merge_cells("A1:C1")
    _xl_header(ws7, 3, ["口径项", "详细说明", ""])
    cur7 = _xl_rows(ws7, 4, [
        ["数据范围", _clean_text(cf.get("data_scope")), ""],
        ["参考依据", _clean_text(cf.get("reference_basis")), ""],
        ["需要注意的点", _clean_text(cf.get("attention_text")), ""],
    ]) + 1
    ws7.cell(row=cur7, column=1, value="指标释义").font = _XL_BOLD_FONT
    _xl_header(ws7, cur7 + 1, ["术语 / 指标", "口径定义与解读提示", ""], fill=_XL_NAVY)
    _xl_rows(ws7, cur7 + 2, [[t, d, ""] for t, d in _FOOTPRINT_GLOSSARY])
    _xl_widths(ws7, {1: 26, 2: 52, 3: 48})

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(output_path))
    return output_path


# --------------------------------------------------------------------------- #
# 3. Self-Contained Editable Word (.docx) Renderer with 2x Retina Figures
# --------------------------------------------------------------------------- #

def _set_shading(cell, fill_hex: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    for old in tc_pr.findall(qn("w:shd")):
        tc_pr.remove(old)
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="{fill_hex}"/>')
    tc_pr.append(shd)


def _set_margins(cell, *, top: int = 65, bottom: int = 65, left: int = 95, right: int = 95) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    for old in tc_pr.findall(qn("w:tcMar")):
        tc_pr.remove(old)
    tc_mar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        n = OxmlElement(f"w:{side}")
        n.set(qn("w:w"), str(val))
        n.set(qn("w:type"), "dxa")
        tc_mar.append(n)
    tc_pr.append(tc_mar)


def _set_table_borders(table, border_hex: str = "CBD5E1") -> None:
    tbl_pr = table._tbl.tblPr
    for old in tbl_pr.findall(qn("w:tblBorders")):
        tbl_pr.remove(old)
    bdr = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="6" w:space="0" w:color="{_NAVY_HEX}"/>'
        '<w:left w:val="none"/>'
        f'<w:bottom w:val="single" w:sz="6" w:space="0" w:color="{_NAVY_HEX}"/>'
        '<w:right w:val="none"/>'
        f'<w:insideH w:val="single" w:sz="4" w:space="0" w:color="{border_hex}"/>'
        f'<w:insideV w:val="single" w:sz="4" w:space="0" w:color="{border_hex}"/>'
        '</w:tblBorders>'
    )
    tbl_pr.append(bdr)


def _style_run(run, *, size: float = 9.0, bold: bool = False, color: str = _INK_HEX) -> None:
    run.font.name = "PingFang SC"
    r_pr = run._r.get_or_add_rPr()
    r_fonts = r_pr.find(qn("w:rFonts"))
    if r_fonts is None:
        r_fonts = OxmlElement("w:rFonts")
        r_pr.insert(0, r_fonts)
    for attr in ("ascii", "hAnsi", "eastAsia"):
        r_fonts.set(qn(f"w:{attr}"), "PingFang SC")
    run.font.size = Pt(size)
    run.bold = bold
    run.font.color.rgb = RGBColor.from_string(color)


def _add_section_heading(doc: docx.Document, title: str, subtitle: str = "") -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(11)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    _style_run(p.add_run(title), size=11.5, bold=True, color=_NAVY_HEX)
    p_pr = p._p.get_or_add_pPr()
    p_pr.append(parse_xml(f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="8" w:space="3" w:color="{_NAVY_HEX}"/></w:pBdr>'))
    if subtitle:
        sp = doc.add_paragraph()
        sp.paragraph_format.space_before = Pt(0)
        sp.paragraph_format.space_after = Pt(4)
        sp.paragraph_format.keep_with_next = True
        _style_run(sp.add_run(_clean_text(subtitle, "")), size=8.5, color=_MUTED_HEX)


def _add_sub_heading(doc: docx.Document, title: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(7)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    _style_run(p.add_run(title), size=9.8, bold=True, color=_ACCENT_HEX)


def _add_callout(doc: docx.Document, title: str, body: str, *, tone: str = "navy") -> None:
    bd_hex, bg_hex = _TONE_DOCX.get(tone, _TONE_DOCX["navy"])
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    tbl._tbl.tblPr.append(
        parse_xml(
            f'<w:tblBorders {nsdecls("w")}>'
            '<w:top w:val="none"/>'
            f'<w:left w:val="single" w:sz="24" w:space="0" w:color="{bd_hex}"/>'
            '<w:bottom w:val="none"/><w:right w:val="none"/></w:tblBorders>'
        )
    )
    row = tbl.rows[0]
    row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    cell = row.cells[0]
    cell.width = Cm(17.0)
    _set_shading(cell, bg_hex)
    _set_margins(cell, top=80, bottom=80, left=130, right=120)
    p0 = cell.paragraphs[0]
    p0.paragraph_format.space_after = Pt(3)
    _style_run(p0.add_run(_clean_text(title)), size=9.5, bold=True, color=bd_hex)
    p1 = cell.add_paragraph()
    p1.paragraph_format.space_after = Pt(0)
    _style_run(p1.add_run(_clean_text(body)), size=8.8, color=_SLATE_HEX)
    sp = doc.add_paragraph()
    sp.paragraph_format.space_after = Pt(4)


def _add_styled_table(
    doc: docx.Document,
    headers: Sequence[str],
    rows: Sequence[Sequence[Any]],
    widths_cm: Sequence[float],
) -> None:
    if not rows:
        return
    tbl = doc.add_table(rows=1 + len(rows), cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    _set_table_borders(tbl)
    hdr_row = tbl.rows[0]
    hdr_pr = hdr_row._tr.get_or_add_trPr()
    hdr_pr.append(OxmlElement("w:tblHeader"))
    hdr_pr.append(OxmlElement("w:cantSplit"))
    for i, h in enumerate(headers):
        c = hdr_row.cells[i]
        c.width = Cm(widths_cm[i])
        _set_shading(c, _NAVY_HEX)
        _set_margins(c, top=70, bottom=70, left=85, right=85)
        c.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        p = c.paragraphs[0]
        p.paragraph_format.space_after = Pt(0)
        _style_run(p.add_run(str(h)), size=8.6, bold=True, color="FFFFFF")

    for r_i, r_vals in enumerate(rows):
        row = tbl.rows[r_i + 1]
        row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        bg = _ZEBRA_HEX if r_i % 2 == 1 else "FFFFFF"
        for c_i, val in enumerate(r_vals):
            c = row.cells[c_i]
            c.width = Cm(widths_cm[c_i])
            _set_shading(c, bg)
            _set_margins(c, top=55, bottom=55, left=85, right=85)
            c.vertical_alignment = WD_ALIGN_VERTICAL.TOP
            p = c.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            txt = _clean_text(val)
            _style_run(p.add_run(txt), size=8.3, bold=(c_i == 0), color=_INK_HEX if txt != "-" else _MUTED_HEX)

    sp = doc.add_paragraph()
    sp.paragraph_format.space_after = Pt(4)


def _extract_svgs_from_html(cockpit_html: str) -> List[Tuple[str, str, str, int]]:
    """Extract China Map SVG + all 4 ECharts SVGs from rendered cockpit HTML."""
    out: List[Tuple[str, str, str, int]] = []
    m_map = re.search(
        r'<div class="map-panel"[\s\S]*?<div class="panel-title"><span>([^<]+)</span>[\s\S]*?(<svg[\s\S]*?</svg>)',
        cockpit_html,
    )
    if m_map:
        out.append(("china_map", _html.unescape(m_map.group(1)).strip(), m_map.group(2), 920))
    for idx, m in enumerate(
        re.finditer(
            r'<div class="chart-card">[\s\S]*?<div class="panel-title"><span>([^<]+)</span>[\s\S]*?(<svg[\s\S]*?</svg>)',
            cockpit_html,
        ),
        start=1,
    ):
        out.append((f"chart_{idx}", _html.unescape(m.group(1)).strip(), m.group(2), 940))
    return out


from chart_evidence import bind_chart_sources, launch_chart_browser


@bind_chart_sources
def _rasterize_svgs_png(items: Sequence[Tuple[str, str, int]]) -> Dict[str, bytes]:
    if not items:
        return {}
    blocks = [
        f'<div class="svg-wrap" id="svg_{idx}" style="display:inline-block;background:#fff;padding:8px;width:{int(w)}px;box-sizing:border-box;">{svg}</div>'
        for idx, (_k, svg, w) in enumerate(items)
    ]
    doc_html = (
        "<!doctype html><html><head><meta charset='utf-8'><style>"
        "body{margin:0;padding:12px;background:#fff;font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei','Noto Sans CJK SC','Noto Sans SC','Source Han Sans SC','WenQuanYi Micro Hei',sans-serif;}"
        ".svg-wrap{margin-bottom:14px;}.svg-wrap svg{display:block;width:100%;height:auto;}"
        "</style></head><body>" + "".join(blocks) + "</body></html>"
    )
    from playwright.sync_api import sync_playwright

    png_map: Dict[str, bytes] = {}
    with sync_playwright() as p:
        browser = launch_chart_browser(p)
        try:
            ctx = browser.new_context(viewport={"width": 1080, "height": 1400}, device_scale_factor=2)
            page = ctx.new_page()
            page.set_content(doc_html, wait_until="load")
            for idx, (k, _, _) in enumerate(items):
                png = page.locator(f"#svg_{idx}").screenshot(type="png")
                if png:
                    png_map[k] = png
        finally:
            browser.close()
    return png_map


def _add_figure_block(doc: docx.Document, title: str, png_bytes: bytes, *, width_cm: float = 15.6) -> None:
    tbl = doc.add_table(rows=2, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    _set_table_borders(tbl)
    r0 = tbl.rows[0]
    r0._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    c0 = r0.cells[0]
    c0.width = Cm(17.0)
    _set_shading(c0, "F8FAFC")
    _set_margins(c0, top=55, bottom=55, left=105, right=105)
    p0 = c0.paragraphs[0]
    p0.paragraph_format.space_after = Pt(0)
    p0.paragraph_format.keep_with_next = True
    _style_run(p0.add_run(title), size=9.0, bold=True, color=_NAVY_HEX)

    r1 = tbl.rows[1]
    r1._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    c1 = r1.cells[0]
    c1.width = Cm(17.0)
    _set_shading(c1, "FFFFFF")
    _set_margins(c1, top=70, bottom=70, left=70, right=70)
    p1 = c1.paragraphs[0]
    p1.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p1.paragraph_format.space_after = Pt(0)
    p1.add_run().add_picture(io.BytesIO(png_bytes), width=Cm(width_cm))
    sp = doc.add_paragraph()
    sp.paragraph_format.space_after = Pt(5)


def build_footprint_docx(
    payload: Mapping[str, Any],
    output_path: pathlib.Path,
    *,
    cockpit_html: str,
) -> pathlib.Path:
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    m = core.get("footprint_expansion") or {}
    ent = str(m.get("enterprise") or "目标企业")
    gen_date = str(ds.get("generated_at") or "")[:10] or "-"
    is_dry = bool(ds.get("dry_run"))
    kpis = m.get("kpis") or {}
    off = m.get("offsite_footprint") or {}
    cf = m.get("caliber_formal") or {}
    hyg = m.get("data_hygiene") or {}
    dual = payload.get("risk_dual_track") or m.get("risk_dual_track") or {}
    meta = get_scenario_meta("footprint")

    doc = docx.Document()
    sec0 = doc.sections[0]
    sec0.page_width = Cm(21.0)
    sec0.page_height = Cm(29.7)
    sec0.top_margin = Cm(1.8)
    sec0.bottom_margin = Cm(1.8)
    sec0.left_margin = Cm(2.0)
    sec0.right_margin = Cm(2.0)
    sec0.different_first_page_header_footer = True

    # Page 1: Executive Institutional Cover Card
    cov_tbl = doc.add_table(rows=1, cols=1)
    cov_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    cov_tbl.autofit = False
    cov_cell = cov_tbl.rows[0].cells[0]
    cov_cell.width = Cm(17.0)
    _set_shading(cov_cell, "0B2545")
    _set_margins(cov_cell, top=560, bottom=560, left=340, right=340)

    p_tag = cov_cell.paragraphs[0]
    p_tag.paragraph_format.space_after = Pt(14)
    _style_run(p_tag.add_run(meta["cover_tag"]), size=10.5, bold=True, color="E2C17A")

    p_ent = cov_cell.add_paragraph()
    p_ent.paragraph_format.space_after = Pt(10)
    _style_run(p_ent.add_run(ent), size=24.0, bold=True, color="FFFFFF")

    p_sub = cov_cell.add_paragraph()
    p_sub.paragraph_format.space_after = Pt(24)
    _style_run(p_sub.add_run(f"全国异地办公地图（{kpis.get('active_province_count', 0)} 省 / {kpis.get('active_city_count', 0)} 城）× 各省子公司及中标情况、近期与历史司法记录"), size=11.0, color="BFDBFE")

    p_meta = cov_cell.add_paragraph()
    p_meta.paragraph_format.space_after = Pt(4)
    _style_run(p_meta.add_run(f"生成日期：{gen_date} ｜ 数据模式：{'样例演练' if is_dry else '公开数据实采'} ｜ 覆盖格局：{off.get('layout_pattern', '-')}"), size=9.0, color="CBD5E1")

    doc.add_paragraph()
    _add_styled_table(
        doc,
        ["核心量化维度", "统计结果", "核心口径与业务意义"],
        [
            ["异地办公活跃覆盖", f"{kpis.get('active_province_count', 0)} 省 / {kpis.get('active_city_count', 0)} 城 / {kpis.get('active_district_count', 0)} 区县", off.get("reg_activity_note", "-")],
            ["全国在册固定办公网点", f"{kpis.get('stats_total_offices', 0)} 处（{kpis.get('stats_city_count', 0)} 城）", f"CR3 约 {kpis.get('cr3_city_pct', 0):.1f}% · 纯异地活跃新增 {kpis.get('net_offsite_only_cities_count', 0)} 城"],
            ["有网点、子公司和中标记录的省份", f"{kpis.get('tri_track_province_count', 0)} 省", "同时具备固定办公网点、在营子公司实体与区域中标转化"],
            ["在营对外投资子公司", f"{kpis.get('active_subsidiary_count', 0)} 家（全资运营 {kpis.get('wholly_operating_count', 0)} 家）", f"已自动剔除注销/吊销主体 {kpis.get('inactive_subsidiary_filtered', 0)} 家"],
            ["多页区域标讯 / 中标候选", f"{kpis.get('bidding_sample_count', 0)} / {kpis.get('bidding_win_count', 0)} 条", f"上游总量 {kpis.get('bidding_upstream_total', 0)} 条 · 披露额 {kpis.get('bidding_disclosed_amount', '-')}"],
            ["近期及历史司法记录", f"当前存续或近 12 个月 {kpis.get('risk_current_count', 0)} 类，历史 {kpis.get('risk_historical_count', 0)} 类", str(dual.get("verdict") or "已核查的公开资料中未发现相关记录")],
        ],
        [4.2, 4.4, 8.4],
    )
    doc.add_page_break()

    # Running Header
    p_h = sec0.header.paragraphs[0]
    _style_run(p_h.add_run(f"{ent} · {meta['docx_prefix']}"), size=8.0, color=_MUTED_HEX)

    _cn_nums = ["一", "二", "三", "四", "五", "六", "七", "八", "九", "十"]
    ch_seq = 0

    def _next_ch(title_body: str, sub: str = "") -> int:
        nonlocal ch_seq
        ch_seq += 1
        cn = _cn_nums[ch_seq - 1] if ch_seq <= len(_cn_nums) else str(ch_seq)
        _add_section_heading(doc, f"{cn}、{title_body}", sub)
        return ch_seq

    # 1. Dual-Track Risk (Page 2 leads with colored one-sentence 「数据洞察」 injected before Chapter 1)
    _next_ch(
        "当前及历史司法记录",
        f"切分点：{dual.get('cutoff_date', '-')} ｜ 综合定级：{dual.get('verdict', '已核查的公开资料中未发现相关记录')}",
    )
    risk_rows = [
        ["当前存续 / 近12个月", x.get("category", "-"), str(x.get("count", 0)), x.get("label", "-")]
        for x in (dual.get("current_items") or [])
    ] + [
        ["历史已结 / 12个月前", x.get("category", "-"), str(x.get("count", 0)), x.get("label", "-")]
        for x in (dual.get("historical_items") or [])
    ]
    _add_styled_table(
        doc,
        ["时效分层", "风险类别", "计数", "客观详情说明"],
        risk_rows or [["当前及历史", "公开涉诉核查", "0", "已核查的公开司法资料中未发现相关记录"]],
        [3.6, 3.6, 1.4, 8.4],
    )

    # 2. Rasterized Maps & 4 ECharts Figures
    svg_items = _extract_svgs_from_html(cockpit_html)
    png_map = _rasterize_svgs_png([(k, s, w) for k, _t, s, w in svg_items])
    if png_map:
        _next_ch("全国空间扩张地图与四维可视化图谱", "全部图表均为离线矢量预渲染并高清嵌入")
        for idx, (k, title, _s, _w) in enumerate(svg_items, start=1):
            if png_map.get(k):
                _add_figure_block(doc, f"图 {idx}：{title}", png_map[k], width_cm=15.6)

    # 3. Top Provinces Synergy Matrix
    provs = list(m.get("province_matrix") or [])
    if provs:
        _next_ch(
            f"各省办公、子公司及中标情况（Top {min(len(provs), 18)} / 共 {len(provs)} 省份）",
            "整合全量办公网点、异地活跃城、在营子公司与区域中标",
        )
        _add_styled_table(
            doc,
            ["省份", "记录类型", "网点", "活跃城", "子公司", "中标/标讯", "主力分布城市"],
            [
                [r["province"], r["synergy_tier"], str(r["office_stats_count"]), f"{r['offsite_cities_count']}城", f"{r['active_sub_count']}家", f"{r['bidding_wins']}/{r['bidding_total']}", r["top_cities_display"]]
                for r in provs[:18]
            ],
            [1.6, 3.1, 1.3, 1.5, 1.5, 1.9, 6.1],
        )

    # 4. National Core Cities Leaderboard & Net-Extra Offsite Active Cities
    cities = list(m.get("city_leaderboard") or [])
    net_extra = list(off.get("net_offsite_only_cities") or [])
    if cities:
        top_cities = cities[:25]
        _next_ch(
            f"全国核心城市网点排行与纯异地活跃新增城（Top {len(top_cities)} / 共 {len(cities)} 城）",
            "融合全量在册办公城市统计与异地办公活跃清单，识别轻资产驻点与扩张前哨城市",
        )
        if net_extra:
            p_ex = doc.add_paragraph()
            p_ex.paragraph_format.space_before = Pt(2)
            p_ex.paragraph_format.space_after = Pt(5)
            _style_run(p_ex.add_run(f"纯异地活跃新增城市（共 {len(net_extra)} 城 · 超出固定办公网点名录）："), size=8.6, bold=True, color=_NAVY_HEX)
            extra_s = "、".join(str(x) for x in net_extra[:24]) + (f" 等共 {len(net_extra)} 城" if len(net_extra) > 24 else "")
            _style_run(p_ex.add_run(extra_s), size=8.4, color=_SLATE_HEX)
        _add_styled_table(
            doc,
            ["#", "城市", "所属省份", "覆盖属性", "在册办公网点", "在营子公司", "标讯样本命中"],
            [
                [str(i), c["city"], c["province"], c["city_tag"], str(c["office_count"]), str(c["active_sub_count"]), str(c["bidding_count"])]
                for i, c in enumerate(top_cities, start=1)
            ],
            [1.0, 2.6, 2.0, 4.0, 2.4, 2.5, 2.5],
        )
        p_cn = doc.add_paragraph()
        p_cn.paragraph_format.space_before = Pt(0)
        p_cn.paragraph_format.space_after = Pt(5)
        _style_run(
            p_cn.add_run(f"注：本表列示排名前 {len(top_cities)} / 共 {len(cities)} 座覆盖城市（含纯异地活跃新增 {len(net_extra)} 城）。"),
            size=8.2,
            color=_MUTED_HEX,
        )

    # 5. Core Regional Subsidiaries
    subs = list(m.get("subsidiary_ledger") or [])
    if subs:
        top_subs = subs[:15]
        _next_ch(
            f"核心区域子公司实体落地清单（Top {len(top_subs)} / 共 {len(subs)} 家）",
            "已过滤已注销主体，严格保留接口原始持股比例",
        )
        _add_styled_table(
            doc,
            ["子公司名称", "实体分类", "持股", "注册资本", "所在省市"],
            [[s["name"], s["relation_tier"], s["ratio_display"], s["reg_capital"], f"{s['province']}·{s['city']}"] for s in top_subs],
            [6.2, 2.8, 1.5, 3.0, 3.5],
        )

    # 6. Multi-Page Office Address Details & Recruiting Leads
    offices = list(m.get("office_ledger") or [])
    rec_leads = list(m.get("recruiting_leads") or [])
    if offices or rec_leads:
        ch_off = _next_ch(
            "多页办公地址明细精选与招聘先导扩张落点",
            f"多页采得 {len(offices)}/{kpis.get('detail_upstream_total', len(offices))} 处办公明细，其中招聘先导扩张落点 {len(rec_leads)} 处",
        )
        sub_i = 1
        if offices:
            top_offices = offices[:30]
            _add_sub_heading(doc, f"{ch_off}.{sub_i} 多页办公地址明细精选（前 {len(top_offices)} / 共 {len(offices)} 处）")
            sub_i += 1
            off_rows: List[List[str]] = []
            for o in top_offices:
                dist_s = _clean_text(o.get("district"))
                loc_s = f"{_clean_text(o.get('province'))}·{_clean_text(o.get('city'))}" + (f"·{dist_s}" if dist_s != "-" else "")
                off_rows.append([
                    str(o.get("index") or "-"),
                    loc_s,
                    _clean_text(o.get("building_name")),
                    _clean_text(o.get("address")),
                    _clean_text(o.get("settle_class")),
                    _clean_text(o.get("source_type")),
                ])
            _add_styled_table(
                doc,
                ["#", "省市与区县", "所在楼宇", "详细办公地址", "入驻方式", "地址来源"],
                off_rows,
                [0.9, 2.9, 3.0, 5.4, 2.6, 2.2],
            )
            p_on = doc.add_paragraph()
            p_on.paragraph_format.space_before = Pt(0)
            p_on.paragraph_format.space_after = Pt(5)
            _style_run(
                p_on.add_run(f"注：本表精选展示前 {len(top_offices)} / 共 {len(offices)} 处实采办公地址明细（上游登记明细总量 {kpis.get('detail_upstream_total', len(offices))} 条）。"),
                size=8.2,
                color=_MUTED_HEX,
            )
        if rec_leads:
            top_rec = rec_leads[:15]
            _add_sub_heading(doc, f"{ch_off}.{sub_i} 招聘先导办公落点精选（前 {len(top_rec)} / 共 {len(rec_leads)} 处）")
            _add_styled_table(
                doc,
                ["省市与区县", "所在楼宇", "详细办公地址"],
                [
                    [
                        f"{_clean_text(r.get('province'))}·{_clean_text(r.get('city'))}" + (f"·{_clean_text(r.get('district'))}" if _clean_text(r.get("district")) != "-" else ""),
                        _clean_text(r.get("building_name")),
                        _clean_text(r.get("address")),
                    ]
                    for r in top_rec
                ],
                [3.2, 4.4, 9.4],
            )

    # 7. Regional Commercial Bidding Correlation Ledger
    bids = list(m.get("bidding_ledger") or [])
    if bids:
        top_bids = bids[:30]
        _next_ch(
            f"区域商业招投标联动代表台账（前 {len(top_bids)} / 共 {len(bids)} 条）",
            f"多页采集 {kpis.get('bidding_sample_count', len(bids))}/{kpis.get('bidding_upstream_total', len(bids))} 条标讯，校验各省办公布局与商业中标转化（中标/候选 {kpis.get('bidding_win_count', 0)} 条）",
        )
        bid_rows: List[List[str]] = []
        for b in top_bids:
            prov_s = _clean_text(b.get("province"))
            city_s = _clean_text(b.get("city"))
            loc_s = f"{prov_s}·{city_s}" if (city_s != "-" and city_s != prov_s) else prov_s
            title_s = _clean_text(b.get("title"))
            subj_s = _clean_text(b.get("subject"))
            title_cell = f"{title_s}（标的：{subj_s}）" if subj_s != "-" else title_s
            bid_rows.append([
                _clean_text(b.get("publish_date")),
                _clean_text(b.get("role")),
                loc_s,
                title_cell,
                _clean_text(b.get("buyer")),
                _clean_text(b.get("amount_display")),
            ])
        _add_styled_table(
            doc,
            ["发布日期", "角色", "项目地区", "公告标题与标的", "采购甲方", "披露金额"],
            bid_rows,
            [2.1, 1.4, 2.3, 5.4, 3.8, 2.0],
        )
        p_bn = doc.add_paragraph()
        p_bn.paragraph_format.space_before = Pt(0)
        p_bn.paragraph_format.space_after = Pt(5)
        _style_run(
            p_bn.add_run(f"注：本表精选展示近期前 {len(top_bids)} / 共 {len(bids)} 条区域招投标联动记录（上游标讯总量 {kpis.get('bidding_upstream_total', len(bids))} 条）。"),
            size=8.2,
            color=_MUTED_HEX,
        )

    # Bottom Appendices (ONLY 口径与边界 + 指标口径与专业术语注释)
    _add_section_heading(doc, "附录一：口径与边界", "数据范围、公开参考依据与客观边界说明")
    _add_styled_table(
        doc,
        ["口径项", "详细说明"],
        [
            ["数据范围", _clean_text(cf.get("data_scope"))],
            ["参考依据", _clean_text(cf.get("reference_basis"))],
            ["需要注意的点", _clean_text(cf.get("attention_text"))],
        ],
        [3.4, 13.6],
    )

    _add_section_heading(doc, "附录二：指标口径与专业术语注释", "统一对齐本报告核心统计口径与空间分析术语")
    _add_styled_table(doc, ["专业术语 / 指标", "口径定义与解读提示"], [[t, d] for t, d in _FOOTPRINT_GLOSSARY], [4.2, 12.8])

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))
    return output_path


# --------------------------------------------------------------------------- #
# 4. Executive IM Decision Brief Markdown Renderer (`--mode footprint`)
# --------------------------------------------------------------------------- #

def render_footprint_brief_md(payload: Mapping[str, Any]) -> str:
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    m = core.get("footprint_expansion") or {}
    ent = str(m.get("enterprise") or (payload.get("subject") or {}).get("enterprise") or "目标企业")
    gen_date = str(ds.get("generated_at") or "")[:10] or "-"
    kpis = m.get("kpis") or {}
    off = m.get("offsite_footprint") or {}
    cf = m.get("caliber_formal") or {}
    hyg = m.get("data_hygiene") or {}
    dual = payload.get("risk_dual_track") or m.get("risk_dual_track") or {}
    metrics = [x for x in (payload.get("metrics") or []) if isinstance(x, Mapping) and x.get("value") not in (None, "", "-")]

    lines: List[str] = [
        f"# 异地办公与跨省扩张速报 · {ent}",
        "",
        "## 一、主要发现",
        "",
    ]
    for c in (m.get("executive_highlights") or [])[:4]:
        lines.append(f"- **【{c.get('tag', '-')}】{c.get('title', '-')}**：{highlight_conclusion_markdown(c.get('body', '-'))}")

    lines.extend([
        "",
        "## 二、口径与边界",
        "",
        f"- **数据范围**：{highlight_conclusion_markdown(cf.get('data_scope', '-'))}",
        f"- **参考依据**：{_clean_text(cf.get('reference_basis'))}",
        f"- **需要注意的点**：{_clean_text(cf.get('attention_text'))}",
        "",
    ])

    if dual and (dual.get("current_items") or dual.get("historical_items")):
        cur_s = "；".join(str(x.get("label") or "") for x in (dual.get("current_items") or [])[:6]) or "未检出当前存续或近12个月新增实质风险"
        hist_s = "；".join(str(x.get("label") or "") for x in (dual.get("historical_items") or [])[:6]) or "未检出12个月前历史风险记录"
        lines.extend([
            "## 三、近期及历史司法记录",
            "",
            f"- **核查结论**：{dual.get('verdict', '-')}（窗口切分点：`{dual.get('cutoff_date', '-')}`）",
            f"- **当前存续 / 近12个月新增**：{highlight_conclusion_markdown(cur_s)}",
            f"- **历史已结 / 12个月前记录**：{hist_s}",
            "",
        ])

    if metrics:
        lines.extend(["## 四、核心量化指标一览", "", "| 指标 | 数值 | 口径说明 |", "| --- | --- | --- |"])
        for mt in metrics:
            lines.append(f"| **{mt.get('label', '-')}** | `{mt.get('value', '-')}` | {_clean_text(mt.get('hint'))} |")
        lines.append("")

    provs = list(m.get("province_matrix") or [])
    if provs:
        lines.extend([
            f"## 五、各省办公、子公司及中标情况（Top {min(12, len(provs))} / 共 {len(provs)} 省）",
            "",
            "| 省份 | 记录类型 | 全量网点 | 异地活跃城 | 在营子公司 | 中标/标讯 | 主力城市 |",
            "| --- | --- | ---: | ---: | ---: | --- | --- |",
        ])
        for r in provs[:12]:
            lines.append(
                f"| **{r['province']}** | {r['synergy_tier']} | `{r['office_stats_count']}` | `{r['offsite_cities_count']} 城` | `{r['active_sub_count']} 家` | `{r['bidding_wins']}/{r['bidding_total']}` | {r['top_cities_display']} |"
            )
        lines.append("")

    net_extra = list(off.get("net_offsite_only_cities") or [])
    if net_extra:
        lines.append(f"- **纯异地活跃新增城市（{len(net_extra)} 城 · 超出在册网点名录）**：{'、'.join(net_extra[:18])}" + (f" 等 {len(net_extra)} 城" if len(net_extra) > 18 else ""))
        lines.append("")

    lines.extend([
        "## 六、数据问题发现以及处理方式",
        "",
        f"- **核查总览**：{highlight_conclusion_markdown(hyg.get('summary_text', '-'))}",
    ])
    for fa in (hyg.get("findings_and_actions") or []):
        lines.append(f"- **{fa.get('问题类型', '-')}**：{_clean_text(fa.get('发现情况'))} → 处理方式：{_clean_text(fa.get('处理方式'))}")

    lines.extend(["", "## 七、指标口径与专业术语注释", ""])
    for t, d in _FOOTPRINT_GLOSSARY:
        lines.append(f"- **{t}**：{d}")

    lines.extend([
        "",
        "---",
        f"注：完整交互式扩张看板、离线矢量地图与四维图表、多表 Excel 与可编辑 Word 专报请查看同目录 `.html`、`.pdf`、`.xlsx` 与 `.docx` 文件（生成时间：{gen_date}）。",
    ])
    return "\n".join(lines).rstrip() + "\n"
