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
    dv.prompt = "请选择走访进度"
    ws.add_data_validation(dv)
    dv.add(f"{col_letter}{start_row}:{col_letter}{end_row}")


def _sample_scope(source: Mapping[str, Any]) -> str:
    hygiene = source.get("data_hygiene") or {}
    raw_count = hygiene.get("raw_records")
    clean_count = hygiene.get("clean_records")
    if isinstance(raw_count, int) and isinstance(clean_count, int):
        return f"楼宇及地址原始明细 {raw_count:,} 条，整理后有效明细 {clean_count:,} 条。"
    return ""


def _affiliation_note(note: Any) -> str:
    return (
        str(note or "-")
        .replace("母体直属仅 ", "母公司本级列有 ")
        .replace("，但全资运营子公司穿透出 +", "，全资运营子公司另列 ")
        .replace("真实办公网点（另过滤 ", "办公网点（另排除 ")
    )


def _yearbook_trend(value: str) -> str:
    return {
        "加速净流出（招商挖角/搬迁外溢窗口）": "企业净流出增加",
        "净流出预警": "企业净流出",
        "小幅净流出（存量微调）": "企业小幅净流出",
    }.get(value, value)


def _reference_grade(value: str) -> str:
    # The screening grade alone cannot establish a headquarters or tenancy.
    grade, _, _ = value.partition("·")
    return grade if grade in {"S级", "A级", "B级", "C级"} else value


def _playbook_row(playbook: Mapping[str, Any]) -> list[str]:
    scenario = playbook.get("scenario") or "-"
    title, action = {
        "集团架构穿透与真实总部还原": ("集团办公地址", "走访前可向相关子公司确认总部和异地研发或生产地址。"),
        "B2B 同楼宇精准走访拓客": ("同楼办公企业", None),
        "B2B 整栋楼精准园区走访": ("园区企业走访", None),
        "近 3 年景气周期与空置/招商外溢研判": ("近3年企业迁移与办公情况", "结合企业迁入迁出记录核对实际空置和续租情况。"),
        "跨城驻场企业与楼内大集团集群还原": ("异地注册企业和同楼关联企业", "联系前可核实驻场企业的业务及同楼企业是否由集团统一管理。"),
        "异地驻场外包与生态伙伴发现": ("异地注册的驻场企业", "向驻场企业核实业务范围及园区服务需求。"),
        "多载体横向对标选址与差异化定位": ("园区选址比较", "选址前可比较各园区的实际办公企业数、租金及近期迁入迁出记录。"),
        "驻楼租户违约风控与续租质量监测": ("续租与司法记录核查", "续租前核实相关司法记录状态、租金支付及押金情况。"),
        "商办资产含金量与选址/招商评级": ("楼宇配套与入驻情况", None),
        "商办楼宇配套与入驻企业评估与招商挖角": ("楼宇配套与入驻情况", "比较楼宇的租金、配套和近3年迁入迁出记录，再核实涉及企业的办公需求。"),
        "扩租/迁址与 IT 行政先导商机": ("扩租或迁址线索", "向企业确认招聘地点是否对应新增办公网点及配套需求。"),
    }.get(scenario, (scenario, None))
    evidence = str(playbook.get("signal") or "-")
    evidence = (
        evidence.replace("已对楼内重点实驻租户穿透", "已核查在楼内办公的企业")
        .replace("外部驻楼客源穿透", "已核查非关联驻楼企业")
        .replace("司法风险预警", "有待核实司法记录")
        .replace("科创名企浓度最高", "高新技术及专精特新企业最多")
        .replace("处于加速净流出窗口", "的企业净流出数量增加")
        .replace(" 组同楼关联集团集群", " 组可能有关联的同楼企业")
        .replace("同楼同层/同室聚合", "同层或同室的地址记录")
        .replace("检出 ", "发现 ")
        .replace("捕获 ", "发现 ")
        .replace("空间扩张与搬迁先导线索", "扩租或迁址线索")
        .replace("实体核验定级", "办公网点登记情况为")
    )
    if scenario == "注册地址与实际办公地址核对":
        action = _affiliation_note(playbook.get("action"))
    return [title, playbook.get("audience") or "-", evidence, action or playbook.get("action") or "-"]


def _build_building_mode_workbook(
    payload: Mapping[str, Any],
    output_path: pathlib.Path,
    *,
    model: Mapping[str, Any],
    forensics: Mapping[str, Any],
    deep_probe_enabled: bool,
) -> pathlib.Path:
    """Create clean 4-sheet (or 3-sheet without L4) Building-First Excel workbook with zero enterprise shells."""
    subj = payload.get("subject") or {}
    core = payload.get("core_analysis") or {}
    ds = payload.get("data_source") or {}
    fkpis = forensics.get("summary_kpis") if isinstance(forensics.get("summary_kpis"), Mapping) else {}

    swept = list(model.get("swept_buildings") or [])
    residents = list(model.get("resident_enterprises") or [])
    kpis = model.get("kpis") or {}
    mode = str(subj.get("analysis_mode") or "building")
    rf = core.get("region_funnel") if isinstance(core.get("region_funnel"), Mapping) else {}
    cand_rows = list(core.get("building_query") or [])
    target_name = str(model.get("subject_name") or "目标楼宇")

    wb = Workbook()

    # Sheet 1: 楼宇及园区概况
    ws1 = wb.active
    ws1.title = "楼宇及园区概况"
    ws1.views.sheetView[0].showGridLines = True
    _set_col_widths(ws1, {1: 26, 2: 22, 3: 44, 4: 34})
    title = "园区筛选与企业入驻概况" if mode == "region_scan" else "楼宇配套与企业入驻概况"
    ws1["A1"] = f"{target_name} · {title}"
    ws1["A1"].font = TITLE_FONT
    ws1.merge_cells("A1:D1")
    ws1.row_dimensions[1].height = 30
    status = "演示数据" if ds.get("dry_run") else "查询记录"
    ws1["A2"] = f"生成时间 {ds.get('generated_at', '-')} ｜ 对象 {target_name} ｜ {status}"
    ws1["A2"].font = MUTED_FONT
    ws1.merge_cells("A2:D2")

    scope_note = (
        "先列本地区在册园区及筛选结果，再列重点园区的配套、入驻企业及近3年迁入迁出记录。"
        if mode == "region_scan"
        else "列明目标楼宇的配套、企业构成和近3年迁入迁出记录。"
    )
    ws1["A3"] = scope_note + "实际办公与仅工商注册分别统计。未披露字段标为“-”。" + _sample_scope(ds)
    ws1["A3"].font = BODY_FONT
    ws1["A3"].fill = NOTE_FILL
    ws1["A3"].alignment = Alignment(wrap_text=True, vertical="center")
    ws1.merge_cells("A3:D3")
    ws1.row_dimensions[3].height = 48

    res_end = 4 + len(residents)
    res_cnt_f = f"=COUNTA('驻楼企业走访名录'!E5:E{res_end})" if residents else 0
    res_act_f = f"=COUNTIF('驻楼企业走访名录'!G5:G{res_end},\"实际办公入驻\")" if residents else 0

    _style_header(ws1, 5, ["指标", "数值", "统计说明", "所在工作表"])
    kpi_rows: List[List[Any]] = []
    if mode == "region_scan":
        reg_tot = int(rf.get("region_total") or len(cand_rows))
        dist_cnt = int(rf.get("district_count") or 0)
        scale_100 = int(rf.get("scale_100_plus_count") or 0)
        kpi_rows.extend([
            ["区域在册载体总量", reg_tot, "目标城市/区域同类型全部在册楼盘/园区总量", "地区楼宇及园区筛选结果"],
            ["筛选后楼宇及园区数", len(cand_rows), f"覆盖 {dist_cnt} 个区县 ｜ 百企以上高密度载体 {scale_100} 个", "地区楼宇及园区筛选结果"],
        ])
    kpi_rows.extend([
        ["重点核查楼宇数" if mode == "region_scan" else "列有详细资料的楼宇及园区数", len(swept), "含楼宇配套、入驻企业构成与近3年迁入迁出记录", "楼宇配套与企业构成"],
        ["重点园区登记入驻企业总数" if mode == "region_scan" else "累计公开入驻企业总数", int(kpis.get("swept_total_enterprises") or 0), f"其中实际办公入驻 {int(kpis.get('swept_actual_office_total') or 0):,} 家", "楼宇配套与企业构成"],
        ["高新技术及专精特新企业数", f"高企 {fkpis.get('elite_high_tech_total', 0)} · 专精特新 {fkpis.get('elite_giant_total', 0)}", f"异地注册的驻场企业 {fkpis.get('onsite_partner_count', 0)} 家", "楼宇配套与企业构成"],
        ["走访名录所列企业数", res_cnt_f, "按企业明细统计，可能少于登记入驻总数", "驻楼企业走访名录"],
        ["驻楼实际办公企业数", res_act_f, "走访名录中标为实际办公入驻的企业", "驻楼企业走访名录"],
        ["入驻最多的行业 / 行业CR3", f"{fkpis.get('anchor_industry', '-')} ({fkpis.get('industry_cr3_pct', '-')})", "驻楼一级行业集中度推算", "楼宇配套与企业构成"],
    ])
    if deep_probe_enabled:
        kpi_rows.append([
            "重点租户司法记录与招投标情况",
            f"已核查 {fkpis.get('probed_tenants', 0)} 家",
            f"有待核实司法记录 {fkpis.get('high_risk_tenants', 0)} 家 ｜ 活跃标讯 {fkpis.get('active_bid_tenants', 0)} 家",
            "租户司法记录与招投标",
        ])
    cur1 = _write_rows(ws1, 6, kpi_rows, num_cols={2})

    playbooks = list(forensics.get("scenario_playbooks") or [])
    if playbooks:
        ws1.cell(row=cur1 + 1, column=1, value="选址、招商和走访参考").font = BOLD_FONT
        _style_header(ws1, cur1 + 2, ["用途", "适用对象", "相关记录", "建议核实事项"], fill=SUB_FILL)
        cur1 = _write_rows(
            ws1,
            cur1 + 3,
            [_playbook_row(p) for p in playbooks[:6]],
        )

    cmp_rows = list(forensics.get("building_comparison") or [])
    if len(cmp_rows) >= 2:
        ws1.cell(row=cur1 + 1, column=1, value="楼宇及园区对比").font = BOLD_FONT
        _style_header(ws1, cur1 + 2, ["楼宇/园区名称", "楼宇参考等级", "入驻企业、科技企业与租金", "近3年迁移情况及主要差异"], fill=SUB_FILL)
        cur1 = _write_rows(
            ws1,
            cur1 + 3,
            [
                [
                    f"{r['building']}（{r['city']}·{r['property_type']}）",
                    _reference_grade(r["prestige_tier"]),
                    f"入驻 {r['total_enterprises']:,}（办公 {r['office_settle_count']:,}）｜高企 {r['high_tech_count']} / 专精特新 {r['giant_count']}｜均租 {r['avg_rent_price']}",
                    f"{_yearbook_trend(r['yearbook_trend'])}（{r['yearbook_series']}）｜{r['highlight_text']}",
                ]
                for r in cmp_rows
            ],
        )

    if mode != "region_scan" and len(cand_rows) > 1:
        ws1.cell(row=cur1 + 1, column=1, value="同园区及其他匹配楼宇").font = BOLD_FONT
        _style_header(ws1, cur1 + 2, ["楼宇/园区名称", "物业类型 / 入驻总数", "所在地址", "楼宇 ID"], fill=SUB_FILL)
        _write_rows(
            ws1,
            cur1 + 3,
            [[c.get("楼宇名称", "-"), f"{c.get('楼宇类型', '-')} ｜ {c.get('入驻企业数', '-')} 家", c.get("楼宇地址", "-"), c.get("楼宇ID", "-")] for c in cand_rows[:20]],
        )

    # Dedicated Regional Leaderboard Sheet for region_scan (first-class filterable city park/building directory)
    if mode == "region_scan":
        ws_cand = wb.create_sheet("地区楼宇及园区筛选结果")
        ws_cand.views.sheetView[0].showGridLines = True
        _set_col_widths(ws_cand, {1: 8, 2: 28, 3: 14, 4: 12, 5: 15, 6: 14, 7: 44, 8: 22})
        reg_tot = int(rf.get("region_total") or len(cand_rows))
        dist_cnt = int(rf.get("district_count") or 0)
        scale_100 = int(rf.get("scale_100_plus_count") or 0)
        ws_cand["A1"] = f"{target_name} · 地区楼宇及园区筛选结果"
        ws_cand["A1"].font = TITLE_FONT
        ws_cand.merge_cells("A1:H1")
        ws_cand.row_dimensions[1].height = 28
        ws_cand["A2"] = (
            f"区域在册载体总量：{reg_tot:,} 个 ｜ 筛选去重后：{len(cand_rows)} 个"
            f"（覆盖 {dist_cnt} 个区县 · 百企以上载体 {scale_100} 个） ｜ 重点核查的楼宇：{len(swept)} 栋"
        )
        ws_cand["A2"].font = MUTED_FONT
        ws_cand.merge_cells("A2:H2")

        cur_c = 4
        dist_list = list(rf.get("district_distribution") or [])
        if dist_list:
            ws_cand.cell(row=cur_c, column=1, value="各区县入选楼宇及园区").font = BOLD_FONT
            _style_header(
                ws_cand,
                cur_c + 1,
                ["序号", "所在区县", "优选载体数", "累计入驻企业", "区内代表园区", "", "", ""],
                fill=SUB_FILL,
            )
            d_rows = [
                [
                    idx,
                    d.get("district", "-"),
                    int(d.get("carrier_count") or 0),
                    int(d.get("enterprise_sum") or 0),
                    d.get("top_carrier", "-"),
                    "",
                    "",
                    "",
                ]
                for idx, d in enumerate(dist_list[:15], start=1)
            ]
            cur_c = _write_rows(ws_cand, cur_c + 2, d_rows, num_cols={1, 3, 4}) + 1

        ws_cand.cell(row=cur_c, column=1, value=f"区域去重优选载体完整清单（共 {len(cand_rows)} 个，支持表头筛选）").font = BOLD_FONT
        hdr_row = cur_c + 1
        _style_header(ws_cand, hdr_row, ["排名", "楼宇/园区名称", "所在区县", "物业类型", "入驻企业总数", "明细范围", "详细地址", "楼宇 ID"])
        c_data_rows: List[List[Any]] = []
        for idx, c in enumerate(cand_rows, start=1):
            cnt_v = c.get("入驻企业数数值")
            if cnt_v is None:
                cs = str(c.get("入驻企业数") or "").replace(",", "").strip()
                cnt_v = int(cs) if cs.isdigit() else 0
            c_data_rows.append([
                idx,
                c.get("楼宇名称", "-"),
                c.get("所在区县", "-"),
                c.get("楼宇类型", "-"),
                int(cnt_v or 0),
                {"已深度体检": "列有配套和入驻情况"}.get(c.get("深度体检状态"), c.get("深度体检状态"))
                or ("列有配套和入驻情况" if idx <= len(swept) else "候选名录"),
                c.get("楼宇地址", "-"),
                c.get("楼宇ID", "-"),
            ])
        end_c_row = _write_rows(
            ws_cand,
            hdr_row + 1,
            c_data_rows or [[1, "暂无候选载体记录", "-", "-", 0, "-", "-", "-"]],
            num_cols={1, 5},
        ) - 1
        ws_cand.auto_filter.ref = f"A{hdr_row}:H{max(hdr_row, end_c_row)}"

    # Sheet 2: 楼宇配套与企业构成
    ws2 = wb.create_sheet("楼宇配套与企业构成")
    ws2.views.sheetView[0].showGridLines = True
    _set_col_widths(ws2, {1: 24, 2: 20, 3: 16, 4: 16, 5: 20, 6: 22, 7: 28, 8: 26})
    ws2["A1"] = f"{target_name} · 楼宇配套、参考等级、入驻企业构成与近3年企业迁入迁出"
    ws2["A1"].font = TITLE_FONT
    ws2.merge_cells("A1:H1")

    _style_header(ws2, 4, ["楼宇名称", "楼宇类型", "入驻企业总数", "办公入驻数", "注册入驻数", "在租均价 / 物业费", "开发商 / 物业 / 硬件", "电子围栏中心坐标"])
    b_rows = [
        [
            b["estate_name"], b["property_type"], b["total_enterprises"], b["office_settle_count"],
            b["reg_settle_count"],
            f"{b['avg_rent_price']} ｜ 物业 {b.get('property_costs', '-')}",
            f"{b['developer']} / {b['property_company']}（楼层 {b.get('total_layers', '-')} · 车位 {b.get('parking_spaces', '-')}）",
            f"{b['fence_center'][0]:.4f}, {b['fence_center'][1]:.4f}" if b.get("fence_center") else "-",
        ]
        for b in swept
    ]
    cur2 = _write_rows(ws2, 5, b_rows or [["暂无楼宇基础记录", "-", "-", "-", "-", "-", "-", "-"]], num_cols={3, 4, 5})

    prestige_rows = list(forensics.get("building_prestige_profiles") or [])
    if prestige_rows:
        p_s = cur2 + 2
        ws2.cell(row=p_s, column=1, value="楼宇配套、入驻企业类型及近3年迁入迁出情况").font = BOLD_FONT
        _style_header(ws2, p_s + 1, ["楼宇名称", "楼宇参考等级", "高企/专精特新/500强", "注册资本不低于千万元的企业占比", "成立满5年的企业占比", "近3年迁移轨迹", "迁移趋势", "企业名单与荣誉名称"], fill=SUB_FILL)
        cur2 = _write_rows(
            ws2,
            p_s + 2,
            [
                [
                    p.get("building", "-"), _reference_grade(p.get("prestige_tier") or "-"),
                    f"高企 {p.get('high_tech_count', 0)} / 专精特新 {p.get('giant_count', 0)} / 500强 {p.get('top500_count', 0)}",
                    p.get("high_capital_ratio", "-"), p.get("mature_tenant_ratio", "-"),
                    p.get("yearbook_series", "-"), _yearbook_trend(p.get("yearbook_trend") or "-"),
                    (
                        f"{p.get('elite_summary', '-')} ｜ 荣誉：{p.get('honor_aliases')}"
                        if str(p.get("honor_aliases") or "").strip() not in ("", "-")
                        else str(p.get("elite_summary") or "-")
                    ),
                ]
                for p in prestige_rows
            ],
        )

    ind_rows = list(forensics.get("industry_clusters") or [])
    if ind_rows:
        i_s = cur2 + 2
        ws2.cell(row=i_s, column=1, value=f"入驻企业行业分布（CR3：{fkpis.get('industry_cr3_pct', '-')}）").font = BOLD_FONT
        _style_header(ws2, i_s + 1, ["主力行业", "实际办公企业数", "注册入驻企业数", "占比推算与锚定标识", "", "", "", ""], fill=SUB_FILL)
        cur2 = _write_rows(ws2, i_s + 2, [[x["industry"], x["office_count"], x["reg_count"], x["share_hint"], "", "", "", ""] for x in ind_rows], num_cols={2, 3})

    # Elite list + Capital + Duration raw breakdown
    struct_rows: List[List[Any]] = []
    for b in swept:
        bn = b["estate_name"]
        for el in (b.get("list_enterprises") or [])[:12]:
            struct_rows.append([bn, "上榜企业", el.get("name", "-"), el.get("office_count", 0), el.get("reg_count", 0), "", "", ""])
        for cp in (b.get("capital_distribution") or []):
            struct_rows.append([bn, "注册资本结构", cp.get("name", "-"), cp.get("office_count", 0), cp.get("reg_count", 0), "", "", ""])
        for dr in (b.get("duration_distribution") or []):
            struct_rows.append([bn, "成立年限成熟度", dr.get("name", "-"), dr.get("office_count", 0), dr.get("reg_count", 0), "", "", ""])
    if struct_rows:
        st_s = cur2 + 2
        ws2.cell(row=st_s, column=1, value="入驻企业类别、注册资本与成立年限").font = BOLD_FONT
        _style_header(ws2, st_s + 1, ["楼宇名称", "分布维度", "标签/区间", "实际办公数", "工商注册数", "", "", ""], fill=SUB_FILL)
        cur2 = _write_rows(ws2, st_s + 2, struct_rows, num_cols={4, 5})

    vac_rows = list(forensics.get("vacancy_and_risk") or [])
    if vac_rows:
        v_s = cur2 + 2
        ws2.cell(row=v_s, column=1, value="楼宇存续率、空置/异常风险与年鉴净流向").font = BOLD_FONT
        _style_header(ws2, v_s + 1, ["楼宇名称", "入驻总数", "实际办公占比", "存续与异常提示", "年鉴净流向", "健康评级", "", ""], fill=SUB_FILL)
        cur2 = _write_rows(ws2, v_s + 2, [[x["building"], x["total_enterprises"], x["actual_office_ratio"], x["abnormal_or_inactive_hint"], x["yearbook_net_flow"], x["risk_level"], "", ""] for x in vac_rows], num_cols={2})

    yb_s = cur2 + 2
    ws2.cell(row=yb_s, column=1, value="企业历年迁入迁出情况").font = BOLD_FONT
    _style_header(ws2, yb_s + 1, ["楼宇名称", "年份", "新增企业数", "迁入企业数", "迁出企业数", "灭失企业数", "备注", ""], fill=SUB_FILL)
    yb_rows = [
        [
            b["estate_name"], y["year"],
            y.get("found_count") if y.get("found_count") is not None else "-",
            y.get("settle_in_count") if y.get("settle_in_count") is not None else "-",
            y.get("move_out_count") if y.get("move_out_count") is not None else "-",
            y.get("loss_count") if y.get("loss_count") is not None else "-",
            "保留原始年度口径", "",
        ]
        for b in swept for y in (b.get("yearbook") or [])
    ]
    _write_rows(ws2, yb_s + 2, yb_rows or [["暂无楼宇年鉴记录", "-", "-", "-", "-", "-", "-", ""]], num_cols={3, 4, 5, 6})

    # Sheet 3: 驻楼企业走访名录
    ws3 = wb.create_sheet("驻楼企业走访名录")
    ws3.views.sheetView[0].showGridLines = True
    _set_col_widths(ws3, {1: 7, 2: 24, 3: 18, 4: 22, 5: 30, 6: 14, 7: 16, 8: 28, 9: 28, 10: 18, 11: 14, 12: 22})
    ws3["A1"] = f"{target_name} · 驻楼企业走访名录（含异地注册的驻场企业）"
    ws3["A1"].font = TITLE_FONT
    ws3.merge_cells("A1:L1")
    _style_header(ws3, 4, [
        "序号", "所在楼宇", "楼宇ID", "匹配口径", "驻楼企业名称", "所属行业",
        "入驻分类", "实际入驻地址", "工商注册地址", "是否异地驻场", "拜访状态", "跟进备注",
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
                    r["office_address"], r["reg_address"],
                    f"是（{r.get('reg_city', '-')}→{r.get('office_city', '-')}）" if r.get("is_cross_city_onsite") else "否",
                    r.get("visit_status", "待拜访"), "",
                ]
                for r in residents
            ],
            num_cols={1},
        )
        _add_visit_validation(ws3, 11, 5, cur3 - 1)
        ws3.auto_filter.ref = f"A4:L{cur3 - 1}"
    else:
        cur3 = _write_rows(ws3, 5, [["-", "-", "-", "-", "暂无驻楼名录记录", "-", "-", "-", "-", "-", "待拜访", ""]])

    partner_rows = list(forensics.get("onsite_ecosystem_partners") or [])
    if partner_rows:
        op_s = cur3 + 2
        ws3.cell(row=op_s, column=1, value="异地注册的驻场企业").font = BOLD_FONT
        _style_header(ws3, op_s + 1, ["驻场企业名称", "驻场楼宇", "注册城市", "驻场城市", "驻场性质", "信息来源", "实际驻场地址", "异地注册地址", "", "", "", ""], fill=SUB_FILL)
        _write_rows(
            ws3,
            op_s + 2,
            [[p.get("enterprise", "-"), p.get("building", "-"), p.get("reg_city", "-"), p.get("office_city", "-"), p.get("role_hint", "-"), p.get("source_type", "-"), p.get("office_address", "-"), p.get("reg_address", "-"), "", "", "", ""] for p in partner_rows],
        )

    # Sheet 4: 租户司法记录与招投标
    if deep_probe_enabled:
        ws4 = wb.create_sheet("租户司法记录与招投标")
        ws4.views.sheetView[0].showGridLines = True
        _set_col_widths(ws4, {1: 28, 2: 22, 3: 14, 4: 16, 5: 18, 6: 26, 7: 26, 8: 12, 9: 26})
        ws4["A1"] = f"{target_name} · 重点租户司法记录与招投标情况"
        ws4["A1"].font = TITLE_FONT
        ws4.merge_cells("A1:I1")
        _style_header(ws4, 4, ["核查租户", "所在楼宇", "入驻分类", "所属行业", "属性标签", "当前存续或近12个月新增", "历史记录", "标讯数", "走访/运营建议"])
        ws4.freeze_panes = "A5"
        t_probes = list(forensics.get("tenant_probes") or [])
        if t_probes:
            _write_rows(
                ws4,
                5,
                [
                    [
                        x.get("name"), x.get("building"), x.get("settle_class"), x.get("industry"),
                        x.get("entity_relation", "实驻租户"),
                        x.get("current_risk_flags") or x.get("risk_flags"),
                        x.get("historical_risk_flags") or "无历史涉诉",
                        x.get("bid_total"), x.get("sweep_priority"),
                    ]
                    for x in t_probes
                ],
                num_cols={8},
            )
        else:
            _write_rows(ws4, 5, [[f"已核查 {fkpis.get('probed_tenants', 0)} 家重点租户，暂未检出需复核的司法记录或标讯命中", "-", "-", "-", "-", "-", "-", 0, "-"]])

    wb.save(output_path)
    return output_path


def build_building_workbook(payload: Mapping[str, Any], output_path: pathlib.Path) -> pathlib.Path:
    """Create mode-native Excel workbook (6-Sheet Enterprise Mode or 4-Sheet Building-First Mode)."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    subj = payload.get("subject") or {}
    core = payload.get("core_analysis") or {}
    data_source = payload.get("data_source") or {}
    ds_enabled = data_source.get("enabled_modules") or {}
    forensics = core.get("building_forensics") if isinstance(core.get("building_forensics"), Mapping) else {}

    mode = str(subj.get("analysis_mode") or ds_enabled.get("analysis_mode") or forensics.get("analysis_mode") or "enterprise")
    is_building_mode = mode in ("building", "building_compare", "region_scan")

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

    model = core.get("building_sweep") or build_building_sweep_model(
        payload,
        swept_buildings=None if sweep_enabled else [],
        dry_run=bool(data_source.get("dry_run")),
        analysis_mode=mode,
    )
    if is_building_mode:
        return _build_building_mode_workbook(
            payload, output_path, model=model, forensics=forensics, deep_probe_enabled=deep_probe_enabled
        )
    offices: List[Dict[str, Any]] = list(model.get("office_points") or [])
    residents: List[Dict[str, Any]] = list(model.get("resident_enterprises") or []) if sweep_enabled else []
    swept: List[Dict[str, Any]] = list(model.get("swept_buildings") or []) if sweep_enabled else []
    cities: List[Dict[str, Any]] = list(model.get("city_stats") or [])
    provs: List[Dict[str, Any]] = list(model.get("province_stats") or [])
    relocs: List[Dict[str, Any]] = list(model.get("relocation_signals") or []) if sweep_enabled else []
    offsite = (model.get("offsite_summary") or {}) if sweep_enabled else {}
    fkpis = forensics.get("summary_kpis") if isinstance(forensics.get("summary_kpis"), Mapping) else {}
    aff_exp = core.get("affiliate_expansion") if isinstance(core.get("affiliate_expansion"), Mapping) else {}
    aff_enabled = bool(
        ds_enabled.get("affiliate_expand_enabled", bool(aff_exp.get("enabled")))
    ) and bool(aff_exp.get("probed"))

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

    scope = model.get("building_scope")
    scope_label = {
        "explicit_estate_id_association": "按楼宇编号匹配",
        "independent_market_filter": "按地区及楼宇条件筛选",
        "market_filter": "按地区及楼宇条件筛选",
    }.get(scope, "企业办公地址")
    status = "演示数据" if data_source.get("dry_run") else "查询记录"
    ws1["A2"] = f"生成时间 {data_source.get('generated_at', '-')} ｜ {scope_label} ｜ {status}"
    ws1["A2"].font = MUTED_FONT
    ws1.merge_cells("A2:D2")

    scope_note = (
        "园区名录按所选地区及楼宇类别筛选，企业与这些楼宇的关联需另行核实。"
        if scope in ("independent_market_filter", "market_filter")
        else "园区走访名录以办公记录中明确列出的楼宇编号或用户指定的编号为准。"
    )
    ws1["A3"] = (
        "实际办公与仅工商注册分开统计。未披露字段标为“-”。"
        + scope_note + _sample_scope(data_source)
    )
    ws1["A3"].font = BODY_FONT
    ws1["A3"].fill = NOTE_FILL
    ws1["A3"].alignment = Alignment(wrap_text=True, vertical="center")
    ws1.merge_cells("A3:D3")
    ws1.row_dimensions[3].height = 48

    sheet2_title = "企业办公网点与异地搬迁" if sweep_enabled else "企业办公网点清单"
    _style_header(ws1, 5, ["指标", "数值", "统计说明", "所在工作表"])
    off_end = 4 + len(offices)
    res_end = 4 + len(residents)

    off_cnt_f = f"=COUNTA('{sheet2_title}'!B5:B{off_end})" if offices else 0
    off_actual_f = f"=COUNTIF('{sheet2_title}'!G5:G{off_end},\"实际办公入驻\")" if offices else 0

    kpi_rows: List[List[Any]] = [
        ["目标企业办公网点样本数", off_cnt_f, "本次展示的企业自身办公地址记录数", sheet2_title],
        ["实际办公入驻网点数", off_actual_f, "入驻方式明确识别为实际办公入驻（非注册挂靠）", sheet2_title],
        ["覆盖城市数 / 省份数", f"{len(cities)} / {len(provs)}", "城市数来自全国统计，省份数来自办公地址样本", "总览与空间分布"],
    ]
    if sweep_enabled:
        res_cnt_f = f"=COUNTA('写字楼驻楼走访名录'!E5:E{res_end})" if residents else 0
        res_actual_f = f"=COUNTIF('写字楼驻楼走访名录'!G5:G{res_end},\"实际办公入驻\")" if residents else 0
        elite_ht = int(fkpis.get("elite_high_tech_total") or 0)
        elite_gi = int(fkpis.get("elite_giant_total") or 0)
        kpi_rows.extend([
            ["园区走访目标楼宇数", len(swept), "仅涵盖明细明确ID或用户指定楼宇ID", "楼宇配套与企业迁入迁出"],
            ["驻楼走访目标企业数", res_cnt_f, "目标楼宇内入驻企业名录总数", "写字楼驻楼走访名录"],
            ["驻楼实际办公企业数", res_actual_f, "走访名录中标为实际办公入驻的企业", "写字楼驻楼走访名录"],
            ["入驻最多的行业 / CR3", f"{fkpis.get('anchor_industry', '-')} ({fkpis.get('industry_cr3_pct', '-')})", "按办公名录统计前三类行业占比", "楼宇配套与企业迁入迁出"],
            ["楼宇内高新技术及专精特新企业", f"高企 {elite_ht} · 专精特新 {elite_gi}", f"异地驻场伙伴 {fkpis.get('onsite_partner_count', 0)} 家 ｜ 扩张或迁址线索 {fkpis.get('expansion_lead_count', 0)} 项", "楼宇配套与企业迁入迁出"],
        ])
    if aff_enabled:
        kpi_rows.append([
            "全资运营子公司办公网点",
            f"+{aff_exp.get('added_office_records', 0)} 处网点",
            f"查阅 {aff_exp.get('probed_subsidiaries_count', 0)} 家运营子公司 ｜ 净增 {len(aff_exp.get('net_new_cities') or [])} 城 / {len(aff_exp.get('net_new_buildings') or [])} 楼",
            "全资子公司办公网点",
        ])
    if deep_probe_enabled and forensics:
        kpi_rows.append([
            "驻楼企业司法记录与招投标",
            f"已核查 {fkpis.get('probed_tenants', len(forensics.get('tenant_probes') or []))} 家",
            f"有待核实司法记录 {fkpis.get('high_risk_tenants', 0)} 家 ｜ 活跃标讯 {fkpis.get('active_bid_tenants', 0)} 家",
            "驻楼企业司法记录与招投标",
        ])
    cur1 = _write_rows(ws1, 6, kpi_rows, num_cols={2})

    # Multi-scenario commercial playbooks summary table
    playbooks = list(forensics.get("scenario_playbooks") or []) if forensics else []
    if not sweep_enabled:
        playbooks = [p for p in playbooks if "扫楼" not in str(p.get("scenario") or "") and "走访" not in str(p.get("scenario") or "") and "楼宇配套与入驻企业" not in str(p.get("scenario") or "") and "驻场" not in str(p.get("scenario") or "")]
    if playbooks:
        ws1.cell(row=cur1 + 1, column=1, value="选址、招商和走访参考").font = BOLD_FONT
        _style_header(ws1, cur1 + 2, ["用途", "适用对象", "相关记录", "建议核实事项"], fill=SUB_FILL)
        cur1 = _write_rows(
            ws1,
            cur1 + 3,
            [_playbook_row(p) for p in playbooks[:6]],
        )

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
    ws2["A1"] = "企业办公地址及异地办公记录" if sweep_enabled else "目标企业办公网点清单"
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
        ws2.cell(row=off_sub, column=1, value="异地办公及扩张线索").font = BOLD_FONT
        _style_header(ws2, off_sub + 1, ["事项", "涉及地区", "记录说明", "核实建议", "参考来源", "", "", "", "", ""], fill=SUB_FILL)
        sig_rows: List[List[Any]] = []
        shell_risk = forensics.get("offsite_and_shell_risk") if isinstance(forensics.get("offsite_and_shell_risk"), Mapping) else {}
        if shell_risk:
            sig_rows.append([
                f"实体核验({shell_risk.get('risk_level', '正常参考')})",
                shell_risk.get("layout_pattern", "-"),
                f"{shell_risk.get('verdict', '-')} ｜ {shell_risk.get('reg_activity_note', '-')}",
                _affiliation_note(shell_risk.get("note")),
                "异地办公记录及全资子公司网点",
                "", "", "", "", "",
            ])
        if offsite:
            act_c = list(offsite.get("active_cities") or offsite.get("active_regions") or [])
            act_d = list(offsite.get("active_districts") or [])
            sig_rows.append([
                "异地办公记录",
                "、".join(act_c[:10]) + (f" 等{len(act_c)}城" if len(act_c) > 10 else "") if act_c else "-",
                f"{offsite.get('summary', '-')}（活跃 {len(offsite.get('active_provinces') or [])} 省 / {len(act_c)} 城 / {len(act_d)} 区县）",
                offsite.get("reg_activity_note", "-"),
                offsite.get("source_tag", "-"),
                "", "", "", "", "",
            ])
        for ld in (forensics.get("expansion_and_relocation_leads") or []):
            if isinstance(ld, Mapping):
                kind = ld.get("signal_kind") or "扩张线索"
                title, action = {
                    "招聘先导新办公落点": (
                        "招聘信息中的可能办公地点", "向企业确认招聘地点是否对应新增办公地点及配套需求。",
                    ),
                    "园区加速净流出外溢窗口": (
                        "园区企业净流出增加", "如开展招商，可先核实迁出企业及其办公需求。",
                    ),
                }.get(kind, (kind, ld.get("commercial_action", "-")))
                sig_rows.append([
                    title,
                    ld.get("target", "-"),
                    ld.get("evidence", "-"),
                    action,
                    "招聘及企业公开记录",
                    "", "", "", "", "",
                ])
        for r in relocs:
            sig_rows.append([
                r.get("signal_type", "潜在迁址"),
                r.get("target_city", "-"),
                r.get("trigger_reason", "-"),
                "可向企业确认是否有新办公地点及配套需求。",
                r.get("source_tag", "-"),
                "", "", "", "", "",
            ])
        _write_rows(ws2, off_sub + 2, sig_rows or [["-", "-", "所查记录未见异地办公或迁址线索", "-", "-", "", "", "", "", ""]])

    # ------------------------------------------------------------------
    # Sheet 3 & Sheet 4: STRICTLY omitted when sweep_enabled is False
    # ------------------------------------------------------------------
    if sweep_enabled:
        ws3 = wb.create_sheet("写字楼驻楼走访名录")
        ws3.views.sheetView[0].showGridLines = True
        _set_col_widths(ws3, {1: 7, 2: 24, 3: 18, 4: 24, 5: 30, 6: 14, 7: 16, 8: 28, 9: 28, 10: 18, 11: 14, 12: 22})
        ws3["A1"] = "写字楼驻楼企业拜访名录（含异地注册的驻场企业 · 每栋楼展示已取得的明细）"
        ws3["A1"].font = TITLE_FONT
        ws3.merge_cells("A1:L1")

        _style_header(ws3, 4, [
            "序号", "所在楼宇", "楼宇ID", "关联依据/口径", "驻楼企业名称", "所属行业",
            "入驻分类", "实际入驻地址", "工商注册地址", "是否异地驻场", "拜访状态", "跟进备注"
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
                        r["office_address"], r["reg_address"],
                        f"是（{r.get('reg_city', '-')}→{r.get('office_city', '-')}）" if r.get("is_cross_city_onsite") else "否",
                        r.get("visit_status", "待拜访"), ""
                    ]
                    for r in residents
                ],
                num_cols={1},
            )
            _add_visit_validation(ws3, 11, 5, cur3 - 1)
            ws3.auto_filter.ref = f"A4:L{cur3 - 1}"
        else:
            _write_rows(ws3, 5, [["-", "-", "-", "未指定楼宇ID或办公明细未返回楼宇ID", "暂无驻楼走访名录", "-", "-", "-", "-", "-", "待拜访", ""]])

        ws4 = wb.create_sheet("楼宇配套与企业迁入迁出")
        ws4.views.sheetView[0].showGridLines = True
        _set_col_widths(ws4, {1: 24, 2: 20, 3: 16, 4: 16, 5: 20, 6: 22, 7: 28, 8: 26})
        ws4["A1"] = "目标楼宇配套、参考等级、近3年企业迁入迁出与驻场企业"
        ws4["A1"].font = TITLE_FONT
        ws4.merge_cells("A1:H1")

        _style_header(ws4, 4, ["楼宇名称", "楼宇类型", "入驻企业总数", "办公入驻数", "注册入驻数", "在租均价 / 物业费", "开发商 / 物业 / 硬件", "电子围栏中心坐标"])
        b_rows = [
            [
                b["estate_name"], b["property_type"], b["total_enterprises"], b["office_settle_count"],
                b["reg_settle_count"],
                f"{b['avg_rent_price']} ｜ 物业 {b.get('property_costs', '-')}",
                f"{b['developer']} / {b['property_company']}（楼层 {b.get('total_layers', '-')} · 车位 {b.get('parking_spaces', '-')}）",
                f"{b['fence_center'][0]:.4f}, {b['fence_center'][1]:.4f}" if b.get("fence_center") else "-",
            ]
            for b in swept
        ]
        cur4 = _write_rows(ws4, 5, b_rows or [["暂无目标楼宇基础记录", "-", "-", "-", "-", "-", "-", "-"]], num_cols={3, 4, 5})

        # Commercial Building Prestige & 3-Year Trajectory
        prestige_rows = list(forensics.get("building_prestige_profiles") or [])
        if prestige_rows:
            p_start = cur4 + 2
            ws4.cell(row=p_start, column=1, value="楼宇配套、入驻企业类型及近3年迁入迁出情况").font = BOLD_FONT
            _style_header(ws4, p_start + 1, ["楼宇名称", "楼宇参考等级", "高企/专精特新/500强", "注册资本不低于千万元的企业占比", "成立满5年的企业占比", "近3年迁移轨迹", "迁移趋势", "企业名单与荣誉名称"], fill=SUB_FILL)
            cur4 = _write_rows(
                ws4,
                p_start + 2,
                [
                    [
                        p.get("building", "-"),
                        _reference_grade(p.get("prestige_tier") or "-"),
                        f"高企 {p.get('high_tech_count', 0)} / 专精特新 {p.get('giant_count', 0)} / 500强 {p.get('top500_count', 0)}",
                        p.get("high_capital_ratio", "-"),
                        p.get("mature_tenant_ratio", "-"),
                        p.get("yearbook_series", "-"),
                        _yearbook_trend(p.get("yearbook_trend") or "-"),
                        (
                        f"{p.get('elite_summary', '-')} ｜ 荣誉：{p.get('honor_aliases')}"
                        if str(p.get("honor_aliases") or "").strip() not in ("", "-")
                        else str(p.get("elite_summary") or "-")
                    ),
                    ]
                    for p in prestige_rows
                ],
            )

        # Cross-City On-Site Ecosystem Partners
        partner_rows = list(forensics.get("onsite_ecosystem_partners") or [])
        if partner_rows:
            op_start = cur4 + 2
            ws4.cell(row=op_start, column=1, value="异地注册的驻场企业").font = BOLD_FONT
            _style_header(ws4, op_start + 1, ["驻场企业名称", "驻场园区/楼宇", "注册城市", "驻场城市", "驻场性质", "信息来源", "园区实际驻场地址", "异地工商注册地址"], fill=SUB_FILL)
            cur4 = _write_rows(
                ws4,
                op_start + 2,
                [
                    [
                        p.get("enterprise", "-"), p.get("building", "-"), p.get("reg_city", "-"),
                        p.get("office_city", "-"), p.get("role_hint", "-"), p.get("source_type", "-"),
                        p.get("office_address", "-"), p.get("reg_address", "-"),
                    ]
                    for p in partner_rows
                ],
            )

        # L3 Vacancy & Survival Risk Assessment
        vac_rows = list(forensics.get("vacancy_and_risk") or [])
        if vac_rows:
            vac_start = cur4 + 2
            ws4.cell(row=vac_start, column=1, value="企业存续、经营异常与净流向").font = BOLD_FONT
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
            ws4.cell(row=ind_start, column=1, value=f"驻楼业态聚类与锚定集中度（CR3：{fkpis.get('industry_cr3_pct', '-')}）").font = BOLD_FONT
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
            ws4.cell(row=sib_start, column=1, value="同楼企业可能关联的依据").font = BOLD_FONT
            _style_header(ws4, sib_start + 1, ["所在楼宇", "关联依据", "主体数", "相关企业", "走访时需核实的事项", "", "", ""], fill=SUB_FILL)
            cur4 = _write_rows(
                ws4,
                sib_start + 2,
                [[x["building"], x["basis"].replace("同楼同层/同室聚合", "同层或同室的地址记录"), x["member_count"], x["members"], x["note"], "", "", ""] for x in sib_rows],
                num_cols={3},
            )

        yb_start = cur4 + 2
        ws4.cell(row=yb_start, column=1, value="企业历年迁入迁出情况").font = BOLD_FONT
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
    # Affiliate Sheet: STRICTLY omitted when --no-affiliate-expand
    # ------------------------------------------------------------------
    if aff_enabled:
        ws_aff = wb.create_sheet("全资子公司办公网点")
        ws_aff.views.sheetView[0].showGridLines = True
        _set_col_widths(ws_aff, {1: 30, 2: 10, 3: 14, 4: 18, 5: 12, 6: 24, 7: 22, 8: 26, 9: 34})
        ws_aff["A1"] = f"{model.get('subject_name', '目标企业')} · 全资运营子公司办公网点"
        ws_aff["A1"].font = TITLE_FONT
        ws_aff.merge_cells("A1:I1")
        ws_aff["A2"] = (
            f"核查 {aff_exp.get('probed_subsidiaries_count', 0)} 家全资运营子公司"
            f" ｜ 样本未纳入投资或控股类子公司 {aff_exp.get('wholly_shells_filtered', 0)} 家"
        )
        ws_aff["A2"].font = MUTED_FONT
        ws_aff.merge_cells("A2:I2")
        _style_header(ws_aff, 4, ["子公司全称", "持股比例", "成立日期", "注册资本", "办公记录数", "覆盖城市", "净新增城市", "净新增楼宇/产业园", "代表办公/注册地址"])
        ws_aff.freeze_panes = "A5"
        sub_profiles = list(aff_exp.get("subsidiary_profiles") or [])
        if sub_profiles:
            cur_aff = _write_rows(
                ws_aff,
                5,
                [
                    [
                        s.get("name"), s.get("ratio", "100%"), s.get("found_date", "-"), s.get("reg_capital", "-"),
                        int(s.get("office_records") or 0),
                        "、".join((s.get("cities") or [])[:8]) or "-",
                        "、".join((s.get("net_new_cities") or [])[:8]) or "-",
                        "、".join((s.get("net_new_buildings") or [])[:8]) or "-",
                        s.get("sample_address", "-"),
                    ]
                    for s in sub_profiles
                ],
                num_cols={5},
            )
            ws_aff.auto_filter.ref = f"A4:I{cur_aff - 1}"
        else:
            _write_rows(ws_aff, 5, [["所查记录中未列符合筛选条件的全资运营子公司", "-", "-", "-", 0, "-", "-", "-", "-"]], num_cols={5})

    # ------------------------------------------------------------------
    # L4 Sheet: STRICTLY omitted when deep_probe_enabled is False
    # ------------------------------------------------------------------
    if deep_probe_enabled and forensics:
        ws5 = wb.create_sheet("驻楼企业司法记录与招投标")
        ws5.views.sheetView[0].showGridLines = True
        _set_col_widths(ws5, {1: 28, 2: 22, 3: 14, 4: 16, 5: 18, 6: 26, 7: 26, 8: 12, 9: 26})
        ws5["A1"] = f"{model.get('subject_name', '目标企业')} · 重点驻楼企业司法记录与招投标情况"
        ws5["A1"].font = TITLE_FONT
        ws5.merge_cells("A1:I1")
        _style_header(ws5, 4, ["核查企业", "所在楼宇", "入驻分类", "所属行业", "关联属性", "当前存续或近12个月新增", "历史记录", "标讯数", "走访建议"])
        ws5.freeze_panes = "A5"
        t_probes = list(forensics.get("tenant_probes") or [])
        if t_probes:
            _write_rows(
                ws5,
                5,
                [
                    [
                        x.get("name"), x.get("building"), x.get("settle_class"), x.get("industry"),
                        x.get("entity_relation", "外部潜在客源"),
                        x.get("current_risk_flags") or x.get("risk_flags"),
                        x.get("historical_risk_flags") or "无历史涉诉",
                        x.get("bid_total"), x.get("sweep_priority"),
                    ]
                    for x in t_probes
                ],
                num_cols={8},
            )
        else:
            _write_rows(ws5, 5, [[f"已核查 {fkpis.get('probed_tenants', 0)} 家重点主体，所查范围内未列需复核的司法记录或近期招投标公告", "-", "-", "-", "-", "-", "-", 0, "-"]])

    wb.save(output_path)
    return output_path
