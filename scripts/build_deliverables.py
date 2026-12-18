#!/usr/bin/env python3
"""V3 Step 2 — Compile data.json (+ optional ai_insights.json) into confirmed deliverables.

Enforces the exact V3 mode-specific deliverable matrix for `building-skill`:
  - ``building_compare``: HTML看板 + Word专报 + data.json
  - ``footprint``:        HTML看板 + Word专报 + data.json
  - ``enterprise``:       HTML看板 + Word专报 + Excel台账 + data.json
  - ``building``:         HTML看板 + Word专报 + Excel台账 + data.json
  - ``region_scan``:      HTML看板 + Word专报 + Excel台账 + data.json

Retires `.md` IM briefs and standalone `.pdf` exports across all 5 modes (`--pdf` is accepted
as a harmless no-op CLI flag for backward compatibility), purges stale retired files in
`output_dir`, applies institutional reading-flow (`数据洞察` + bottom expanded appendix), and
executes `verify_gate.py` at completion.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import pathlib
import re
import sys
from typing import Any, Dict, List, Mapping, Optional, Set

from common import json_dumps, print_json
from v2_visual_kit import (
    enhance_flagship_html,
    sanitize_scope_copy,
)
from verify_gate import verify_directory

_LEGACY_BUILDING_COPY = {
    "头部标杆深度体检": "重点核查的楼宇",
    "个「网点×实体×中标」三轨共振核心省份": "个同时有网点、子公司和中标记录的省份",
    "省达成「网点×实体×中标」三轨共振": "省同时有网点、在营子公司和中标记录",
    "「网点×实体×中标」三轨共振": "同时有网点、在营子公司和中标记录",
    "跨省三轨共振核心省": "有网点、子公司和中标记录的省份",
    "三轨共振核心省份": "有网点、子公司和中标记录的省份",
    "三轨共振核心省": "网点、子公司及中标",
    "网点与商机双驱省": "办公及中标记录",
    "实体/网点驻扎省": "有网点或子公司",
    "异地触点/商机渗透省": "其他办公或标讯记录",
    "跨省三轨协同格局": "办公网点、子公司与中标分布",
    "实体办公与空壳核验": "注册地址与实际办公地址核对",
    "异地办公与空壳挂靠风控尽调": "注册地址与实际办公地址核对",
    "空壳挂靠核验": "办公地址核对",
    "空壳核验": "办公地址核对",
    "投资/控股壳": "投资或控股类子公司",
    "属典型集团控股架构而非空壳": "主要办公网点登记在子公司名下",
    "控股母体·实体运营承载于全资子公司": "多数已核查的办公网点登记在全资子公司名下",
    "全国化多点实体运营（高实体真实度）": "已发现跨地区办公记录",
    "股权穿透实锤": "工商股权记录确认",
    "常领先工商变更 6–12 个月反映扩编": "实际启用情况待核实",
    "高风险关注（存在当前存续或近12月实质红线风险）": "有当前存续或近12个月新增的司法事项需复核",
    "当前及历史均无红线命中": "已核查的公开司法资料中未发现相关事项",
    "当前红线预警（先核验后拜访）": "需核实司法记录后再联系",
    "当期红线": "近期司法记录",
    "（高危红线）": "",
    "司法风险按近12个月与12个月前双轨分层，不将历史已结陈案等同于当前红线违约": "分列当前存续、近12个月新增与历史记录",
    "直接导出配套 Excel 走访名录与 CSV，按「实际办公 + 无红线 + 有招投标活跃」优先上门拜访，跳过挂靠空壳与司法红线主体。": "可先联系已核实在园区办公且有招投标记录的企业。存在待核实司法事项的企业需逐项核对。",
    "导出配套 CSV/Excel 走访名录，按「无红线 + 有招投标活跃」优先上门拜访，跳过风险预警及集团内部自用主体以提升走访人效。": "可先联系有招投标记录的非关联企业。存在待核实司法事项的企业需逐项核对。",
    "物业与招商运营应对需复核司法记录的租户提前核查租金履约与押金覆盖，同时对无红线且招投标活跃的高增长租户优先跟进扩租续约需求。": "续租前可核对相关租户的租金支付与押金情况。有招投标记录的租户可另行询问扩租或续租需求。",
    "无红线且招采活跃": "有招采记录且未发现需复核司法事项",
    "无红线且招投标活跃": "有招投标记录且未发现需复核司法事项",
    "重点红线核查：失信被执行 0 条、限制高消费 0 条；": "",
    "重点红线核查": "司法记录核查",
    "司法红线预警": "需复核的司法记录",
    "司法红线": "需复核的司法记录",
    "红线租户": "需复核司法记录的租户",
    "无红线高潜标讯客源": "有招投标记录且未发现需复核司法事项的企业",
    "无红线招投标高活租户": "有招投标记录且未发现需复核司法事项的租户",
    "无红线且招采活跃的高潜客户": "有招采记录且未发现需复核司法事项的企业",
    "司法风控时效双轨画像": "当前存续、近 12 个月新增及历史司法记录",
    "司法风险时效分层对照（当前近12月 vs 历史12月前）": "近期及历史司法记录",
    " ｜ 区分近期动态与历史陈案": "",
    "司法风控时效双轨": "近期及历史司法记录",
    "并完成五维省市规范对齐与司法风险时效双轨拆分": "统一省市名称，并按日期和状态列示司法记录",
    "并完成司法涉诉近12月与历史双轨分层": "并分别列示当前存续、近 12 个月新增及历史涉诉记录",
    "司法涉诉记录时效分层（近12月 vs 历史陈案）": "涉诉记录日期与状态",
    "执行当前存续/近12个月与历史陈案双轨隔离，优先提示近期实质动态": "分别列示当前存续或近 12 个月新增的事项与历史记录",
    "低风险清洁": "已核查的公开资料中未发现相关记录",
    "当前清洁 · 仅存历史记录": "仅发现历史记录",
    "楼宇含金量": "楼宇配套与入驻企业",
    "含金量评级": "楼宇参考等级",
    "含金量定级": "楼宇参考等级",
    "空置/加速外流关注": "企业净流出增加",
    "空置/流失关注": "经营异常、存续或迁移情况需复核",
    "楼宇空置与存续健康预警": "楼宇企业存续和迁移情况",
    "载体存在空置/异常或净流出关注": "载体存在经营异常、存续或迁移情况需复核",
    "高潜活跃客户（含标讯）": "有招投标记录的联系对象",
    "多载体横向对标与选址优胜研判": "办公场所选址比较",
    "加速净流出（招商挖角/搬迁外溢窗口）": "企业净流出增加",
    "招商挖角/外溢窗口": "企业净流出增加",
    "持续扩张吸纳（高景气载体）": "持续净流入",
    "高价值招商窗": "优先核实迁出企业需求",
    "企业选址优先锁定科创密度高且净流向稳健的载体": "选址时可比较入驻企业结构、租金和净流向",
    "园区招商可针对加速净流出载体定向挖掘外溢客群": "可了解近期迁出企业的办公需求",
    "周边产业园招商、商办经纪与搬迁/IT集成服务商可立即定向挖掘该园区外溢的高企与专精特新客群": "联系企业前，先核实迁出名单及办公场地、装修和搬迁需求",
}
_LEGACY_BUILDING_DISPLAY_KEYS = {
    "abstract", "action", "attention_points", "attention_text", "basis", "body", "conclusion", "detail",
    "evidence", "executive_summary", "feature", "headline", "highlight_text", "hint", "interpretation",
    "label", "level", "limit", "methodology", "note", "recommendation", "risk_flags", "scenario",
    "sentence", "signal", "status", "summary", "sweep_priority", "synergy_tier", "tag", "title", "topic",
    "value", "verdict", "subtitle", "reference_basis", "data_scope", "summary_text", "问题类型", "发现情况", "处理方式",
}


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\s]+', "_", str(name or "").strip()).strip("_")
    return (cleaned or "企业分析")[:40]


def _merge_ai_insights(payload: Dict[str, Any], insights: Mapping[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(payload)
    if isinstance(insights, Mapping) and isinstance(insights.get("data_insights"), list) and insights.get("data_insights"):
        out["data_insights"] = list(insights["data_insights"])
        out["data_insights_source"] = "ai_override"
    ds = out.setdefault("data_source", {})
    exec_hl = insights.get("executive_highlights")
    if isinstance(exec_hl, list) and exec_hl:
        out["executive_highlights"] = [dict(c) for c in exec_hl if isinstance(c, Mapping) and c.get("body")][:4]
    if isinstance(insights.get("executive_summary"), list) and insights["executive_summary"]:
        out["executive_summary"] = [str(x) for x in insights["executive_summary"] if str(x).strip()]
    if isinstance(insights.get("insights"), list) and insights["insights"]:
        out["insights"] = [dict(x) for x in insights["insights"] if isinstance(x, Mapping)]
    if insights.get("summary"):
        out["summary"] = str(insights["summary"])
    ds["ai_insights_applied"] = True
    ds["ai_insights_at"] = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    return out


def _scrub_user_copy(obj: Any, *, key: str = "") -> Any:
    if key in (
        "mcp_server", "mcp_servers", "server", "server_name", "server_dir",
        "tool", "tools", "analysis_mode", "keywordType", "schema_version",
        "report_type", "domain", "kind", "path", "url", "subject", "raw", "raw_records", "raw_calls",
    ):
        return obj
    if key == "products" and isinstance(obj, list):
        return [_scrub_user_copy(x) for x in obj]
    if isinstance(obj, str):
        if key in _LEGACY_BUILDING_DISPLAY_KEYS or (key == "name" and obj in _LEGACY_BUILDING_COPY):
            obj = re.sub(
                r"近12月新增 (\d+) 类动态 vs 历史12月前 (\d+) 类陈案",
                r"当前存续或近 12 个月新增事项 \1 类，历史事项 \2 类",
                obj,
            )
            for old, new in _LEGACY_BUILDING_COPY.items():
                obj = obj.replace(old, new)
        return sanitize_scope_copy(obj).replace("接口原始精度", "原始披露精度")
    if isinstance(obj, list):
        return [_scrub_user_copy(x, key=key) for x in obj]
    if isinstance(obj, dict):
        return {k: _scrub_user_copy(v, key=str(k)) for k, v in obj.items()}
    return obj


def _clean_v2_bundle(payload: Mapping[str, Any]) -> Dict[str, Any]:
    out = _scrub_user_copy(copy.deepcopy(dict(payload)))
    out["schema_version"] = "v2"
    ds = out.setdefault("data_source", {})
    ds.pop("semantic_review", None)
    for k in ("abstract", "summary"):
        if out.get(k):
            out[k] = sanitize_scope_copy(out[k])
    if isinstance(out.get("executive_summary"), list):
        out["executive_summary"] = [sanitize_scope_copy(x) for x in out["executive_summary"]]
    if isinstance(out.get("caliber"), dict) and out["caliber"].get("limit"):
        out["caliber"]["limit"] = sanitize_scope_copy(out["caliber"]["limit"])
    return out


def _purge_stale_deliverables(out_dir: pathlib.Path, keep_paths: Set[pathlib.Path]) -> List[str]:
    """Remove any retired (.md, .pdf, legacy report.html/md, retired mode .xlsx) or stale files in out_dir."""
    removed: List[str] = []
    deliverable_suffixes = {".html", ".docx", ".xlsx", ".md", ".pdf", ".pptx"}
    for child in sorted(out_dir.iterdir()):
        if not child.is_file():
            continue
        if child.suffix.lower() not in deliverable_suffixes:
            continue
        if child.resolve() in keep_paths:
            continue
        child.unlink(missing_ok=True)
        removed.append(child.name)
    return removed


def compile_deliverables(
    payload: Mapping[str, Any],
    output_dir: pathlib.Path,
    *,
    ai_insights: Optional[Mapping[str, Any]] = None,
    emit_pdf: bool = False,
) -> Dict[str, Any]:
    # emit_pdf is intentionally accepted as a harmless no-op per V3 deliverable spec (PDF retired -> Word .docx).
    _ = emit_pdf

    _ndg_dir = str(pathlib.Path(__file__).resolve().parent)
    if _ndg_dir not in sys.path:
        sys.path.insert(0, _ndg_dir)
    from no_data_guard import abort_if_no_data as _abort_if_no_data
    _abort_if_no_data(payload, domain_slug="building-skill", domain_label="楼宇园区与办公选址")

    out_dir = pathlib.Path(output_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    bundle = _clean_v2_bundle(payload)
    if isinstance(ai_insights, Mapping) and ai_insights:
        bundle = _merge_ai_insights(bundle, _scrub_user_copy(ai_insights))

    from report_evidence import enrich_report
    enrich_report(bundle, "building")

    # Pre-compute synchronized one-sentence Data Insights before HTML/DOCX rendering
    from data_insights_engine import build_data_insights as _build_di
    bundle["data_insights"] = _build_di(bundle)

    import compose_report as _domain_entry
    mode = _domain_entry.detect_analysis_mode(bundle)
    raw_deliverables = list(_domain_entry.generate_deliverables(bundle, out_dir) or [])

    # Keep only V3-confirmed emitted files (strictly never .md or .pdf, and never .xlsx on building_compare/footprint)
    allow_xlsx = mode in ("enterprise", "building", "region_scan")
    deliverables: List[Dict[str, str]] = []
    emitted_paths: Set[pathlib.Path] = set()
    for item in raw_deliverables:
        p = pathlib.Path(str(item.get("path") or ""))
        if not p.is_file():
            continue
        suf = p.suffix.lower()
        if suf in (".md", ".pdf"):
            p.unlink(missing_ok=True)
            continue
        if suf == ".xlsx" and not allow_xlsx:
            p.unlink(missing_ok=True)
            continue
        if suf == ".html":
            raw_html = p.read_text(encoding="utf-8")
            p.write_text(enhance_flagship_html(raw_html, bundle), encoding="utf-8")
        deliverables.append(dict(item))
        emitted_paths.add(p.resolve())

    # Apply institutional Word flow (colored one-sentence 数据洞察 at top + clean bottom appendices)
    from report_layout_flow import apply_institutional_docx_flow as _apply_docx_flow
    for item in deliverables:
        p = pathlib.Path(str(item.get("path") or ""))
        if p.is_file() and p.suffix.lower() == ".docx":
            _apply_docx_flow(p, bundle)

    data_path = (out_dir / "data.json").resolve()
    emitted_paths.add(data_path)
    deliverables.append({"kind": "data_json", "title": "结构化分析数据包", "path": str(data_path)})

    # Purge all stale/retired files (.md, .pdf, retired .xlsx, legacy report.html/md, old renamed outputs)
    purged_files = _purge_stale_deliverables(out_dir, emitted_paths)

    bundle["deliverables"] = deliverables
    data_path.write_text(json_dumps(bundle, pretty=True), encoding="utf-8")

    from workbook_metric_sheet import add_workbook_metrics
    add_workbook_metrics(deliverables, bundle, sanitize_scope_copy=sanitize_scope_copy)

    from html_report_style import apply_html_style
    apply_html_style(deliverables, bundle)

    from workbook_style import style_deliverables
    style_deliverables(deliverables, bundle)

    gate = verify_directory(out_dir)
    return {
        "ok": gate["ok"],
        "analysis_mode": mode,
        "output_dir": str(out_dir),
        "ai_insights_applied": bool((bundle.get("data_source") or {}).get("ai_insights_applied")),
        "deliverables": deliverables,
        "purged_stale_files": purged_files,
        "verify_gate": gate,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="V3 Step 2: Compile data.json (+ optional ai_insights.json) into confirmed deliverables.")
    parser.add_argument("--input", required=True, help="Input data.json path")
    parser.add_argument("--insights", help="Optional ai_insights.json from host AI agent")
    parser.add_argument("--output-dir", required=True, help="Output directory")
    parser.add_argument("--pdf", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()

    payload = json.loads(pathlib.Path(args.input).expanduser().resolve().read_text(encoding="utf-8"))
    ai_ins = json.loads(pathlib.Path(args.insights).expanduser().resolve().read_text(encoding="utf-8")) if args.insights else None
    res = compile_deliverables(payload, pathlib.Path(args.output_dir), ai_insights=ai_ins, emit_pdf=args.pdf)
    print_json(res)
    if not res["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
