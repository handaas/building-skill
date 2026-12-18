#!/usr/bin/env python3
"""Institutional Word (.docx) Report Generators for `building-skill` (V3 Full-Mode Coverage).

Produces bespoke, data-rich, high-DPI chart-embedded Word reports for the 4 HUD modes:
  - ``building_compare``: 多楼宇横向对标与选址专报
  - ``enterprise``:       办公网点与园区布局专报
  - ``building``:         单楼宇深度体检与走访专报
  - ``region_scan``:      区域载体筛选与园区评估专报

(``footprint`` continues to use ``build_footprint_docx`` in ``deliver_building_scenarios.py``.)

All 5 Word reports share the institutional visual language (dark-navy executive cover card,
Page 1 KPI matrix, 2x Retina embedded ECharts/GIS figures, structured domain tables, and clean
bottom appendices ``附录一：口径与边界`` + ``附录二：指标口径与专业术语注释``) and pass through
``apply_institutional_docx_flow`` so colored one-sentence ``数据洞察`` leads Page 2 with zero
redundant executive summary and zero visible hygiene section.
"""
from __future__ import annotations

import html as _html
import pathlib
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import docx
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.shared import Cm, Pt

from building_sweep import build_building_sweep_model
from deliver_building_scenarios import (
    _MUTED_HEX,
    _add_callout,
    _add_figure_block,
    _add_section_heading,
    _add_styled_table,
    _clean_text,
    _rasterize_svgs_png,
    _set_margins,
    _set_shading,
    _style_run,
)
from v2_visual_kit import DOMAIN_GLOSSARY, _extract_caliber, _extract_or_compute_risk_dual

# --------------------------------------------------------------------------- #
# Mode Metadata Registry
# --------------------------------------------------------------------------- #

DOCX_MODE_META: Dict[str, Dict[str, str]] = {
    "building_compare": {
        "docx_prefix": "多楼宇横向对标与选址专报",
        "cover_tag": "多楼宇/园区横向对标与选址 · 专项决策报告",
        "subtitle": "多载体硬件与成本对标 × 科创名企与租户含金量评估 × 近三年迁移流向与选址研判",
    },
    "enterprise": {
        "docx_prefix": "办公网点与园区布局专报",
        "cover_tag": "企业办公网点与园区空间布局 · 专项决策报告",
        "subtitle": "直属办公网点、全资运营子公司、同楼企业及司法记录",
    },
    "building": {
        "docx_prefix": "单楼宇深度体检与走访专报",
        "cover_tag": "单楼宇/园区深度体检与精准走访 · 专项决策报告",
        "subtitle": "商办硬件与资产景气度体检 × 租户科创密度与资本年限分层 × 驻楼风控与走访排期",
    },
    "region_scan": {
        "docx_prefix": "区域载体筛选与园区评估专报",
        "cover_tag": "区域/商圈载体筛选与标杆园区评估 · 专项决策报告",
        "subtitle": "区域载体三级筛选漏斗 × 头部标杆园区横向评分对标 × 驻楼租户风控与精准拓客方案",
    },
}

_MODE_EXTRA_GLOSSARY: Dict[str, List[Tuple[str, str]]] = {
    "building_compare": [
        ("横向对标 PK 维度", "基于同一统计口径对目标载体在公开入驻总量、实际办公占比、榜单科创名企（高企/专精特新/瞪羚/500强）、注册资本与成立年限结构、租金物业成本及近 3 年净迁入轨迹进行并行对比。"),
    ],
    "enterprise": [
        ("主主体直属与集团分层口径", "将目标企业自身直属办公网点与全资运营子公司穿透网点严格分层列示，避免混淆单主体与集团口径，同时自动过滤纯投资/控股壳主体。"),
    ],
    "building": [
        ("实际办公入驻 vs 工商注册挂靠", "依据地址来源与入驻分类严格区分真实在楼办公主体与仅在楼内登记注册的主体；B2B 扫楼走访与客户触达优先锁定实际办公入驻企业。"),
    ],
    "region_scan": [
        ("区域载体三级筛选漏斗", "按「区域在册同类型载体总量 → 多维去重优选高规模载体池 → 头部标杆载体深度体检」三级递进筛选，兼顾全域覆盖广度与头部载体的租户结构深度。"),
    ],
}


# --------------------------------------------------------------------------- #
# Shared Document Setup, SVG Extraction & Reusable Sections
# --------------------------------------------------------------------------- #

def _init_a4_doc(subject_name: str, docx_prefix: str) -> docx.Document:
    doc = docx.Document()
    sec0 = doc.sections[0]
    sec0.page_width = Cm(21.0)
    sec0.page_height = Cm(29.7)
    sec0.top_margin = Cm(1.8)
    sec0.bottom_margin = Cm(1.8)
    sec0.left_margin = Cm(2.0)
    sec0.right_margin = Cm(2.0)
    sec0.different_first_page_header_footer = True
    p_h = sec0.header.paragraphs[0]
    _style_run(p_h.add_run(f"{_clean_text(subject_name)} · {docx_prefix}"), size=8.0, color=_MUTED_HEX)
    return doc


def _add_cover_page(
    doc: docx.Document,
    *,
    cover_tag: str,
    title: str,
    subtitle: str,
    meta_line: str,
    kpi_rows: Sequence[Sequence[Any]],
) -> None:
    cov_tbl = doc.add_table(rows=1, cols=1)
    cov_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    cov_tbl.autofit = False
    cov_cell = cov_tbl.rows[0].cells[0]
    cov_cell.width = Cm(17.0)
    _set_shading(cov_cell, "0B2545")
    _set_margins(cov_cell, top=540, bottom=540, left=340, right=340)

    p_tag = cov_cell.paragraphs[0]
    p_tag.paragraph_format.space_after = Pt(14)
    _style_run(p_tag.add_run(cover_tag), size=10.5, bold=True, color="E2C17A")

    p_ent = cov_cell.add_paragraph()
    p_ent.paragraph_format.space_after = Pt(10)
    t_size = 20.0 if len(title) > 16 else 24.0
    _style_run(p_ent.add_run(_clean_text(title)), size=t_size, bold=True, color="FFFFFF")

    p_sub = cov_cell.add_paragraph()
    p_sub.paragraph_format.space_after = Pt(22)
    _style_run(p_sub.add_run(_clean_text(subtitle)), size=10.6, color="BFDBFE")

    p_meta = cov_cell.add_paragraph()
    p_meta.paragraph_format.space_after = Pt(4)
    _style_run(p_meta.add_run(_clean_text(meta_line)), size=9.0, color="CBD5E1")

    doc.add_paragraph()
    _add_styled_table(
        doc,
        ["核心量化维度", "统计结果", "核心口径与业务意义"],
        kpi_rows,
        [4.2, 4.4, 8.4],
    )
    doc.add_page_break()


def _extract_hud_svgs_from_html(cockpit_html: str) -> List[Tuple[str, str, str, int]]:
    """Extract China Heatmap SVG + all ECharts chart-card SVGs (+ fence SVG fallback) from HUD HTML."""
    out: List[Tuple[str, str, str, int]] = []
    if not cockpit_html:
        return out

    # 1. Dual-layer China Heatmap SVG (present in enterprise mode)
    m_map = re.search(
        r'<div class="panel">\s*<div class="panel-title"[^>]*>([^<]*热力[^<]*)</div>\s*(<svg[\s\S]*?</svg>)',
        cockpit_html,
    )
    if m_map:
        out.append(("china_map", _html.unescape(m_map.group(1)).strip(), m_map.group(2), 920))

    # 2. All ECharts chart-card SVGs inside <section class="charts-grid">
    m_grid = re.search(r'<section\s+class="charts-grid"[^>]*>([\s\S]*?)</section>', cockpit_html, flags=re.I)
    if m_grid:
        parts = m_grid.group(1).split('<div class="chart-card">')[1:]
        for idx, blk in enumerate(parts, start=1):
            mt = re.search(r'<div class="panel-title"[^>]*>([\s\S]*?)</div>', blk)
            ms = re.search(r'<svg[\s\S]*?</svg>', blk)
            if ms:
                raw_t = re.sub(r"<[^>]+>", "", mt.group(1)).strip() if mt else f"量化图谱 {idx}"
                title = _html.unescape(raw_t).replace("离线矢量图", "").strip()
                out.append((f"chart_{idx}", title, ms.group(0), 940))

    # 3. Fallback to GIS electronic fence cards if fewer than 2 figures were captured
    if len(out) < 2:
        for idx, m_f in enumerate(
            re.finditer(
                r'<div class="fence-head"><strong>([^<]+)</strong>[\s\S]*?(<svg[\s\S]*?</svg>)',
                cockpit_html,
            ),
            start=1,
        ):
            out.append((f"fence_{idx}", f"{_html.unescape(m_f.group(1)).strip()} · 电子围栏轮廓", m_f.group(2), 760))
            if len(out) >= 3:
                break

    return out


def _add_charts_chapter(
    doc: docx.Document,
    chapter_title: str,
    subtitle: str,
    cockpit_html: str,
    *,
    max_figs: int = 5,
) -> int:
    svg_items = _extract_hud_svgs_from_html(cockpit_html)[:max_figs]
    if not svg_items:
        return 0
    png_map = _rasterize_svgs_png([(k, s, w) for k, _t, s, w in svg_items])
    embedded = 0
    if png_map:
        _add_section_heading(doc, chapter_title, subtitle)
        for idx, (k, title, _s, _w) in enumerate(svg_items, start=1):
            png = png_map.get(k)
            if png:
                _add_figure_block(doc, f"图 {idx}：{title}", png, width_cm=15.6)
                embedded += 1
    return embedded


def _add_dual_track_risk_block(
    doc: docx.Document,
    dual: Mapping[str, Any],
    tenant_probes: Sequence[Mapping[str, Any]],
    *,
    heading: str,
    single_building: bool = False,
) -> None:
    has_dual = bool(dual and (dual.get("current_items") or dual.get("historical_items") or dual.get("verdict")))
    if not has_dual and not tenant_probes:
        return
    sub_bits: List[str] = []
    if dual.get("cutoff_date"):
        sub_bits.append(f"日期分界：{dual.get('cutoff_date')}")
    if dual.get("verdict"):
        sub_bits.append(f"核查结论：{dual.get('verdict')}")
    if dual.get("scope_label"):
        sub_bits.append(f"核查范围：{dual.get('scope_label')}")
    _add_section_heading(doc, heading, " ｜ ".join(sub_bits) or "分别列示当前存续或近 12 个月新增的事项，以及更早或已结束的记录")

    if has_dual:
        r_rows: List[List[str]] = []
        for it in (dual.get("current_items") or []):
            r_rows.append([
                "当前存续 / 近12个月",
                str(it.get("category") or "-"),
                str(it.get("count", 0)),
                str(it.get("label") or "-"),
            ])
        for it in (dual.get("historical_items") or []):
            r_rows.append([
                "历史已结 / 12个月前",
                str(it.get("category") or "-"),
                str(it.get("count", 0)),
                str(it.get("label") or "-"),
            ])
        _add_styled_table(
            doc,
            ["时效分层", "风险类别", "计数", "客观核查说明"],
            r_rows or [["当前及历史", "公开司法资料", "0", "已核查的公开司法资料中未发现相关记录"]],
            [3.5, 3.5, 1.5, 8.5],
        )

    if tenant_probes:
        if single_building:
            _add_styled_table(
                doc,
                ["驻楼企业名称", "入驻分类", "关联属性", "当前存续或近12个月新增", "历史记录", "标讯 / 走访建议"],
                [
                    [
                        x.get("name", "-"),
                        x.get("settle_class", "-"),
                        x.get("entity_relation") or "外部潜在客源",
                        x.get("current_risk_flags") or x.get("risk_flags") or "近12月无新增",
                        x.get("historical_risk_flags") or "无历史涉诉",
                        f"标讯 {x.get('bid_total', 0)} 条｜{x.get('sweep_priority', '-')}",
                    ]
                    for x in tenant_probes[:15]
                ],
                [3.6, 2.0, 2.2, 2.8, 2.8, 3.6],
            )
        else:
            _add_styled_table(
                doc,
                ["驻楼企业名称", "所在楼宇/园区", "关联属性", "当前存续或近12个月新增", "历史记录", "标讯数", "走访建议"],
                [
                    [
                        x.get("name", "-"),
                        x.get("building", "-"),
                        x.get("entity_relation") or "外部潜在客源",
                        x.get("current_risk_flags") or x.get("risk_flags") or "近12月无新增",
                        x.get("historical_risk_flags") or "无历史涉诉",
                        str(x.get("bid_total", 0)),
                        x.get("sweep_priority", "-"),
                    ]
                    for x in tenant_probes[:15]
                ],
                [3.3, 2.4, 2.0, 2.6, 2.5, 1.3, 2.9],
            )


def _add_playbooks_and_leads_block(
    doc: docx.Document,
    *,
    heading: str,
    subtitle: str,
    leads: Sequence[Mapping[str, Any]],
    playbooks: Sequence[Mapping[str, Any]],
) -> None:
    if not leads and not playbooks:
        return
    _add_section_heading(doc, heading, subtitle)
    if leads:
        _add_styled_table(
            doc,
            ["优先级", "商机/风险信号", "目标区域/载体", "量化事实依据与商业切入建议"],
            [
                [
                    x.get("priority", "-"),
                    x.get("signal_kind", "-"),
                    x.get("target", "-"),
                    f"{_clean_text(x.get('evidence'))} → 建议：{_clean_text(x.get('commercial_action'))}",
                ]
                for x in leads[:8]
            ],
            [2.4, 2.8, 2.8, 9.0],
        )
    if playbooks:
        _add_styled_table(
            doc,
            ["业务决策场景", "适用团队", "核心数据信号", "推荐跟进动作"],
            [
                [
                    p.get("scenario", "-"),
                    p.get("audience", "-"),
                    p.get("signal", "-"),
                    p.get("action", "-"),
                ]
                for p in playbooks[:6]
            ],
            [3.0, 2.6, 5.6, 5.8],
        )


def _add_bottom_appendices(doc: docx.Document, payload: Mapping[str, Any], *, mode: str) -> None:
    cal = _extract_caliber(payload)
    _add_section_heading(doc, "附录一：口径与边界", "数据范围、公开参考依据与客观使用边界说明")
    cal_rows = [
        ["数据范围", cal.get("data_scope") or "-"],
        ["参考依据", cal.get("reference_basis") or "-"],
    ]
    if cal.get("attention_text"):
        cal_rows.append(["需要注意的点", cal["attention_text"]])
    _add_styled_table(doc, ["口径项", "详细说明"], cal_rows, [3.4, 13.6])

    gloss = list(_MODE_EXTRA_GLOSSARY.get(mode, [])) + list(DOMAIN_GLOSSARY)
    _add_section_heading(doc, "附录二：指标口径与专业术语注释", "统一对齐本报告核心统计口径与空间分析术语")
    _add_styled_table(doc, ["专业术语 / 指标", "口径定义与解读提示"], [[t, d] for t, d in gloss], [4.2, 12.8])


def _extract_common_context(payload: Mapping[str, Any], mode: str) -> Dict[str, Any]:
    subj = payload.get("subject") or {}
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    forensics = core.get("building_forensics") if isinstance(core.get("building_forensics"), Mapping) else {}
    model = core.get("building_sweep") or build_building_sweep_model(
        payload, dry_run=bool(ds.get("dry_run")), analysis_mode=mode
    )
    subject_name = str(
        model.get("subject_name")
        or subj.get("enterprise")
        or subj.get("target_name")
        or subj.get("matchKeyword")
        or subj.get("match_raw")
        or "目标分析"
    )
    gen_date = str(ds.get("generated_at") or "")[:10] or "-"
    is_dry = bool(ds.get("dry_run"))
    dual = _extract_or_compute_risk_dual(payload)
    return {
        "subj": subj,
        "core": core,
        "ds": ds,
        "forensics": forensics,
        "model": model,
        "kpis": model.get("kpis") or {},
        "fkpis": forensics.get("summary_kpis") if isinstance(forensics.get("summary_kpis"), Mapping) else {},
        "swept": list(model.get("swept_buildings") or []),
        "residents": list(model.get("resident_enterprises") or []),
        "offices": list(model.get("office_points") or []),
        "subject_name": subject_name,
        "gen_date": gen_date,
        "is_dry": is_dry,
        "dual": dual,
    }


def _fmt_int(val: Any) -> str:
    try:
        return f"{int(val):,}"
    except (TypeError, ValueError):
        return _clean_text(val)


def _format_yearbook_net(r: Mapping[str, Any]) -> str:
    f_c = int(r.get("found_count") or 0)
    in_c = int(r.get("settle_in_count") or 0)
    out_c = int(r.get("move_out_count") or 0)
    loss_c = int(r.get("loss_count") or 0)
    has_flow = any(r.get(k) is not None for k in ("settle_in_count", "move_out_count", "loss_count"))
    if not has_flow:
        return f"新增 {f_c} 家（未披露迁出入）"
    net = in_c - out_c - loss_c
    sign = "+" if net > 0 else ""
    return f"迁出入净流 {sign}{net}（含新增总净增 {f_c + net:+d}）"


# --------------------------------------------------------------------------- #
# Mode 1: building_compare (多楼宇/园区横向对标与选址专报)
# --------------------------------------------------------------------------- #

def build_building_compare_docx(
    payload: Mapping[str, Any],
    output_path: pathlib.Path,
    *,
    cockpit_html: str,
) -> pathlib.Path:
    ctx = _extract_common_context(payload, "building_compare")
    meta = DOCX_MODE_META["building_compare"]
    kpis, fkpis = ctx["kpis"], ctx["fkpis"]
    forensics = ctx["forensics"]
    swept = ctx["swept"]
    dual = ctx["dual"]
    subject_name = ctx["subject_name"]

    doc = _init_a4_doc(subject_name, meta["docx_prefix"])

    kpi_rows = [
        ["深度对标楼宇/园区数", f"{kpis.get('swept_building_count', len(swept))} 栋", "涵盖商办硬件参数、23类榜单名企与近3年迁移年鉴"],
        ["累计公开入驻企业总数", f"{_fmt_int(kpis.get('swept_total_enterprises', 0))} 家", f"其中实际办公入驻 {_fmt_int(kpis.get('swept_actual_office_total', 0))} 家"],
        ["榜单科创名企密度", f"高企 {fkpis.get('elite_high_tech_total', 0)} · 专精特新 {fkpis.get('elite_giant_total', 0)}", "汇总各对标载体高新技术企业、专精特新及瞪羚密度"],
        ["主力锚定业态与集中度", _clean_text(fkpis.get("anchor_industry")), f"行业 CR3：{_clean_text(fkpis.get('industry_cr3_pct'))}"],
        ["驻楼走访名录与跨城生态", f"{kpis.get('swept_resident_count', 0)} 家（跨城驻场 {fkpis.get('onsite_partner_count', 0)} 家）", "已区分实际办公与工商挂靠，支持精准客群走访"],
        ["重点租户司法记录与招投标情况", f"核查 {fkpis.get('probed_tenants', 0)} 家（风险预警 {fkpis.get('high_risk_tenants', 0)} · 标讯活跃 {fkpis.get('active_bid_tenants', 0)}）", str(dual.get("verdict") or "已核查的公开资料中未发现相关记录")],
    ]
    _add_cover_page(
        doc,
        cover_tag=meta["cover_tag"],
        title=subject_name,
        subtitle=meta["subtitle"],
        meta_line=f"生成日期：{ctx['gen_date']} ｜ 数据模式：{'样例演练' if ctx['is_dry'] else '公开数据实采'} ｜ 横向对标载体：{len(swept)} 栋",
        kpi_rows=kpi_rows,
    )

    ch = 0
    cn = ["一", "二", "三", "四", "五", "六", "七", "八"]

    def _next_h(title: str) -> str:
        nonlocal ch
        lbl = f"{cn[ch]}、{title}" if ch < len(cn) else f"{ch + 1}、{title}"
        ch += 1
        return lbl

    # Chapter 1: Side-by-Side PK Matrix & Hardware/Prestige Audit
    cmp_rows = list(forensics.get("building_comparison") or [])
    p_profiles = list(forensics.get("building_prestige_profiles") or [])
    vac_rows = list(forensics.get("vacancy_and_risk") or [])
    if cmp_rows or p_profiles:
        _add_section_heading(
            doc,
            _next_h("多楼宇/园区横向对标 PK 矩阵与硬件参数"),
            f"同口径并列对标 {len(cmp_rows or p_profiles)} 栋载体在规模、科创含金量、资本成熟度、成本与近3年景气度的差异",
        )
        if cmp_rows:
            _add_styled_table(
                doc,
                ["楼宇/园区", "楼宇参考等级", "入驻总数 / 实驻", "高企/专精/500强", "高资本 / 成熟度", "均租 / 物业费", "近 3 年迁移趋势", "对标亮点"],
                [
                    [
                        f"{r.get('building', '-')}（{r.get('city', '-')}）",
                        r.get("prestige_tier", "-"),
                        f"{_fmt_int(r.get('total_enterprises', 0))} / {_fmt_int(r.get('office_settle_count', 0))}（{r.get('actual_office_ratio', '-')}）",
                        f"高企 {r.get('high_tech_count', 0)} / 专精 {r.get('giant_count', 0)} / 500强 {r.get('top500_count', 0)}",
                        f"{r.get('high_capital_ratio', '-')} / {r.get('mature_tenant_ratio', '-')}",
                        f"{r.get('avg_rent_price', '-')} / {r.get('property_costs', '-')}",
                        f"{r.get('yearbook_trend', '-')}（{r.get('yearbook_series', '-')}）",
                        r.get("highlight_text", "-"),
                    ]
                    for r in cmp_rows
                ],
                [2.6, 2.1, 2.2, 2.1, 1.9, 1.9, 2.3, 1.9],
            )
        if p_profiles:
            vac_by_b = {str(v.get("building") or ""): v for v in vac_rows}
            _add_styled_table(
                doc,
                ["载体名称", "商办硬件与商圈参数", "核心榜单名企结构", "空置/存续健康度与资质抬头"],
                [
                    [
                        f"{p.get('building', '-')}（{p.get('property_type', '-')}）",
                        p.get("hardware_spec", "-"),
                        p.get("elite_summary", "-"),
                        "；".join(
                            x for x in (
                                str((vac_by_b.get(str(p.get("building") or "")) or {}).get("abnormal_or_inactive_hint") or ""),
                                f"资质：{p.get('honor_aliases')}" if p.get("honor_aliases") not in (None, "", "-") else "",
                            ) if x
                        ) or "-",
                    ]
                    for p in p_profiles
                ],
                [2.8, 4.8, 4.8, 4.6],
            )

    # Chapter 2: High-DPI Embedded Comparison Charts
    _add_charts_chapter(
        doc,
        _next_h("多楼宇横向对标多维可视化图谱"),
        "离线矢量预渲染高清图谱，直出载体体量、一级行业集群、榜单名企密度、注册资本结构与迁移年鉴趋势",
        cockpit_html,
        max_figs=5,
    )

    # Chapter 3: Industry, Capital/Tier Stratification & Cross-City Partners
    ind_rows = list(forensics.get("industry_clusters") or [])
    partners = list(forensics.get("onsite_ecosystem_partners") or [])
    siblings = list(forensics.get("sibling_clusters") or [])
    if ind_rows or swept or partners:
        _add_section_heading(
            doc,
            _next_h("驻楼行业集群、资本年限结构与跨城生态伙伴"),
            "对比各园区主导产业生态、企业注册资本/成熟度梯度及跨城驻场外包伙伴分布",
        )
        if ind_rows:
            _add_styled_table(
                doc,
                ["一级行业大类", "实际办公数", "工商注册数", "占比推算与锚定标识"],
                [
                    [x.get("industry", "-"), _fmt_int(x.get("office_count", 0)), _fmt_int(x.get("reg_count", 0)), x.get("share_hint", "-")]
                    for x in ind_rows[:10]
                ],
                [5.6, 2.4, 2.4, 6.6],
            )

        # Side-by-side capital band comparison across buildings (top 2-4)
        cap_bldgs = [b for b in swept[:4] if b.get("capital_distribution")]
        if cap_bldgs:
            band_names: List[str] = []
            for b in cap_bldgs:
                for it in (b.get("capital_distribution") or []):
                    nm = str(it.get("name") or "")
                    if nm and nm != "-" and nm not in band_names:
                        band_names.append(nm)
            if band_names:
                cap_headers = ["注册资本区间"] + [f"{str(b.get('estate_name') or '-')[:12]}（办公/总计）" for b in cap_bldgs]
                cap_table_rows = []
                for bn in band_names:
                    row = [bn]
                    for b in cap_bldgs:
                        hit = next((x for x in (b.get("capital_distribution") or []) if str(x.get("name") or "") == bn), None)
                        if hit:
                            row.append(f"{_fmt_int(hit.get('office_count', 0))} / {_fmt_int(hit.get('total_count', 0))}")
                        else:
                            row.append("-")
                    cap_table_rows.append(row)
                w_first = 3.8
                w_each = round((17.0 - w_first) / len(cap_bldgs), 2)
                widths = [w_first] + [w_each] * len(cap_bldgs)
                widths[-1] = round(17.0 - sum(widths[:-1]), 2)
                _add_styled_table(doc, cap_headers, cap_table_rows, widths)

        if partners:
            _add_styled_table(
                doc,
                ["跨城驻场企业", "驻场园区", "注册城 → 驻场城", "驻场性质", "园区实际驻场地址"],
                [
                    [
                        p.get("enterprise", "-"),
                        p.get("building", "-"),
                        f"{p.get('reg_city', '-')} → {p.get('office_city', '-')}",
                        p.get("role_hint", "-"),
                        p.get("office_address", "-"),
                    ]
                    for p in partners[:10]
                ],
                [3.8, 2.5, 2.6, 2.7, 5.4],
            )
        if siblings:
            _add_styled_table(
                doc,
                ["所在园区", "同楼关联聚类依据", "主体数", "关联主体清单"],
                [[s.get("building", "-"), s.get("basis", "-"), f"{s.get('member_count', 0)} 家", s.get("members", "-")] for s in siblings[:6]],
                [2.8, 4.2, 1.5, 8.5],
            )

    # Chapter 4: Dual-Track Risk & Tenant Probes
    t_probes = list(forensics.get("tenant_probes") or [])
    if t_probes or dual:
        _add_dual_track_risk_block(
            doc,
            dual,
            t_probes,
            heading=_next_h("重点租户司法记录与招投标情况"),
            single_building=False,
        )

    # Chapter 5: Site-Selection Verdict & Commercial Action Playbooks
    leads = list(forensics.get("expansion_and_relocation_leads") or [])
    playbooks = list(forensics.get("scenario_playbooks") or [])
    _add_playbooks_and_leads_block(
        doc,
        heading=_next_h("选址比较与招商建议"),
        subtitle="结合对标载体含金量、外溢招商窗口与驻楼租户特征，输出面向选址方、招商方与 B2B BD 的可执行建议",
        leads=leads,
        playbooks=playbooks,
    )

    _add_bottom_appendices(doc, payload, mode="building_compare")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))
    return output_path


# --------------------------------------------------------------------------- #
# Mode 2: enterprise (办公网点与园区布局专报)
# --------------------------------------------------------------------------- #

def build_enterprise_docx(
    payload: Mapping[str, Any],
    output_path: pathlib.Path,
    *,
    cockpit_html: str,
) -> pathlib.Path:
    ctx = _extract_common_context(payload, "enterprise")
    meta = DOCX_MODE_META["enterprise"]
    core, kpis, fkpis = ctx["core"], ctx["kpis"], ctx["fkpis"]
    forensics = ctx["forensics"]
    swept, residents, offices = ctx["swept"], ctx["residents"], ctx["offices"]
    dual = ctx["dual"]
    subject_name = ctx["subject_name"]
    aff_exp = core.get("affiliate_expansion") if isinstance(core.get("affiliate_expansion"), Mapping) else {}
    aff_enabled = bool(aff_exp.get("probed"))

    doc = _init_a4_doc(subject_name, meta["docx_prefix"])

    kpi_rows: List[List[str]] = [
        ["主主体直属办公网点", f"{kpis.get('office_sample_count', len(offices))} 处", f"实际办公 {kpis.get('actual_office_count', 0)} 处 · 工商注册挂靠 {kpis.get('reg_office_count', 0)} 处"],
        ["全国城市 / 省份分布", f"{kpis.get('city_count', 0)} 城 / {kpis.get('province_count', 0)} 省", "主主体独立口径空间分布"],
    ]
    if aff_enabled:
        kpi_rows.append([
            "全资运营子公司穿透补全",
            f"+{aff_exp.get('added_office_records', 0)} 处（穿透 {aff_exp.get('probed_subsidiaries_count', 0)} 家）",
            f"净增 {len(aff_exp.get('net_new_cities') or [])} 城 / {len(aff_exp.get('net_new_buildings') or [])} 栋楼宇（已过滤控股壳 {aff_exp.get('wholly_shells_filtered', 0)} 家）",
        ])
    kpi_rows.extend([
        ["深度画像关联楼宇/园区", f"{kpis.get('swept_building_count', len(swept))} 栋", f"累计入驻 {_fmt_int(kpis.get('swept_total_enterprises', 0))} 家 · 高企 {fkpis.get('elite_high_tech_total', 0)} · 专精特新 {fkpis.get('elite_giant_total', 0)}"],
        ["同楼宇可拜访企业名录", f"{kpis.get('swept_resident_count', len(residents))} 家", f"含跨城驻场生态伙伴 {fkpis.get('onsite_partner_count', 0)} 家"],
        ["重点租户司法记录", f"核查 {fkpis.get('probed_tenants', 0)} 家（风险预警 {fkpis.get('high_risk_tenants', 0)} · 标讯活跃 {fkpis.get('active_bid_tenants', 0)}）", str(dual.get("verdict") or "已核查的公开资料中未发现相关记录")],
    ])
    _add_cover_page(
        doc,
        cover_tag=meta["cover_tag"],
        title=subject_name,
        subtitle=meta["subtitle"],
        meta_line=f"生成日期：{ctx['gen_date']} ｜ 数据模式：{'样例演练' if ctx['is_dry'] else '公开数据实采'} ｜ 覆盖城市：{kpis.get('city_count', 0)} 城",
        kpi_rows=kpi_rows,
    )

    ch = 0
    cn = ["一", "二", "三", "四", "五", "六", "七", "八"]

    def _next_h(title: str) -> str:
        nonlocal ch
        lbl = f"{cn[ch]}、{title}" if ch < len(cn) else f"{ch + 1}、{title}"
        ch += 1
        return lbl

    # Chapter 1: Enterprise Own Office Locations & Substance Check
    model = ctx["model"]
    city_stats = list(model.get("city_stats") or [])
    shell_risk = forensics.get("offsite_and_shell_risk") if isinstance(forensics.get("offsite_and_shell_risk"), Mapping) else {}
    if offices or city_stats or shell_risk:
        _add_section_heading(
            doc,
            _next_h("主主体直属办公网点清单与实体核验"),
            f"核查目标企业直属办公地址 {len(offices)} 处、覆盖 {len(city_stats)} 城，区分实际办公入驻与工商注册挂靠",
        )
        if shell_risk:
            tone = "warn" if str(shell_risk.get("risk_level") or "") == "中关注" else "ok"
            _add_callout(
                doc,
                f"注册地址与实际办公地址核对：{shell_risk.get('verdict', '-')}（{shell_risk.get('layout_pattern', '-')} ｜ {shell_risk.get('reg_activity_note', '-')}）",
                str(shell_risk.get("note") or "-"),
                tone=tone,
            )
        if offices:
            _add_styled_table(
                doc,
                ["#", "所在城市/区县", "所在楼宇", "详细办公地址", "入驻分类", "地址来源"],
                [
                    [
                        str(o.get("index", i)),
                        f"{o.get('city', '-')}·{o.get('district', '-')}",
                        o.get("building_name", "-"),
                        o.get("address", "-"),
                        o.get("settle_class", "-"),
                        o.get("source_type", "-"),
                    ]
                    for i, o in enumerate(offices[:30], start=1)
                ],
                [1.0, 2.4, 3.0, 6.0, 2.4, 2.2],
            )
        if city_stats:
            _add_styled_table(
                doc,
                ["排名", "城市", "直属网点数", "说明"],
                [[str(i), c.get("name", "-"), _fmt_int(c.get("value", 0)), "主主体全国城市统计口径"] for i, c in enumerate(city_stats[:12], start=1)],
                [1.4, 4.4, 2.8, 8.4],
            )

    # Chapter 2: Embedded High-DPI Maps & Charts
    _add_charts_chapter(
        doc,
        _next_h("全国办公空间热力图与多维可视化图谱"),
        "离线矢量预渲染双层全国办公热力底图与城市分布、入驻结构及关联园区迁移年鉴图谱",
        cockpit_html,
        max_figs=5,
    )

    # Chapter 3: Wholly-Owned Operating Subsidiaries Spatial Penetration
    sub_profiles = list(aff_exp.get("subsidiary_profiles") or []) if aff_enabled else []
    if sub_profiles:
        net_cities = list(aff_exp.get("net_new_cities") or [])
        net_blds = list(aff_exp.get("net_new_buildings") or [])
        _add_section_heading(
            doc,
            _next_h("全资运营子公司空间穿透与集团网点补全"),
            f"扫描对外投资 {aff_exp.get('total_invest_scanned', 0)} 条，穿透 {len(sub_profiles)} 家存续全资运营主体（已剔除控股壳 {aff_exp.get('wholly_shells_filtered', 0)} 家），净增 {len(net_cities)} 城 / {len(net_blds)} 栋楼宇",
        )
        if net_cities or net_blds:
            c_txt = "、".join(net_cities[:18]) + (f" 等 {len(net_cities)} 城" if len(net_cities) > 18 else "")
            b_txt = "、".join(net_blds[:10]) + (f" 等 {len(net_blds)} 栋" if len(net_blds) > 10 else "")
            _add_callout(
                doc,
                "集团全资运营主体净新增覆盖版图（与母体直属口径严格分层）",
                f"净新增城市（{len(net_cities)} 座）：{c_txt or '-'}。净新增楼宇/产业园（{len(net_blds)} 栋）：{b_txt or '-'}。",
                tone="accent",
            )
        _add_styled_table(
            doc,
            ["全资运营子公司", "持股", "成立日期", "注册资本", "网点数", "覆盖城市与代表楼宇/地址"],
            [
                [
                    s.get("name", "-"),
                    s.get("ratio") or "100%",
                    s.get("found_date") or "-",
                    s.get("reg_capital") or "-",
                    str(s.get("office_records", 0)),
                    "；".join(
                        bit for bit in (
                            f"城市：{'、'.join((s.get('cities') or [])[:6])}" + (f" 等{len(s.get('cities') or [])}城" if len(s.get("cities") or []) > 6 else "") if s.get("cities") else "",
                            f"净增楼宇：{'、'.join((s.get('net_new_buildings') or [])[:4])}" if s.get("net_new_buildings") else "",
                            f"地址：{s.get('sample_address')}" if s.get("sample_address") not in (None, "", "-") else "",
                        ) if bit
                    ) or "-",
                ]
                for s in sub_profiles[:12]
            ],
            [3.8, 1.3, 2.0, 2.3, 1.4, 6.2],
        )

    # Chapter 4: Associated Campus/Building Prestige & Industry Ecology
    p_profiles = list(forensics.get("building_prestige_profiles") or [])
    ind_rows = list(forensics.get("industry_clusters") or [])
    if p_profiles or ind_rows:
        _add_section_heading(
            doc,
            _next_h("关联办公楼宇/园区含金量与行业生态"),
            f"穿透企业所在 {len(p_profiles)} 栋核心楼宇/园区的硬件条件、榜单名企密度、近3年迁移走势与行业集聚特征",
        )
        if p_profiles:
            _add_styled_table(
                doc,
                ["关联楼宇/园区", "楼宇参考等级", "高企/专精/500强", "高资本 / 成熟度", "近 3 年迁移趋势", "商办硬件与商圈"],
                [
                    [
                        f"{p.get('building', '-')}（{p.get('property_type', '-')}）",
                        p.get("prestige_tier", "-"),
                        f"高企 {p.get('high_tech_count', 0)} / 专精 {p.get('giant_count', 0)} / 500强 {p.get('top500_count', 0)}",
                        f"{p.get('high_capital_ratio', '-')} / {p.get('mature_tenant_ratio', '-')}",
                        f"{p.get('yearbook_trend', '-')}（{p.get('yearbook_series', '-')}）",
                        p.get("hardware_spec", "-"),
                    ]
                    for p in p_profiles
                ],
                [2.8, 2.2, 2.4, 2.2, 3.0, 4.4],
            )
        if ind_rows:
            _add_styled_table(
                doc,
                ["同楼一级行业大类", "实际办公数", "工商注册数", "占比推算与锚定标识"],
                [
                    [x.get("industry", "-"), _fmt_int(x.get("office_count", 0)), _fmt_int(x.get("reg_count", 0)), x.get("share_hint", "-")]
                    for x in ind_rows[:8]
                ],
                [5.6, 2.4, 2.4, 6.6],
            )

    # Chapter 5: Onsite Ecosystem Partners, Resident Directory & Risk Dual-Track
    partners = list(forensics.get("onsite_ecosystem_partners") or [])
    t_probes = list(forensics.get("tenant_probes") or [])
    siblings = list(forensics.get("sibling_clusters") or [])
    if partners or residents or siblings:
        _add_section_heading(
            doc,
            _next_h("同楼宇生态伙伴、驻楼名录与集团实体聚类"),
            "识别常驻目标企业园区的异地生态/外包伙伴，并输出已隔离集团内部主体的驻楼精选名录",
        )
        if partners:
            _add_styled_table(
                doc,
                ["异地驻场生态伙伴", "驻场园区", "注册城 → 驻场城", "驻场性质", "园区实际驻场地址"],
                [
                    [
                        p.get("enterprise", "-"),
                        p.get("building", "-"),
                        f"{p.get('reg_city', '-')} → {p.get('office_city', '-')}",
                        p.get("role_hint", "-"),
                        p.get("office_address", "-"),
                    ]
                    for p in partners[:10]
                ],
                [3.8, 2.5, 2.6, 2.7, 5.4],
            )
        if siblings:
            _add_styled_table(
                doc,
                ["所在楼宇", "关联聚类依据", "主体数", "同楼关联实体清单"],
                [[s.get("building", "-"), s.get("basis", "-"), f"{s.get('member_count', 0)} 家", s.get("members", "-")] for s in siblings[:6]],
                [2.8, 4.2, 1.5, 8.5],
            )
        if residents:
            actual_first = sorted(residents, key=lambda r: (0 if r.get("settle_class") == "实际办公入驻" else 1, int(r.get("index") or 9999)))
            _add_styled_table(
                doc,
                ["#", "同楼宇驻楼企业", "所在楼宇", "入驻分类", "实际入驻地址"],
                [
                    [
                        str(i),
                        f"{r.get('enterprise', '-')}" + ("（异地驻场）" if r.get("is_cross_city_onsite") else ""),
                        r.get("building_name", "-"),
                        r.get("settle_class", "-"),
                        r.get("office_address") or r.get("reg_address") or "-",
                    ]
                    for i, r in enumerate(actual_first[:18], start=1)
                ],
                [1.0, 4.2, 2.8, 2.2, 6.8],
            )

    if t_probes or dual:
        _add_dual_track_risk_block(
            doc,
            dual,
            t_probes,
            heading=_next_h("重点租户司法记录与招投标情况"),
            single_building=False,
        )

    leads = list(forensics.get("expansion_and_relocation_leads") or [])
    playbooks = list(forensics.get("scenario_playbooks") or [])
    _add_playbooks_and_leads_block(
        doc,
        heading=_next_h("空间扩张先导观察与业务跟进建议"),
        subtitle="整合招聘先导扩张点、关联园区外溢线索与同楼宇大客户生态切入路径",
        leads=leads,
        playbooks=playbooks,
    )

    _add_bottom_appendices(doc, payload, mode="enterprise")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))
    return output_path


# --------------------------------------------------------------------------- #
# Mode 3: building (单楼宇深度体检与走访专报)
# --------------------------------------------------------------------------- #

def build_single_building_docx(
    payload: Mapping[str, Any],
    output_path: pathlib.Path,
    *,
    cockpit_html: str,
) -> pathlib.Path:
    ctx = _extract_common_context(payload, "building")
    meta = DOCX_MODE_META["building"]
    kpis, fkpis = ctx["kpis"], ctx["fkpis"]
    forensics = ctx["forensics"]
    swept, residents = ctx["swept"], ctx["residents"]
    dual = ctx["dual"]
    subject_name = ctx["subject_name"]
    b0 = swept[0] if swept else {}
    p0 = (forensics.get("building_prestige_profiles") or [{}])[0]
    v0 = (forensics.get("vacancy_and_risk") or [{}])[0]

    doc = _init_a4_doc(subject_name, meta["docx_prefix"])

    kpi_rows = [
        ["载体属性与楼宇参考等级", _clean_text(p0.get("prestige_tier") or b0.get("property_type")), f"物业类型：{_clean_text(b0.get('property_type'))} ｜ 均租：{_clean_text(b0.get('avg_rent_price'))} ｜ 物业费：{_clean_text(b0.get('property_costs'))}"],
        ["公开入驻企业 / 实际办公", f"{_fmt_int(b0.get('total_enterprises') or kpis.get('swept_total_enterprises', 0))} / {_fmt_int(b0.get('office_settle_count') or kpis.get('swept_actual_office_total', 0))} 家", f"实驻率 {_clean_text(v0.get('actual_office_ratio'))} ｜ {_clean_text(v0.get('abnormal_or_inactive_hint'))}"],
        ["榜单科创名企密度", f"高企 {p0.get('high_tech_count', fkpis.get('elite_high_tech_total', 0))} · 专精特新 {p0.get('giant_count', fkpis.get('elite_giant_total', 0))}", f"500强/独角兽 {p0.get('top500_count', 0)} 家 ｜ 行业 CR3：{_clean_text(fkpis.get('industry_cr3_pct'))}"],
        ["资本实力与租户成熟度", f"高资本 {_clean_text(p0.get('high_capital_ratio'))} / 成熟 {_clean_text(p0.get('mature_tenant_ratio'))}", "≥1000万注册资本占比与成立≥5年成熟企业占比"],
        ["近 3 年企业迁移趋势", _clean_text(p0.get("yearbook_trend")), _clean_text(p0.get("yearbook_series") or v0.get("yearbook_net_flow"))],
        ["驻楼走访名录与风控核查", f"名录 {len(residents)} 家 · 核查 {fkpis.get('probed_tenants', 0)} 家", f"当前风险预警 {fkpis.get('high_risk_tenants', 0)} 家 · 标讯活跃 {fkpis.get('active_bid_tenants', 0)} 家（{dual.get('verdict', '已核查的公开资料中未发现相关记录')}）"],
    ]
    _add_cover_page(
        doc,
        cover_tag=meta["cover_tag"],
        title=subject_name,
        subtitle=meta["subtitle"],
        meta_line=f"生成日期：{ctx['gen_date']} ｜ 数据模式：{'样例演练' if ctx['is_dry'] else '公开数据实采'} ｜ 评级：{_clean_text(p0.get('prestige_tier'))}",
        kpi_rows=kpi_rows,
    )

    ch = 0
    cn = ["一", "二", "三", "四", "五", "六", "七", "八"]

    def _next_h(title: str) -> str:
        nonlocal ch
        lbl = f"{cn[ch]}、{title}" if ch < len(cn) else f"{ch + 1}、{title}"
        ch += 1
        return lbl

    # Chapter 1: Hardware Profile, Asset Health & Multi-Year Yearbook Migration
    _add_section_heading(
        doc,
        _next_h("商办硬件参数、存续健康度与近 5 年迁移年鉴"),
        "全面体检目标楼宇/园区的物理载体配置、租金物业成本、经营存续状态及年度迁入迁出动态",
    )
    if b0:
        hw_rows = [
            ["楼宇/园区名称", b0.get("estate_name", "-"), "物业类型", b0.get("property_type", "-")],
            ["所在城市 / 商圈", f"{b0.get('city', '-')} · {b0.get('business_circle', '-')}", "详细地址", b0.get("address", "-")],
            ["在租均价", b0.get("avg_rent_price", "-"), "物业费标准", b0.get("property_costs", "-")],
            ["建筑面积", b0.get("building_area", "-"), "竣工时间", b0.get("completion_time", "-")],
            ["总楼层 / 电梯数", f"{b0.get('total_layers', '-')} / {b0.get('lift_quantity', '-')}", "车位配置", b0.get("parking_spaces", "-")],
            ["开发商", b0.get("developer", "-"), "物业公司", b0.get("property_company", "-")],
            ["入驻总数 / 实驻 / 注册", f"{_fmt_int(b0.get('total_enterprises'))} / {_fmt_int(b0.get('office_settle_count'))} / {_fmt_int(b0.get('reg_settle_count'))}", "存续办公 / 异常经营", f"{_fmt_int(b0.get('office_active_count'))} / {_fmt_int(b0.get('abnormal_count'))}"],
        ]
        if b0.get("honor_aliases") not in (None, "", "-"):
            hw_rows.append(["园区荣誉/资质抬头", b0.get("honor_aliases", "-"), "楼宇参考等级", p0.get("prestige_tier", "-")])
        _add_styled_table(doc, ["硬件/运营参数", "数值详情", "硬件/运营参数", "数值详情"], hw_rows, [3.0, 5.5, 3.0, 5.5])

    if v0:
        tone = "warn" if ("预警" in str(v0.get("risk_level") or "") or "关注" in str(v0.get("risk_level") or "")) else "ok"
        _add_callout(
            doc,
            f"企业存续及办公情况：{v0.get('risk_level', '-')}（实驻占比 {v0.get('actual_office_ratio', '-')}）",
            f"{_clean_text(v0.get('abnormal_or_inactive_hint'))}。近 3 年迁移轨迹：{_clean_text(v0.get('yearbook_net_flow'))}。",
            tone=tone,
        )

    yb = list(b0.get("yearbook") or [])
    if yb:
        recent_yb = yb[-6:]
        _add_styled_table(
            doc,
            ["年份", "新增设立", "迁入企业", "迁出企业", "灭失企业", "年度迁移净流向判断"],
            [
                [
                    str(r.get("year", "-")),
                    _fmt_int(r.get("found_count")) if r.get("found_count") is not None else "-",
                    _fmt_int(r.get("settle_in_count")) if r.get("settle_in_count") is not None else "-",
                    _fmt_int(r.get("move_out_count")) if r.get("move_out_count") is not None else "-",
                    _fmt_int(r.get("loss_count")) if r.get("loss_count") is not None else "-",
                    _format_yearbook_net(r),
                ]
                for r in recent_yb
            ],
            [2.0, 2.2, 2.2, 2.2, 2.2, 6.2],
        )

    # Chapter 2: High-DPI Embedded Audit Charts
    _add_charts_chapter(
        doc,
        _next_h("楼宇租户结构与迁移趋势可视化图谱"),
        "离线矢量预渲染四维体检图谱：驻楼一级行业集群、榜单名企密度、注册资本分层与历年迁移年鉴",
        cockpit_html,
        max_figs=4,
    )

    # Chapter 3: Industry Distribution, Honor Enterprises & Capital/Duration Tiers
    ind_rows = list(forensics.get("industry_clusters") or [])
    list_ents = [x for x in (b0.get("list_enterprises") or []) if int(x.get("office_count") or 0) > 0 or int(x.get("reg_count") or 0) > 0]
    cap_dist = list(b0.get("capital_distribution") or [])
    dur_dist = list(b0.get("duration_distribution") or [])
    if ind_rows or list_ents or cap_dist or dur_dist:
        _add_section_heading(
            doc,
            _next_h("租户行业分布、榜单名企矩阵与资本/年限分层"),
            f"主力锚定行业：{_clean_text(fkpis.get('anchor_industry'))}（CR3 {_clean_text(fkpis.get('industry_cr3_pct'))}）",
        )
        if ind_rows:
            _add_styled_table(
                doc,
                ["一级行业大类", "实际办公数", "工商注册数", "占比推算与锚定标识"],
                [
                    [x.get("industry", "-"), _fmt_int(x.get("office_count", 0)), _fmt_int(x.get("reg_count", 0)), x.get("share_hint", "-")]
                    for x in ind_rows[:10]
                ],
                [5.6, 2.4, 2.4, 6.6],
            )
        if list_ents:
            top_el = sorted(list_ents, key=lambda x: -max(int(x.get("office_count") or 0), int(x.get("reg_count") or 0)))[:12]
            _add_styled_table(
                doc,
                ["榜单/资质类型", "实际办公数", "工商注册数", "累计统计口径"],
                [
                    [
                        x.get("name", "-"),
                        _fmt_int(x.get("office_count", 0)),
                        _fmt_int(x.get("reg_count", 0)),
                        _fmt_int(x.get("total_count", int(x.get("office_count") or 0) + int(x.get("reg_count") or 0))),
                    ]
                    for x in top_el
                ],
                [6.2, 3.6, 3.6, 3.6],
            )
        if cap_dist or dur_dist:
            tier_rows: List[List[str]] = []
            for x in cap_dist:
                tier_rows.append(["注册资本分层", str(x.get("name") or "-"), _fmt_int(x.get("office_count", 0)), _fmt_int(x.get("total_count", 0))])
            for x in dur_dist:
                tier_rows.append(["成立年限分层", str(x.get("name") or "-"), _fmt_int(x.get("office_count", 0)), _fmt_int(x.get("total_count", 0))])
            _add_styled_table(
                doc,
                ["分层维度", "区间档位", "实际办公数", "全楼总计"],
                tier_rows,
                [3.8, 5.2, 4.0, 4.0],
            )

    # Chapter 4: Dual-Track Risk & Probed Tenants + Sibling Clusters
    t_probes = list(forensics.get("tenant_probes") or [])
    siblings = list(forensics.get("sibling_clusters") or [])
    if t_probes or dual:
        _add_dual_track_risk_block(
            doc,
            dual,
            t_probes,
            heading=_next_h("重点租户司法记录与招投标情况"),
            single_building=True,
        )
    if siblings:
        _add_styled_table(
            doc,
            ["所在楼宇", "同楼关联聚类依据", "主体数", "同楼关联实体清单"],
            [[s.get("building", "-"), s.get("basis", "-"), f"{s.get('member_count', 0)} 家", s.get("members", "-")] for s in siblings[:6]],
            [2.8, 4.2, 1.5, 8.5],
        )

    # Chapter 5: Top Resident Enterprises & Prioritized Sweep/Visit Action Plan
    if residents:
        actual_first = sorted(residents, key=lambda r: (0 if r.get("settle_class") == "实际办公入驻" else 1, int(r.get("index") or 9999)))
        _add_section_heading(
            doc,
            _next_h(f"重点驻楼企业精选走访名录（前 {min(25, len(actual_first))} 家）"),
            f"共采得 {len(residents)} 家驻楼企业（完整可筛选名录见配套 Excel 台账），本表按实际办公优先排序",
        )
        _add_styled_table(
            doc,
            ["#", "驻楼企业名称", "入驻分类", "所属行业", "实际入驻 / 注册地址"],
            [
                [
                    str(i),
                    f"{r.get('enterprise', '-')}" + ("（异地驻场）" if r.get("is_cross_city_onsite") else ""),
                    r.get("settle_class", "-"),
                    r.get("industry", "-"),
                    r.get("office_address") or r.get("reg_address") or "-",
                ]
                for i, r in enumerate(actual_first[:25], start=1)
            ],
            [1.0, 4.6, 2.3, 2.3, 6.8],
        )

    leads = list(forensics.get("expansion_and_relocation_leads") or [])
    playbooks = list(forensics.get("scenario_playbooks") or [])
    _add_playbooks_and_leads_block(
        doc,
        heading=_next_h("整栋楼精准走访与分层运营行动方案"),
        subtitle="按租户风控状态、标讯活跃度与园区景气周期制定差异化拜访与招商运营排期",
        leads=leads,
        playbooks=playbooks,
    )

    _add_bottom_appendices(doc, payload, mode="building")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))
    return output_path


# --------------------------------------------------------------------------- #
# Mode 4: region_scan (区域载体筛选与园区评估专报)
# --------------------------------------------------------------------------- #

def build_region_scan_docx(
    payload: Mapping[str, Any],
    output_path: pathlib.Path,
    *,
    cockpit_html: str,
) -> pathlib.Path:
    ctx = _extract_common_context(payload, "region_scan")
    meta = DOCX_MODE_META["region_scan"]
    core, kpis, fkpis = ctx["core"], ctx["kpis"], ctx["fkpis"]
    forensics = ctx["forensics"]
    swept, residents = ctx["swept"], ctx["residents"]
    dual = ctx["dual"]
    subject_name = ctx["subject_name"]
    rf = core.get("region_funnel") if isinstance(core.get("region_funnel"), Mapping) else {}
    cand_rows = list(core.get("building_query") or [])
    reg_tot = int(rf.get("region_total") or len(cand_rows))
    cand_n = int(rf.get("candidate_pool_count") or len(cand_rows))
    dist_n = int(rf.get("district_count") or 0)

    doc = _init_a4_doc(subject_name, meta["docx_prefix"])

    kpi_rows = [
        ["区域在册同类型载体总量", f"{reg_tot:,} 个", "目标城市/区域全部在册匹配载体基数"],
        ["多维优选去重载体池", f"{cand_n} 个（覆盖 {dist_n} 区县）", f"≥500家旗舰园 {rf.get('scale_500_plus_count', 0)} 个 · ≥100家高密度园 {rf.get('scale_100_plus_count', 0)} 个"],
        ["重点核查的楼宇", f"{kpis.get('swept_building_count', len(swept))} 栋", f"覆盖公开入驻 {_fmt_int(kpis.get('swept_total_enterprises', 0))} 家 · 实际办公 {_fmt_int(kpis.get('swept_actual_office_total', 0))} 家"],
        ["标杆载体科创名企密度", f"高企 {fkpis.get('elite_high_tech_total', 0)} · 专精特新 {fkpis.get('elite_giant_total', 0)}", f"主力锚定：{_clean_text(fkpis.get('anchor_industry'))}（CR3 {_clean_text(fkpis.get('industry_cr3_pct'))}）"],
        ["已采驻楼走访名录", f"{kpis.get('swept_resident_count', len(residents))} 家", f"含跨城驻场生态伙伴 {fkpis.get('onsite_partner_count', 0)} 家（完整名录见 Excel 台账）"],
        ["重点驻楼租户风控与标讯", f"核查 {fkpis.get('probed_tenants', 0)} 家（风险预警 {fkpis.get('high_risk_tenants', 0)} · 标讯活跃 {fkpis.get('active_bid_tenants', 0)}）", str(dual.get("verdict") or "已核查的公开资料中未发现相关记录")],
    ]
    _add_cover_page(
        doc,
        cover_tag=meta["cover_tag"],
        title=subject_name,
        subtitle=meta["subtitle"],
        meta_line=f"生成日期：{ctx['gen_date']} ｜ 数据模式：{'样例演练' if ctx['is_dry'] else '公开数据实采'} ｜ 区域在册载体：{reg_tot:,} 个",
        kpi_rows=kpi_rows,
    )

    ch = 0
    cn = ["一", "二", "三", "四", "五", "六", "七", "八"]

    def _next_h(title: str) -> str:
        nonlocal ch
        lbl = f"{cn[ch]}、{title}" if ch < len(cn) else f"{ch + 1}、{title}"
        ch += 1
        return lbl

    # Chapter 1: District Funnel & Candidate Parks Ranked Scorecard
    dist_list = list(rf.get("district_distribution") or [])
    if dist_list or cand_rows:
        _add_section_heading(
            doc,
            _next_h("区域载体空间分布漏斗与候选园区排行榜"),
            f"按「在册 {reg_tot:,} → 优选去重 {cand_n} → 头部深度体检 {len(swept)}」三级漏斗锁定重点区县与高规模产业载体",
        )
        if dist_list:
            _add_styled_table(
                doc,
                ["所在区县", "优选载体数", "累计入驻企业数", "区域代表头部载体"],
                [
                    [
                        d.get("district", "-"),
                        f"{d.get('carrier_count', 0)} 个",
                        f"{_fmt_int(d.get('enterprise_sum', 0))} 家",
                        d.get("top_carrier", "-"),
                    ]
                    for d in dist_list[:12]
                ],
                [3.2, 2.6, 3.4, 7.8],
            )
        if cand_rows:
            _add_styled_table(
                doc,
                ["排名", "候选楼宇/园区名称", "所在区县", "类型", "入驻企业数", "深度体检状态与详细地址"],
                [
                    [
                        str(idx),
                        c.get("楼宇名称", "-"),
                        c.get("所在区县", "-"),
                        c.get("楼宇类型", "-"),
                        str(c.get("入驻企业数", "-")),
                        f"[{c.get('深度体检状态', '候选名录')}] {c.get('楼宇地址', '-')}",
                    ]
                    for idx, c in enumerate(cand_rows[:25], start=1)
                ],
                [1.1, 3.8, 2.0, 1.6, 2.0, 6.5],
            )

    # Chapter 2: High-DPI Embedded Regional Benchmark Charts
    _add_charts_chapter(
        doc,
        _next_h("区域标杆园区多维可视化图谱"),
        "离线矢量预渲染头部标杆园区体量横向对比、一级行业集群、榜单名企密度、注册资本结构与迁移趋势",
        cockpit_html,
        max_figs=5,
    )

    # Chapter 3: Deep-Swept Benchmark Parks Scorecard PK Matrix
    cmp_rows = list(forensics.get("building_comparison") or [])
    vac_rows = list(forensics.get("vacancy_and_risk") or [])
    if cmp_rows:
        _add_section_heading(
            doc,
            _next_h(f"头部 {len(cmp_rows)} 栋标杆园区深度评分对标矩阵"),
            "横向对比区域头部产业园在科创密度、入驻规模、实驻率、成本水平与近3年净流向上的梯队分化",
        )
        _add_styled_table(
            doc,
            ["标杆园区名称", "楼宇参考等级", "入驻总数 / 实驻", "高企/专精/500强", "高资本 / 成熟度", "均租 / 物业费", "近 3 年迁移趋势", "对标亮点"],
            [
                [
                    r.get("building", "-"),
                    r.get("prestige_tier", "-"),
                    f"{_fmt_int(r.get('total_enterprises', 0))} / {_fmt_int(r.get('office_settle_count', 0))}（{r.get('actual_office_ratio', '-')}）",
                    f"高企 {r.get('high_tech_count', 0)} / 专精 {r.get('giant_count', 0)} / 500强 {r.get('top500_count', 0)}",
                    f"{r.get('high_capital_ratio', '-')} / {r.get('mature_tenant_ratio', '-')}",
                    f"{r.get('avg_rent_price', '-')} / {r.get('property_costs', '-')}",
                    f"{r.get('yearbook_trend', '-')}（{r.get('yearbook_series', '-')}）",
                    r.get("highlight_text", "-"),
                ]
                for r in cmp_rows
            ],
            [2.6, 2.1, 2.2, 2.1, 1.9, 1.9, 2.3, 1.9],
        )
    if vac_rows:
        _add_styled_table(
            doc,
            ["标杆园区", "风险/景气定级", "实驻率与存续健康度", "近 3 年迁入迁出动态"],
            [
                [
                    v.get("building", "-"),
                    v.get("risk_level", "-"),
                    f"实驻 {v.get('actual_office_ratio', '-')} ｜ {v.get('abnormal_or_inactive_hint', '-')}",
                    v.get("yearbook_net_flow", "-"),
                ]
                for v in vac_rows
            ],
            [3.0, 2.6, 5.4, 6.0],
        )

    # Chapter 4: Industry Ecology, Onsite Partners & Sibling Clusters
    ind_rows = list(forensics.get("industry_clusters") or [])
    partners = list(forensics.get("onsite_ecosystem_partners") or [])
    siblings = list(forensics.get("sibling_clusters") or [])
    if ind_rows or partners or siblings:
        _add_section_heading(
            doc,
            _next_h("标杆园区产业集聚、跨城驻场生态与同楼聚类"),
            "核查各园区的主要行业、异地驻场企业及同楼关联企业",
        )
        if ind_rows:
            _add_styled_table(
                doc,
                ["一级行业大类", "实际办公数", "工商注册数", "占比推算与锚定标识"],
                [
                    [x.get("industry", "-"), _fmt_int(x.get("office_count", 0)), _fmt_int(x.get("reg_count", 0)), x.get("share_hint", "-")]
                    for x in ind_rows[:10]
                ],
                [5.6, 2.4, 2.4, 6.6],
            )
        if partners:
            _add_styled_table(
                doc,
                ["跨城驻场企业", "驻场园区", "注册城 → 驻场城", "驻场性质", "园区实际驻场地址"],
                [
                    [
                        p.get("enterprise", "-"),
                        p.get("building", "-"),
                        f"{p.get('reg_city', '-')} → {p.get('office_city', '-')}",
                        p.get("role_hint", "-"),
                        p.get("office_address", "-"),
                    ]
                    for p in partners[:10]
                ],
                [3.8, 2.5, 2.6, 2.7, 5.4],
            )
        if siblings:
            _add_styled_table(
                doc,
                ["所在园区", "关联聚类依据", "主体数", "关联实体清单"],
                [[s.get("building", "-"), s.get("basis", "-"), f"{s.get('member_count', 0)} 家", s.get("members", "-")] for s in siblings[:6]],
                [2.8, 4.2, 1.5, 8.5],
            )

    # Chapter 5: Dual-Track Risk, Probed Tenants & Representative Residents
    t_probes = list(forensics.get("tenant_probes") or [])
    if t_probes or dual:
        _add_dual_track_risk_block(
            doc,
            dual,
            t_probes,
            heading=_next_h("重点租户司法记录与招投标情况"),
            single_building=False,
        )

    if residents:
        # Pick balanced actual-office residents across benchmark parks
        by_bldg: Dict[str, List[Mapping[str, Any]]] = {}
        for r in residents:
            bn = str(r.get("building_name") or "-")
            by_bldg.setdefault(bn, []).append(r)
        picked: List[Mapping[str, Any]] = []
        for bn, arr in by_bldg.items():
            arr_sorted = sorted(arr, key=lambda x: (0 if x.get("settle_class") == "实际办公入驻" else 1, int(x.get("index") or 9999)))
            picked.extend(arr_sorted[:4])
        picked = picked[:20]
        _add_section_heading(
            doc,
            _next_h(f"标杆园区代表驻楼企业精选（前 {len(picked)} 家）"),
            f"从全部 {len(residents)} 家已采驻楼企业中按园区均衡抽取实际办公重点样本（完整名录见配套 Excel 台账）",
        )
        _add_styled_table(
            doc,
            ["#", "企业名称", "所在标杆园区", "入驻分类", "实际入驻地址"],
            [
                [
                    str(i),
                    f"{r.get('enterprise', '-')}" + ("（异地驻场）" if r.get("is_cross_city_onsite") else ""),
                    r.get("building_name", "-"),
                    r.get("settle_class", "-"),
                    r.get("office_address") or r.get("reg_address") or "-",
                ]
                for i, r in enumerate(picked, start=1)
            ],
            [1.0, 4.2, 2.8, 2.2, 6.8],
        )

    # Chapter 6: Leasing / BD Targeting Recommendations
    leads = list(forensics.get("expansion_and_relocation_leads") or [])
    playbooks = list(forensics.get("scenario_playbooks") or [])
    _add_playbooks_and_leads_block(
        doc,
        heading=_next_h("区域选址、招商外溢与 B2B 精准拓客方案"),
        subtitle="基于区县集聚梯队、高企密度与外流窗口，为选址决策、园区招商及大客户 BD 提供可执行落地方案",
        leads=leads,
        playbooks=playbooks,
    )

    _add_bottom_appendices(doc, payload, mode="region_scan")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))
    return output_path


# --------------------------------------------------------------------------- #
# Unified Mode Dispatcher
# --------------------------------------------------------------------------- #

def build_mode_docx(
    payload: Mapping[str, Any],
    output_path: pathlib.Path,
    *,
    mode: str,
    cockpit_html: str,
) -> pathlib.Path:
    m = str(mode or "enterprise").strip().lower()
    if m == "building_compare":
        return build_building_compare_docx(payload, output_path, cockpit_html=cockpit_html)
    if m == "building":
        return build_single_building_docx(payload, output_path, cockpit_html=cockpit_html)
    if m == "region_scan":
        return build_region_scan_docx(payload, output_path, cockpit_html=cockpit_html)
    return build_enterprise_docx(payload, output_path, cockpit_html=cockpit_html)
