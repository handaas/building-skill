#!/usr/bin/env python3
"""Excel directory, L3 tenant forensics & optional L4 tenant penetration workbook generator for building-skill."""
from __future__ import annotations

import pathlib
from typing import Any, Dict, List, Mapping

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from building_sweep import build_building_sweep_model

NAVY_FILL = PatternFill("solid", fgColor="0F3A6E")
SUB_FILL = PatternFill("solid", fgColor="1E5A9C")
ZEBRA_FILL = PatternFill("solid", fgColor="F4F8FD")
NOTE_FILL = PatternFill("solid", fgColor="FFFBEB")

TITLE_FONT = Font(name="Microsoft YaHei", size=14, bold=True, color="0F3A6E")
HEADER_FONT = Font(name="Microsoft YaHei", size=10, bold=True, color="FFFFFF")
BODY_FONT = Font(name="Microsoft YaHei", size=10, color="1E293B")
BOLD_FONT = Font(name="Microsoft YaHei", size=10, bold=True, color="0F3A6E")
MUTED_FONT = Font(name="Microsoft YaHei", size=9, color="64748B")

THIN_BORDER = Border(
    left=Side(style="thin", color="CBD5E1"),
    right=Side(style="thin", color="CBD5E1"),
    top=Side(style="thin", color="CBD5E1"),
    bottom=Side(style="thin", color="CBD5E1"),
)


def _style_header(ws, row_idx: int, headers: List[str], fill: PatternFill = NAVY_FILL) -> None:
    ws.row_dimensions[row_idx].height = 26
    for col_idx, text in enumerate(headers, start=1):
        cell = ws.cell(row=row_idx, column=col_idx, value=text)
        cell.font = HEADER_FONT
        cell.fill = fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = THIN_BORDER


def _write_rows(ws, start_row: int, rows: List[List[Any]], *, num_cols: set[int] | None = None) -> int:
    num_cols = num_cols or set()
    cur = start_row
    for r_i, values in enumerate(rows):
        max_lines = 1
        for c_i, val in enumerate(values, start=1):
            cell = ws.cell(row=cur, column=c_i, value=val)
            cell.font = BODY_FONT
            if r_i % 2 == 1:
                cell.fill = ZEBRA_FILL
            cell.border = THIN_BORDER
            if c_i in num_cols and isinstance(val, (int, float)):
                cell.number_format = "#,##0"
                cell.alignment = Alignment(horizontal="right", vertical="center", wrap_text=True)
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            max_lines = max(max_lines, min(4, max(1, (len(str(val or "")) // 26) + 1)))
        ws.row_dimensions[cur].height = max(20, max_lines * 16)
        cur += 1
    return cur


def _set_col_widths(ws, widths: Dict[int, float]) -> None:
    for col_idx, width in widths.items():
        ws.column_dimensions[get_column_letter(col_idx)].width = width


def _add_visit_validation(ws, col_idx: int, start_row: int, end_row: int) -> None:
    if end_row < start_row:
        return
    col_letter = get_column_letter(col_idx)
    dv = DataValidation(
        type="list",
        formula1='"待拜访,已联系,预约拜访,已拜访,暂不跟进"',
        allow_blank=True,
    )
    dv.promptTitle = "拜访跟进状态"
    dv.prompt = "请选择扫楼拜访进度"
    ws.add_data_validation(dv)
    dv.add(f"{col_letter}{start_row}:{col_letter}{end_row}")


def build_building_workbook(payload: Mapping[str, Any], output_path: pathlib.Path) -> pathlib.Path:
    """Create customer-visit & optional office-sweep + L3/L4 forensics directory workbook."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    core = payload.get("core_analysis") or {}
    data_source = payload.get("data_source") or {}
    ds_enabled = data_source.get("enabled_modules") or {}
    forensics = core.get("building_forensics") if isinstance(core.get("building_forensics"), Mapping) else {}
    hygiene = data_source.get("data_hygiene") if isinstance(data_source.get("data_hygiene"), Mapping) else {}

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
        dry_run=bool(data_source.get("dry_run")),
    )
    offices: List[Dict[str, Any]] = list(model.get("office_points") or [])
    residents: List[Dict[str, Any]] = list(model.get("resident_enterprises") or []) if sweep_enabled else []
    swept: List[Dict[str, Any]] = list(model.get("swept_buildings") or []) if sweep_enabled else []
    cities: List[Dict[str, Any]] = list(model.get("city_stats") or [])
    provs: List[Dict[str, Any]] = list(model.get("province_stats") or [])
    relocs: List[Dict[str, Any]] = list(model.get("relocation_signals") or []) if sweep_enabled else []
    offsite = (model.get("offsite_summary") or {}) if sweep_enabled else {}
    fkpis = forensics.get("summary_kpis") if isinstance(forensics.get("summary_kpis"), Mapping) else {}

    wb = Workbook()

    # ------------------------------------------------------------------
    # Sheet 1: 总览与空间分布
    # ------------------------------------------------------------------
    ws1 = wb.active
    ws1.title = "总览与空间分布"
    ws1.views.sheetView[0].showGridLines = True
    _set_col_widths(ws1, {1: 26, 2: 22, 3: 46, 4: 26})
    ws1["A1"] = f"{model.get('subject_name', '目标企业')} · 客户走访与办公空间名录"
    ws1["A1"].font = TITLE_FONT
    ws1.merge_cells("A1:D1")
    ws1.row_dimensions[1].height = 30

    ws1["A2"] = f"生成时间：{data_source.get('generated_at', '-')} | 口径：{model.get('building_scope', '-')} | 状态：{'样例演练' if data_source.get('dry_run') else '真实采集'}"
    ws1["A2"].font = MUTED_FONT
    ws1.merge_cells("A2:D2")

    note_txt = f"合规说明：{model.get('methodology_note', '-')}"
    if hygiene.get("summary_text"):
        note_txt += f" | 首步质检：{hygiene['summary_text']}"
    ws1["A3"] = note_txt
    ws1["A3"].font = BODY_FONT
    ws1["A3"].fill = NOTE_FILL
    ws1["A3"].alignment = Alignment(wrap_text=True, vertical="center")
    ws1.merge_cells("A3:D3")
    ws1.row_dimensions[3].height = 40

    sheet2_title = "企业办公网点与异地搬迁" if sweep_enabled else "企业办公网点清单"
    _style_header(ws1, 5, ["核心指标", "数值", "口径说明", "来源Sheet"])
    off_end = 4 + len(offices)
    res_end = 4 + len(residents)

    off_cnt_f = f"=COUNTA('{sheet2_title}'!B5:B{off_end})" if offices else 0
    off_actual_f = f"=COUNTIF('{sheet2_title}'!G5:G{off_end},\"实际办公入驻\")" if offices else 0

    kpi_rows: List[List[Any]] = [
        ["目标企业办公网点样本数", off_cnt_f, "本次展示的企业自身办公地址记录数", sheet2_title],
        ["实际办公入驻网点数", off_actual_f, "入驻方式明确识别为实际办公入驻（非注册挂靠）", sheet2_title],
        ["覆盖城市数 / 省份数", f"{len(cities)} / {len(provs)}", "城市取全国统计口径；省份取当前样本明细", "总览与空间分布"],
    ]
    if sweep_enabled:
        res_cnt_f = f"=COUNTA('写字楼扫楼企业名录'!E5:E{res_end})" if residents else 0
        res_actual_f = f"=COUNTIF('写字楼扫楼企业名录'!G5:G{res_end},\"实际办公入驻\")" if residents else 0
        kpi_rows.extend([
            ["扫楼目标楼宇数", len(swept), "仅涵盖明细明确ID或用户指定楼宇ID", "楼宇年鉴与生态取证"],
            ["驻楼扫楼目标企业数", res_cnt_f, "扫楼目标楼宇内入驻企业名录总数", "写字楼扫楼企业名录"],
            ["驻楼实际办公企业数", res_actual_f, "优先线下扫楼拜访的高价值目标企业", "写字楼扫楼企业名录"],
            ["L3 主力锚定业态 / CR3", f"{fkpis.get('anchor_industry', '-')} ({fkpis.get('industry_cr3_pct', '-')})", "驻楼行业集中度与同楼关联实体聚类", "楼宇年鉴与生态取证"],
        ])
    if deep_probe_enabled and forensics:
        kpi_rows.append([
            "L4 驻楼企业跨MCP穿透",
            f"已穿透 {fkpis.get('probed_tenants', len(forensics.get('tenant_probes') or []))} 家",
            f"风险预警 {fkpis.get('high_risk_tenants', 0)} 家 ｜ 活跃标讯 {fkpis.get('active_bid_tenants', 0)} 家",
            "驻楼企业风控与标讯穿透(L4)",
        ])
    cur1 = _write_rows(ws1, 6, kpi_rows, num_cols={2})

    ws1.cell(row=cur1 + 1, column=1, value="省市网点分布明细").font = BOLD_FONT
    _style_header(ws1, cur1 + 2, ["级别", "地区名称", "办公地址计数", "说明"], fill=SUB_FILL)
    geo_rows = [["城市(全国统计)", c["name"], c["value"], "企业全国办公地址统计"] for c in cities[:20]]
    geo_rows.extend([["省份(当前样本)", p["name"], p["value"], "当前展示办公地址汇总"] for p in provs[:15]])
    _write_rows(ws1, cur1 + 3, geo_rows or [["-", "暂无分布数据", 0, "-"]], num_cols={3})

    # ------------------------------------------------------------------
    # Sheet 2: 企业办公网点（开启 sweep 时含异地/搬迁子表；关闭时隐藏该子表）
    # ------------------------------------------------------------------
    ws2 = wb.create_sheet(sheet2_title)
    ws2.views.sheetView[0].showGridLines = True
    _set_col_widths(ws2, {1: 7, 2: 34, 3: 12, 4: 14, 5: 24, 6: 18, 7: 16, 8: 14, 9: 14, 10: 24})
    ws2["A1"] = "目标企业办公网点清单与异地/潜在搬迁信号" if sweep_enabled else "目标企业办公网点清单"
    ws2["A1"].font = TITLE_FONT
    ws2.merge_cells("A1:J1")

    _style_header(ws2, 4, ["序号", "办公地址", "城市", "区县", "所在楼宇", "楼宇ID", "入驻分类", "地址来源", "拜访状态", "走访备注"])
    ws2.freeze_panes = "A5"
    if offices:
        cur2 = _write_rows(
            ws2,
            5,
            [
                [o["index"], o["address"], o["city"], o["district"], o["building_name"], o["building_id"], o["settle_class"], o["source_type"], o.get("visit_status", "待拜访"), ""]
                for o in offices
            ],
            num_cols={1},
        )
        _add_visit_validation(ws2, 9, 5, cur2 - 1)
        ws2.auto_filter.ref = f"A4:J{cur2 - 1}"
    else:
        cur2 = _write_rows(ws2, 5, [["-", "暂无办公网点明细", "-", "-", "-", "-", "-", "-", "待拜访", ""]])

    if sweep_enabled:
        off_sub = cur2 + 2
        ws2.cell(row=off_sub, column=1, value="异地办公布局与潜在迁址动向").font = BOLD_FONT
        _style_header(ws2, off_sub + 1, ["类别", "目标城市/区域", "特征/原因", "参考时间", "来源口径", "", "", "", "", ""], fill=SUB_FILL)
        sig_rows: List[List[Any]] = []
        if offsite:
            sig_rows.append([
                "异地办公识别",
                "、".join(offsite.get("active_regions") or []) or "-",
                offsite.get("summary", "-"),
                "-",
                offsite.get("source_tag", "-"),
                "", "", "", "", "",
            ])
        for r in relocs:
            sig_rows.append([
                r.get("signal_type", "潜在迁址"),
                r.get("target_city", "-"),
                r.get("trigger_reason", "-"),
                r.get("reference_date", "-"),
                r.get("source_tag", "-"),
                "", "", "", "", "",
            ])
        _write_rows(ws2, off_sub + 2, sig_rows or [["-", "-", "本次未命中异地办公或潜在迁址记录", "-", "-", "", "", "", "", ""]])

    # ------------------------------------------------------------------
    # Sheet 3 & Sheet 4: STRICTLY omitted when sweep_enabled is False
    # ------------------------------------------------------------------
    if sweep_enabled:
        ws3 = wb.create_sheet("写字楼扫楼企业名录")
        ws3.views.sheetView[0].showGridLines = True
        _set_col_widths(ws3, {1: 7, 2: 24, 3: 18, 4: 24, 5: 30, 6: 14, 7: 16, 8: 28, 9: 28, 10: 14, 11: 22})
        ws3["A1"] = "写字楼扫楼入驻企业拜访名录（单楼默认按预算抓取前页）"
        ws3["A1"].font = TITLE_FONT
        ws3.merge_cells("A1:K1")

        _style_header(ws3, 4, [
            "序号", "所在楼宇", "楼宇ID", "关联依据/口径", "驻楼企业名称", "所属行业",
            "入驻分类", "实际入驻地址", "工商注册地址", "拜访状态", "跟进备注"
        ])
        ws3.freeze_panes = "A5"
        if residents:
            cur3 = _write_rows(
                ws3,
                5,
                [
                    [
                        r["index"], r["building_name"], r["building_id"], r["association_scope"],
                        r["enterprise"], r["industry"], r["settle_class"],
                        r["office_address"], r["reg_address"], r.get("visit_status", "待拜访"), ""
                    ]
                    for r in residents
                ],
                num_cols={1},
            )
            _add_visit_validation(ws3, 10, 5, cur3 - 1)
            ws3.auto_filter.ref = f"A4:K{cur3 - 1}"
        else:
            _write_rows(ws3, 5, [["-", "-", "-", "未指定楼宇ID或办公明细未返回楼宇ID", "暂无扫楼名录", "-", "-", "-", "-", "待拜访", ""]])

        ws4 = wb.create_sheet("楼宇年鉴与生态取证")
        ws4.views.sheetView[0].showGridLines = True
        _set_col_widths(ws4, {1: 24, 2: 18, 3: 16, 4: 16, 5: 22, 6: 22, 7: 28, 8: 22})
        ws4["A1"] = "扫楼楼宇基础参数、历年迁入迁出与 L3 驻楼生态取证"
        ws4["A1"].font = TITLE_FONT
        ws4.merge_cells("A1:H1")

        _style_header(ws4, 4, ["楼宇名称", "楼宇类型", "入驻企业总数", "办公入驻数", "注册入驻数", "在租均价", "开发商 / 物业", "电子围栏中心坐标"])
        b_rows = [
            [
                b["estate_name"], b["property_type"], b["total_enterprises"], b["office_settle_count"],
                b["reg_settle_count"], b["avg_rent_price"], f"{b['developer']} / {b['property_company']}",
                f"{b['fence_center'][0]:.4f}, {b['fence_center'][1]:.4f}" if b.get("fence_center") else "-",
            ]
            for b in swept
        ]
        cur4 = _write_rows(ws4, 5, b_rows or [["暂无扫楼楼宇基础记录", "-", "-", "-", "-", "-", "-", "-"]], num_cols={3, 4, 5})

        # L3 Vacancy & Survival Risk Assessment
        vac_rows = list(forensics.get("vacancy_and_risk") or [])
        if vac_rows:
            vac_start = cur4 + 2
            ws4.cell(row=vac_start, column=1, value="L3 楼宇存续率、空置/异常风险与净流入研判").font = BOLD_FONT
            _style_header(ws4, vac_start + 1, ["楼宇名称", "入驻总数", "实际办公占比(推算)", "存续与异常提示", "最新年鉴净流向", "健康评级", "", ""], fill=SUB_FILL)
            cur4 = _write_rows(
                ws4,
                vac_start + 2,
                [[x["building"], x["total_enterprises"], x["actual_office_ratio"], x["abnormal_or_inactive_hint"], x["yearbook_net_flow"], x["risk_level"], "", ""] for x in vac_rows],
                num_cols={2},
            )

        # L3 Tenant Industry Clusters
        ind_rows = list(forensics.get("industry_clusters") or [])
        if ind_rows:
            ind_start = cur4 + 2
            ws4.cell(row=ind_start, column=1, value=f"L3 驻楼业态聚类与锚定集中度（CR3：{fkpis.get('industry_cr3_pct', '-')}）").font = BOLD_FONT
            _style_header(ws4, ind_start + 1, ["主力行业", "实际办公企业数", "注册入驻企业数", "占比推算与锚定标识", "", "", "", ""], fill=SUB_FILL)
            cur4 = _write_rows(
                ws4,
                ind_start + 2,
                [[x["industry"], x["office_count"], x["reg_count"], x["share_hint"], "", "", "", ""] for x in ind_rows],
                num_cols={2, 3},
            )

        # L3 Same-building Sibling / Related Entity Clusters
        sib_rows = list(forensics.get("sibling_clusters") or [])
        if sib_rows:
            sib_start = cur4 + 2
            ws4.cell(row=sib_start, column=1, value="L3 同楼兄弟/关联实体聚类检测").font = BOLD_FONT
            _style_header(ws4, sib_start + 1, ["所在楼宇", "关联依据", "主体数", "聚类主体清单", "拜访/风控提示", "", "", ""], fill=SUB_FILL)
            cur4 = _write_rows(
                ws4,
                sib_start + 2,
                [[x["building"], x["basis"], x["member_count"], x["members"], x["note"], "", "", ""] for x in sib_rows],
                num_cols={3},
            )

        yb_start = cur4 + 2
        ws4.cell(row=yb_start, column=1, value="楼宇历年企业迁移年鉴").font = BOLD_FONT
        _style_header(ws4, yb_start + 1, ["楼宇名称", "年份", "新增企业数", "迁入企业数", "迁出企业数", "灭失企业数", "备注", ""], fill=SUB_FILL)
        yb_rows = []
        for b in swept:
            for y in b.get("yearbook") or []:
                yb_rows.append([
                    b["estate_name"], y["year"],
                    y.get("found_count") if y.get("found_count") is not None else "-",
                    y.get("settle_in_count") if y.get("settle_in_count") is not None else "-",
                    y.get("move_out_count") if y.get("move_out_count") is not None else "-",
                    y.get("loss_count") if y.get("loss_count") is not None else "-",
                    "保留原始年度口径", "",
                ])
        _write_rows(ws4, yb_start + 2, yb_rows or [["暂无楼宇年鉴记录", "-", "-", "-", "-", "-", "-", ""]], num_cols={3, 4, 5, 6})

    # ------------------------------------------------------------------
    # L4 Sheet: STRICTLY omitted when deep_probe_enabled is False
    # ------------------------------------------------------------------
    if deep_probe_enabled and forensics:
        ws5 = wb.create_sheet("驻楼企业风控与标讯穿透(L4)")
        ws5.views.sheetView[0].showGridLines = True
        _set_col_widths(ws5, {1: 28, 2: 22, 3: 14, 4: 16, 5: 12, 6: 14, 7: 26, 8: 12, 9: 24})
        ws5["A1"] = f"{model.get('subject_name', '目标企业')} · 重点驻楼企业司法风险与标讯活跃度穿透（L4）"
        ws5["A1"].font = TITLE_FONT
        ws5.merge_cells("A1:I1")
        _style_header(ws5, 4, ["穿透企业", "所在楼宇", "入驻分类", "所属行业", "风险分", "风险等级", "司法风险标签", "标讯数", "扫楼优先级提示"])
        ws5.freeze_panes = "A5"
        t_probes = list(forensics.get("tenant_probes") or [])
        if t_probes:
            _write_rows(
                ws5,
                5,
                [
                    [
                        x.get("name"), x.get("building"), x.get("settle_class"), x.get("industry"),
                        x.get("risk_score"), x.get("risk_level"), x.get("risk_flags"),
                        x.get("bid_total"), x.get("sweep_priority"),
                    ]
                    for x in t_probes
                ],
                num_cols={8},
            )
        else:
            _write_rows(ws5, 5, [[f"已穿透 {fkpis.get('probed_tenants', 0)} 家重点主体，暂未检出司法风险红线或招投标活跃线索", "-", "-", "-", "-", "-", "-", 0, "-"]])

    wb.save(output_path)
    return output_path
