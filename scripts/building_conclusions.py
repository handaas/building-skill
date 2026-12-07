#!/usr/bin/env python3
"""Executive Conclusion Synthesis Engine for building-skill (Severity x Confidence ranked, sample-gated)."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

_SEV_WEIGHT = {
    "P0红线": 100.0,
    "P0阻断": 100.0,
    "高关注": 86.0,
    "合规核查(控股/管理)": 82.0,
    "合规核查(集团关联)": 74.0,
    "合规核查": 74.0,
    "中关注": 66.0,
    "核心发现": 58.0,
    "样本观察": 48.0,
    "提示参考": 42.0,
}

_PROTECTED_PHRASES = (
    "未提供当事人角色",
    "未按事件去重",
    "跨产品数量不可相加",
    "不代表独立案件数",
    "负面舆情提示",
    "主体未确认",
    "未返回下游行业",
    "不作违法定性",
    "采购侧统计为空，不能据此宣称该企业存在采购需求",
)

_PROTECTED_FEATURES = (
    "司法记录核验",
    "关联投资与司法暴露",
    "扩张活动与司法暴露",
    "扩张活动交叉线索",
    "采购与中标角色区分",
    "负面舆情提示",
)

_GAP_PREFIXES = ("主体解析受阻", "数据缺口", "数据状态", "输入未唯一")

_HEDGE_ONLY_RE = re.compile(
    r"(仅描述|仅表示|仅为|仅说明|仅按|不能据此|不代表|不等同|不直接|不作|不推断|不足以)"
)
_ACTION_RE = re.compile(r"(建议|优先|应当|核查|核验|跟进|重点|立即|纳入|锁定|预警|排查|切入|拓展)")


def _s(v: Any, default: str = "-") -> str:
    if v in (None, "", [], {}):
        return default
    return " ".join(str(v).split()) or default


def _num(v: Any) -> Optional[float]:
    if v in (None, "", "-", "—") or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r"-?\d+(?:\.\d+)?", str(v).replace(",", ""))
    return float(m.group(0)) if m else None


def _is_blocked_or_empty(report: Mapping[str, Any]) -> bool:
    subj = report.get("subject") or {}
    ds = report.get("data_source") or {}
    qr = ds.get("quality_report") or {}
    if subj.get("blocked_reason") or subj.get("requires_confirmation") or ds.get("blocked_reason"):
        return True
    if subj.get("resolved") is False:
        return True
    if "populated_sections" in qr and int(qr.get("populated_sections") or 0) == 0:
        return True
    return False


def _pagination_gate(report: Mapping[str, Any]) -> Dict[str, Any]:
    """Compute sample-size gate and truncation status from pagination + data_hygiene."""
    ds = report.get("data_source") or {}
    pag = ds.get("pagination") or {}
    hyg = ds.get("data_hygiene") or {}
    truncated: List[Tuple[str, int, int]] = []
    max_total = 0
    total_fetched = 0
    items = pag.items() if isinstance(pag, Mapping) else []
    for lbl, info in items:
        if not isinstance(info, Mapping):
            continue
        f = int(info.get("fetched") or info.get("count") or 0)
        t = int(info.get("total") or 0)
        total_fetched += f
        max_total = max(max_total, t)
        if t > f and f > 0:
            truncated.append((str(lbl), f, t))
    clean_n = int(hyg.get("clean_records") or hyg.get("clean_rows") or hyg.get("raw_records") or hyg.get("raw_total") or total_fetched or 0)
    small_truncated = any(f < 30 and t > f for _, f, t in truncated)
    return {
        "clean_n": clean_n,
        "max_total": max_total,
        "truncated": truncated,
        "small_truncated": small_truncated,
    }


def _detail_conf(sample_n: int, gate: Mapping[str, Any], *, is_stats: bool = False, is_l4: bool = False) -> Tuple[str, float]:
    if is_l4:
        return "高置信(多维交叉核验)", 1.0
    if is_stats:
        return "高置信(全量统计)", 0.95
    trunc = gate.get("truncated") or []
    if sample_n >= 30:
        return f"中置信(样本{sample_n}条)", 0.85
    if trunc and sample_n > 0:
        lbl, f, t = trunc[0]
        return f"样本观察({f}/{t}条，建议--max-pages 5)", 0.68
    if sample_n > 0:
        return f"样本观察(样本{sample_n}条)", 0.72
    return "线索观察(待补采)", 0.60


def _mk(
    severity: str,
    confidence: str,
    conf_score: float,
    layer: str,
    headline: str,
    evidence: str,
    action: str,
) -> Dict[str, Any]:
    sev = severity.strip() or "核心发现"
    w = _SEV_WEIGHT.get(sev, 52.0) * max(0.5, min(1.0, conf_score))
    act = action.strip().rstrip("。")
    if not act.startswith("建议"):
        act = "建议" + act
    hl = headline.strip().rstrip("。")
    ev = evidence.strip().rstrip("。")
    return {
        "severity": sev,
        "confidence": confidence,
        "score": round(w, 1),
        "layer": layer,
        "headline": hl,
        "evidence": ev,
        "action": act + "。",
        "summary_line": f"【{sev}｜{confidence}】{hl}；{act}。",
    }


def _apply_conclusions(
    report: Dict[str, Any],
    forensics_key: str,
    findings: List[Dict[str, Any]],
    *,
    consolidated_limit_note: str = "",
) -> Dict[str, Any]:
    if not findings:
        return report

    # Deduplicate by headline prefix and rank by severity * confidence
    seen: set[str] = set()
    uniq: List[Dict[str, Any]] = []
    for item in sorted(findings, key=lambda x: (-float(x.get("score") or 0), x.get("headline", ""))):
        key = re.sub(r"\s+", "", item.get("headline", ""))[:26]
        if not key or key in seen:
            continue
        seen.add(key)
        uniq.append(item)

    top = uniq[:6]
    for idx, item in enumerate(top, 1):
        item["rank"] = idx

    # Store structured conclusions under forensics (never affects quality_report section count)
    core = report.setdefault("core_analysis", {})
    fobj = core.get(forensics_key)
    if isinstance(fobj, dict):
        fobj["synthesized_conclusions"] = top
    else:
        report["synthesized_conclusions"] = top

    # 1. Wire executive_summary: preserve leading gap lines, then Top 5 ranked conclusions
    existing_exec = list(report.get("executive_summary") or [])
    gap_lines = [str(x) for x in existing_exec if any(str(x).startswith(p) for p in _GAP_PREFIXES)]
    new_exec = gap_lines + [c["summary_line"] for c in top[:5]]
    report["executive_summary"] = list(dict.fromkeys(new_exec))

    # 2. Wire insights: prepend actionable forensic insights + retain protected compliance insights
    old_insights = [x for x in (report.get("insights") or []) if isinstance(x, Mapping)]
    protected: List[Dict[str, Any]] = []
    other_informative: List[Dict[str, Any]] = []
    for ins in old_insights:
        feat = str(ins.get("feature") or "")
        blob = f"{feat} {ins.get('evidence', '')} {ins.get('interpretation', '')}"
        if feat in _PROTECTED_FEATURES or any(p in blob for p in _PROTECTED_PHRASES):
            protected.append(dict(ins))
        elif _ACTION_RE.search(str(ins.get("interpretation") or "")) and not _HEDGE_ONLY_RE.search(str(ins.get("interpretation") or "")):
            other_informative.append(dict(ins))

    synth_insights: List[Dict[str, Any]] = [
        {
            "feature": f"[{c['severity']}] {c['layer']}",
            "evidence": f"{c['evidence']}（{c['confidence']}）。",
            "interpretation": f"{c['headline']}；{c['action']}",
        }
        for c in top[:5]
    ]
    report["insights"] = synth_insights + protected + other_informative[:2]

    # 3. Consolidate boundary disclaimer once in caliber.limit
    caliber = report.get("caliber")
    if isinstance(caliber, dict):
        gate = _pagination_gate(report)
        extra_bits: List[str] = []
        if consolidated_limit_note and consolidated_limit_note not in str(caliber.get("limit") or ""):
            extra_bits.append(consolidated_limit_note)
        if gate["small_truncated"]:
            lbl, f, t = gate["truncated"][0]
            gate_txt = f"采样边界提示：{lbl}当前仅采集 {f}/{t} 条，明细级规律标注为「样本观察」，如需全量统计请使用 --max-pages 5 或更高预算。"
            if "采样边界提示" not in str(caliber.get("limit") or ""):
                extra_bits.append(gate_txt)
        if extra_bits:
            caliber["limit"] = (str(caliber.get("limit") or "").rstrip("；。") + "；" + "；".join(extra_bits)).lstrip("；")

    return report


def _extract_findings(report: Mapping[str, Any]) -> List[Dict[str, Any]]:
    subj = report.get("subject") or {}
    mode = str(subj.get("analysis_mode") or "enterprise")
    is_building_mode = mode in ("building", "building_compare", "region_scan")
    core = report.get("core_analysis") or {}
    f = core.get("building_forensics") or {}
    fk = f.get("summary_kpis") or {}
    gate = _pagination_gate(report)
    n = len(core.get("office_details") or [])
    out: List[Dict[str, Any]] = []

    if not is_building_mode and n > 0:
        conf, cs = _detail_conf(n, gate)
        out.append(_mk(
            "核心发现", conf, cs, "L3办公网点与空间布局",
            f"采集清洗企业办公/楼宇线索 {n} 条，识别关联同址/同园群组 {len(f.get('sibling_clusters') or [])} 组、空置/搬迁预警 {len(f.get('vacancy_and_risk') or [])} 项",
            "严格基于公开办公地址与楼宇入驻记录，不推定房产所有权",
            "通过空间扫楼大屏规划线下拜访路线，并在拜访前电话核实前台实际驻场状态",
        ))
    # Regional 3-tier funnel lead finding (region_scan)
    rf = core.get("region_funnel") if isinstance(core.get("region_funnel"), Mapping) else {}
    cand_rows = list(core.get("building_query") or [])
    if mode == "region_scan" and rf and cand_rows:
        reg_tot = int(rf.get("region_total") or len(cand_rows))
        cand_n = int(rf.get("candidate_pool_count") or len(cand_rows))
        swept_n = int(rf.get("deep_swept_count") or len(f.get("building_comparison") or []))
        scale_100 = int(rf.get("scale_100_plus_count") or 0)
        dists = list(rf.get("district_distribution") or [])
        dist_txt = "、".join(f"{d.get('district')}({d.get('carrier_count')}个)" for d in dists[:4]) if dists else "目标区域多片区"
        top5_txt = " · ".join(
            f"{c.get('楼宇名称', '-')}({c.get('入驻企业数', '-')}家)"
            for c in cand_rows[:5]
        )
        rem_n = max(0, cand_n - swept_n)
        out.append(_mk(
            "高关注",
            "高置信(全量统计)", 0.97, "区域载体三级漏斗与区县集聚格局",
            f"目标区域在册载体总量达 {reg_tot:,} 个，多维去重构建 {cand_n} 个优选高规模载体榜（覆盖 {dist_txt}，其中百企以上载体 {scale_100} 个），并完成前 {swept_n} 大标杆载体全维深度体检",
            f"优选榜头部载体：{top5_txt}",
            f"建议按区县与百企规模梯度规划扫楼路线，优先进驻前 {swept_n} 大深度体检园区开展集中陌拜，其余 {rem_n} 个优选候选载体按区县排期梯次跟进",
        ))

    # Multi-building horizontal comparison lead finding (building_compare / region_scan)
    cmp_rows = list(f.get("building_comparison") or [])
    if is_building_mode and len(cmp_rows) >= 2:
        top_tech = max(cmp_rows, key=lambda r: (int(r.get("high_tech_count") or 0) + int(r.get("giant_count") or 0), int(r.get("total_enterprises") or 0)))
        top_scale = max(cmp_rows, key=lambda r: int(r.get("total_enterprises") or 0))
        out.append(_mk(
            "高关注" if any(r.get("is_accelerating_outflow") for r in cmp_rows) else "核心发现",
            "高置信(全量统计)", 0.96, "多载体横向对标与选址优胜研判",
            f"横向对标 {len(cmp_rows)} 栋目标楼宇/园区：科创名企浓度领先为「{top_tech['building']}」（高企 {top_tech['high_tech_count']} / 专精特新 {top_tech['giant_count']}），入驻体量最大为「{top_scale['building']}」（{top_scale['total_enterprises']:,} 家）",
            " · ".join(f"{r['building']}({r['prestige_tier']}/{r['highlight_text']})" for r in cmp_rows[:3]),
            "建议企业选址优先锁定科创密度高且净流向稳健的载体；园区招商可针对加速净流出载体定向挖掘外溢客群",
        ))

    vr = [x for x in (f.get("vacancy_and_risk") or []) if isinstance(x, Mapping) and str(x.get("risk_level") or "") != "健康活跃"]
    if vr:
        conf, cs = ("高置信(全量统计)", 0.90) if is_building_mode else _detail_conf(n, gate)
        v0 = vr[0]
        v_ev = f"实际办公占比 {v0.get('actual_office_ratio', '-')}；{v0.get('abnormal_or_inactive_hint', '-')}；{v0.get('yearbook_net_flow', '-')}"
        out.append(_mk(
            "中关注", conf, cs, "L3楼宇空置与存续健康预警",
            f"检出 {len(vr)} 栋载体存在空置/异常或净流出关注（首项：「{v0.get('building') or '-'}」定级 {v0.get('risk_level')}）",
            v_ev,
            "核查楼宇空置率、租户结构与周边竞争载体分流趋势，招商侧可定向触达外溢客群，选址侧需核验物业运营稳定性",
        ))
    ae = core.get("affiliate_expansion") or {}
    if isinstance(ae, Mapping) and ae.get("enabled") and ae.get("probed"):
        probed_subs = int(ae.get("probed_subsidiaries_count") or 0)
        hit_subs = int(ae.get("hit_subsidiaries_count") or 0)
        add_rec = int(ae.get("added_office_records") or 0)
        nc = list(ae.get("net_new_cities") or [])
        nb = list(ae.get("net_new_buildings") or [])
        subs = list(ae.get("subsidiary_profiles") or [])
        top_names = "、".join(str(s.get("name") or "") for s in subs[:2] if isinstance(s, Mapping) and s.get("name"))
        if probed_subs > 0 and (add_rec > 0 or nc or nb):
            is_holding_jump = (n < 15 and add_rec >= max(10, n * 2))
            sev = "高关注" if is_holding_jump else "核心发现"
            out.append(_mk(
                sev, "高置信(深度穿透核验)", 0.96, "全资运营子公司空间穿透",
                f"穿透 {probed_subs} 家成熟全资运营子公司（命中 {hit_subs} 家），在母体直属 {n} 条网点之外补齐办公记录 +{add_rec} 条、净新增城市 {len(nc)} 座、净新增楼宇 {len(nb)} 栋"
                + (f"（主力实体：{top_names}）" if top_names else ""),
                f"扫描对外投资 {ae.get('total_invest_scanned', 0)} 条，过滤投资/控股壳 {ae.get('wholly_shells_filtered', 0)} 家；主主体与全资子公司口径严格分层列示",
                "结合母体直属与全资运营基地双层地图规划大客户区域拜访，避免因仅查控股母体漏掉真实核心办公楼宇与全国网点",
            ))

    # High-value commercial scenario findings (building prestige, accelerating outflow, onsite partners, recruiting leads)
    prestige_rows = list(f.get("building_prestige_profiles") or [])
    outflow_parks = [p for p in prestige_rows if isinstance(p, Mapping) and p.get("is_accelerating_outflow")]
    if outflow_parks:
        op = outflow_parks[0]
        out.append(_mk(
            "高关注", "高置信(全量统计)", 0.94, "楼宇加速外流与高企招商窗口",
            f"「{op.get('building')}」定级 {op.get('prestige_tier')}（聚集 {op.get('elite_summary')}），但近 3 年呈加速净流出（{op.get('yearbook_series')}）",
            f"硬件参考：{op.get('hardware_spec')}；高资本租户占比 {op.get('high_capital_ratio')}、成熟租户占比 {op.get('mature_tenant_ratio')}",
            "周边产业园招商、商办经纪与搬迁/IT集成服务商可立即定向挖掘该园区外溢的高企与专精特新客群",
        ))
    elif prestige_rows:
        bp = prestige_rows[0]
        if int(bp.get("high_tech_count") or 0) > 0 or int(bp.get("giant_count") or 0) > 0:
            out.append(_mk(
                "核心发现", "高置信(全量统计)", 0.90, "商办楼宇含金量与名企密度",
                f"「{bp.get('building')}」定级 {bp.get('prestige_tier')}（{bp.get('elite_summary')}），高资本租户占比 {bp.get('high_capital_ratio')}、成熟租户占比 {bp.get('mature_tenant_ratio')}",
                f"近3年趋势：{bp.get('yearbook_trend')}（{bp.get('yearbook_series')}）",
                "适合作为高密度大客户集中扫楼与标杆商办选址重点载体",
            ))

    partners = list(f.get("onsite_ecosystem_partners") or [])
    if partners:
        p0 = partners[0]
        out.append(_mk(
            "核心发现", "高置信(多维交叉核验)", 0.88, "园区异地驻场外包与生态伙伴",
            f"在目标园区内识别 {len(partners)} 家跨城驻场企业（首家：{p0.get('enterprise')}，注册于 {p0.get('reg_city')} 实际驻场于 {p0.get('office_city')}·{p0.get('building')}，属性：{p0.get('role_hint')}）",
            "通过比对驻楼企业工商注册城市与实际驻场园区城市自动甄别",
            "优先评估其与目标企业的驻场交付/人力外包关联，作为切入大客户生态合作或园区配套服务的突破口",
        ))

    exp_leads = list(f.get("expansion_and_relocation_leads") or [])
    rec_lead = next((x for x in exp_leads if isinstance(x, Mapping) and "招聘先导" in str(x.get("signal_kind") or "")), None)
    if rec_lead:
        out.append(_mk(
            "中关注", "中置信(多源交叉)", 0.84, "招聘先导新办公落点商机",
            f"捕获招聘先导新落点（{rec_lead.get('target')}）：{rec_lead.get('evidence')}",
            "招聘信息披露的新办公楼宇往往领先工商登记变更 6–12 个月",
            str(rec_lead.get("commercial_action") or "优先围绕招聘活跃新落点跟进办公设备、IT集成与扩租服务"),
        ))

    sr = f.get("offsite_and_shell_risk") or {}
    if isinstance(sr, Mapping) and sr.get("risk_level") == "中关注":
        out.append(_mk(
            "中关注", "高置信(全量统计)", 0.90, "异地办公与注册地核验提示",
            f"实体核验定级「{sr.get('verdict')}」（{sr.get('reg_activity_note')}）",
            f"办公格局：{sr.get('layout_pattern')}",
            "开展授信、大额签约或供应商准入前，建议优先核验实际活跃办公场所与租赁凭证",
        ))

    tp = list(f.get("tenant_probes") or [])
    if tp:
        ext_tp = [x for x in tp if isinstance(x, Mapping) and not x.get("is_group_affiliate")]
        aff_tp = [x for x in tp if isinstance(x, Mapping) and x.get("is_group_affiliate")]
        risky = [x for x in ext_tp if (x.get("is_high_risk") or x.get("has_risk") or "高" in str(x.get("severity") or ""))]
        active_bid = [x for x in ext_tp if int(x.get("bid_total") or 0) > 0 and not x.get("is_high_risk")]
        conf, cs = _detail_conf(len(tp), gate, is_l4=True)
        if is_building_mode:
            out.append(_mk(
                "中关注" if risky else "核心发现", conf, cs, "L4驻楼租户违约风控与标讯穿透",
                f"对目标楼宇重点实驻租户穿透 {len(tp)} 家：检出司法红线预警 {len(risky)} 家、无红线招投标高活租户 {len(active_bid)} 家",
                "交叉核验楼内实驻企业公开司法风险与招采活跃度",
                "招商运营侧应对红线租户提前核查履约续租风险；B2B 扫楼侧优先上门拜访无红线且招采活跃的高潜客户",
            ))
        else:
            aff_note = f"（已自动识别隔离 {len(aff_tp)} 家集团内部关联实体）" if aff_tp else ""
            out.append(_mk(
                "中关注" if risky else "核心发现", conf, cs, "L4驻楼企业风控与标讯穿透",
                f"穿透 {len(tp)} 家同楼驻楼企业{aff_note}：外部客源中检出司法风险预警 {len(risky)} 家、无红线高潜标讯客源 {len(active_bid)} 家",
                "交叉核验外部驻楼企业司法风险与招采记录，并结合股权关系隔离集团全资/控股实体",
                "优先拜访同楼层招采活跃且无司法红线的外部企业，同步过滤风险预警与集团内部自用实体",
            ))
    return out


def synthesize_building_conclusions(report: Dict[str, Any]) -> Dict[str, Any]:
    """Synthesize top ranked, numbered, confidence-tagged, actionable conclusions from L3+L4 forensics."""
    if not isinstance(report, dict) or _is_blocked_or_empty(report):
        return report
    findings = _extract_findings(report)
    if not findings:
        return report
    return _apply_conclusions(
        report,
        "building_forensics",
        findings,
        consolidated_limit_note="所有口径局限与样本边界已统一收口至本附录，结论严格基于已返回客观数据与标注置信度。",
    )
