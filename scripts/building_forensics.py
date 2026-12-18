#!/usr/bin/env python3
"""L3 tenant industry cluster, vacancy/revoked risk & sibling-entity cluster forensics + L4 tenant probe for building-skill."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple


_PREFIX_STOP = re.compile(
    r"(有限|股份|责任|公司|集团|科技|技术|信息|数据|智能|咨询|管理|投资|控股|贸易|实业|电子|网络|软件|服务|中心|研究院|合伙|事务所|分部|分公司|计算机|系统|数码|云计算|终端|汽车|电池|能源|地产|置业|建设|工程|通信|传媒|金融|资本|商业|商贸|物流|制造).*"
)
_REGION_PREFIX = re.compile(
    r"^(?:北京|上海|天津|重庆|广州|深圳|杭州|南京|苏州|成都|武汉|长沙|西安|佛山|东莞|珠海|惠州|宁波|厦门|青岛|济南|合肥|郑州|广东|浙江|江苏|四川|湖北|湖南|福建|山东|中国|中华|华夏|华南|华东|华北|大湾区|粤港澳)(?:省|市|区|县|特别行政区)?"
)


def _s(v: Any, default: str = "-") -> str:
    if v in (None, "", [], {}):
        return default
    return " ".join(str(v).split()) or default


def _int(v: Any) -> Optional[int]:
    if v in (None, "", "-", "—") or isinstance(v, bool):
        return None
    try:
        return int(float(str(v).replace(",", "").strip()))
    except (TypeError, ValueError):
        return None


def _brand_prefix(name: str) -> str:
    n = _s(name, "")
    if not n or n == "-":
        return ""
    n = re.sub(r"[（）()\[\]【】\s]", "", n)
    n = _REGION_PREFIX.sub("", n)
    core = _PREFIX_STOP.sub("", n)
    return core if len(core) >= 2 else ""


_PARTNER_IT_HR_RE = re.compile(r"(?:人力|外服|德科|科锐|猎聘|外包|软通|中软|博彦|中电金信|文思|东软|润和|软件|法本|万宝盛华|任仕达|数字技术|信息服务|云智|运维|交付)")
_PARTNER_FACILITY_RE = re.compile(r"(?:设施|物业|索迪斯|欧艾斯|餐饮|团餐|后勤|保洁|安保|物流|供应链|管理服务)")
_SOURCE_TYPE_CN = {
    "recruiting": "招聘信息",
    "enterprise_annual_report": "企业年报",
    "registered": "工商注册",
    "bid": "招投标信息",
    "bidding": "招投标信息",
}
_ELITE_PRIORITY = (
    "高新企业", "专精特新小巨人", "专精特新中小企业", "瞪羚", "独角兽",
    "500强企业", "世界500强", "中国500强", "中国新经济企业500强", "上市公司",
    "企业技术中心", "技术创新示范企业", "创新型中小企业", "规模以上服务业", "规模以上工业",
    "民营500强", "制造业500强",
)


def _compute_yearbook_trajectory(yb: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """Analyze multi-year (last 3 years) net tenant inflow/outflow trajectory."""
    if not yb:
        return {"trend_label": "暂无年鉴轨迹", "latest_summary": "未返回年鉴迁移记录", "is_accelerating_outflow": False, "series_text": "-"}
    recent = list(yb)[-3:]
    nets: List[Tuple[str, int]] = []
    parts: List[str] = []
    for y in recent:
        yr = str(y.get("year") or "-")
        si = _int(y.get("settle_in_count")) or 0
        mo = _int(y.get("move_out_count")) or 0
        ls = _int(y.get("loss_count")) or 0
        net = si - mo - ls
        nets.append((yr, net))
        parts.append(f"{yr}年({'+' if net >= 0 else ''}{net})")
    latest = recent[-1]
    si_l = _int(latest.get("settle_in_count")) or 0
    mo_l = _int(latest.get("move_out_count")) or 0
    ls_l = _int(latest.get("loss_count")) or 0
    net_l = si_l - mo_l - ls_l
    is_acc_out = (len(nets) >= 2 and net_l <= -5 and net_l < nets[-2][1]) or (net_l <= -10)
    if is_acc_out:
        trend = "企业净流出增加"
    elif net_l <= -3:
        trend = "净流出预警"
    elif net_l < 0:
        trend = "小幅净流出（存量微调）"
    elif len(nets) >= 2 and all(n > 0 for _, n in nets):
        trend = "持续净流入"
    elif net_l > 0:
        trend = "净流入活跃"
    else:
        trend = "存量稳态运行"
    return {
        "trend_label": trend,
        "latest_summary": f"{latest.get('year')} 年迁入 {si_l} / 迁出 {mo_l} / 灭失 {ls_l}（{'净流出' if net_l < 0 else '净流入'} {abs(net_l)}）",
        "is_accelerating_outflow": is_acc_out,
        "series_text": " → ".join(parts),
    }


def _compute_building_prestige(swept: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    """Mine building prestige & commercial asset quality from elite lists, capital, maturity, hardware & yearbook."""
    profiles: List[Dict[str, Any]] = []
    for b in swept:
        bname = _s(b.get("estate_name"))
        list_ents = list(b.get("list_enterprises") or [])
        cap_dist = list(b.get("capital_distribution") or [])
        dur_dist = list(b.get("duration_distribution") or [])
        tot_ent = _int(b.get("total_enterprises")) or 0
        off_c = _int(b.get("office_settle_count")) or 0
        abn_c = _int(b.get("abnormal_count")) or 0

        # 1. Elite honor enterprise density
        elite_map = {str(x.get("name") or ""): x for x in list_ents if isinstance(x, Mapping)}
        elite_highlights: List[str] = []
        high_tech_cnt = 0
        giant_cnt = 0
        top500_max = 0
        unicorn_cnt = 0
        for tag in _ELITE_PRIORITY:
            row = elite_map.get(tag)
            if not row:
                continue
            oc = int(row.get("office_count") or 0)
            rc = int(row.get("reg_count") or 0)
            best = max(oc, rc)
            if best <= 0:
                continue
            if "高新" in tag:
                high_tech_cnt = max(high_tech_cnt, best)
            if "小巨人" in tag or "专精特新" in tag or "瞪羚" in tag:
                giant_cnt += best
            if "独角兽" in tag:
                unicorn_cnt = max(unicorn_cnt, best)
            if "500强" in tag:
                top500_max = max(top500_max, best)
            # Avoid cluttering elite_highlights with repetitive overlapping 500强 sub-tags once primary tags are shown
            if tag in ("民营500强", "制造业500强") and any("500强" in h for h in elite_highlights):
                continue
            if len(elite_highlights) < 6:
                elite_highlights.append(f"{tag}({oc}办公/{rc}注册)" if (oc and rc) else f"{tag}({best}家)")
        top500_cnt = top500_max + unicorn_cnt

        # 2. High-capital (>=1000万) & Mature (>=5年) ratios (from office counts first, fallback total)
        cap_tot = sum(int(x.get("office_count") or 0) for x in cap_dist) or sum(int(x.get("total_count") or 0) for x in cap_dist)
        cap_high = sum(
            (int(x.get("office_count") or 0) if sum(int(r.get("office_count") or 0) for r in cap_dist) else int(x.get("total_count") or 0))
            for x in cap_dist
            if any(k in str(x.get("name") or "") for k in ("1000", "5000", "1亿", "以上"))
            and "1000万以下" not in str(x.get("name") or "")
            and "500万-1000万" not in str(x.get("name") or "")
        )
        high_cap_pct = f"约 {cap_high / cap_tot * 100:.1f}%（推算）" if cap_tot > 0 else "-"

        dur_tot = sum(int(x.get("office_count") or 0) for x in dur_dist) or sum(int(x.get("total_count") or 0) for x in dur_dist)
        dur_mat = sum(
            (int(x.get("office_count") or 0) if sum(int(r.get("office_count") or 0) for r in dur_dist) else int(x.get("total_count") or 0))
            for x in dur_dist
            if any(k in str(x.get("name") or "") for k in ("5-10", "10年以上"))
        )
        mature_pct = f"约 {dur_mat / dur_tot * 100:.1f}%（推算）" if dur_tot > 0 else "-"

        yb_traj = _compute_yearbook_trajectory(b.get("yearbook") or [])

        # 3. Transparent prestige tier
        if high_tech_cnt >= 30 or giant_cnt >= 15 or (top500_cnt >= 3 and off_c >= 30):
            tier = "S级·高密度科创/名企地标"
        elif top500_cnt >= 1 and off_c < 35:
            tier = "S级·头部名企总部地标"
        elif high_tech_cnt >= 5 or giant_cnt >= 3 or (off_c >= 30 and tot_ent > 0 and abn_c / tot_ent < 0.05):
            tier = "A级·高价值产业集群载体"
        elif off_c >= 15:
            tier = "B级·常规商办/园区载体"
        else:
            tier = "C级·垂直自用/小型楼宇"

        hw_bits = []
        if _s(b.get("avg_rent_price")) != "-":
            hw_bits.append(f"均租 {b['avg_rent_price']}")
        if _s(b.get("property_costs")) != "-":
            hw_bits.append(f"物业费 {b['property_costs']}")
        if _s(b.get("total_layers")) != "-":
            hw_bits.append(f"楼层 {b['total_layers']}")
        if _s(b.get("parking_spaces")) != "-":
            hw_bits.append(f"车位 {b['parking_spaces']}")
        if _s(b.get("business_circle")) != "-":
            hw_bits.append(f"商圈 {b['business_circle']}")

        profiles.append({
            "building": bname,
            "property_type": _s(b.get("property_type")),
            "prestige_tier": tier,
            "elite_summary": "、".join(elite_highlights) if elite_highlights else "暂无榜单名企统计",
            "high_tech_count": high_tech_cnt,
            "giant_count": giant_cnt,
            "top500_count": top500_cnt,
            "high_capital_ratio": high_cap_pct,
            "mature_tenant_ratio": mature_pct,
            "yearbook_trend": yb_traj["trend_label"],
            "yearbook_series": yb_traj["series_text"],
            "is_accelerating_outflow": yb_traj["is_accelerating_outflow"],
            "hardware_spec": " ｜ ".join(hw_bits) if hw_bits else "自有/未披露硬件参数",
            "honor_aliases": "、".join((b.get("honor_aliases") or [])[:3]) or "-",
        })
    return profiles


def _mine_onsite_ecosystem_partners(
    residents: Sequence[Mapping[str, Any]],
    subject_name: str,
    affiliate_map: Mapping[str, Any],
) -> List[Dict[str, Any]]:
    """Detect cross-city on-site vendors/partners (registered in City A, actually working in target's building in City B).

    Strictly excludes the target subject, equity-verified affiliates, and same-brand group sister entities.
    """
    partners: List[Dict[str, Any]] = []
    seen: set[str] = set()
    subj_brand = _brand_prefix(subject_name)
    for r in residents:
        if not isinstance(r, Mapping) or not r.get("is_cross_city_onsite"):
            continue
        ent = _s(r.get("enterprise"), "")
        if not ent or ent == "-" or ent == subject_name or ent in affiliate_map or ent in seen:
            continue
        n_no_reg = _REGION_PREFIX.sub("", re.sub(r"[（）()\[\]【】\s]", "", ent))
        if subj_brand and len(subj_brand) >= 2 and (_brand_prefix(ent) == subj_brand or n_no_reg.startswith(subj_brand)):
            continue
        seen.add(ent)
        if _PARTNER_IT_HR_RE.search(ent):
            role_hint = "驻场外包/人力/IT交付服务商"
        elif _PARTNER_FACILITY_RE.search(ent):
            role_hint = "驻场设施/物业/后勤服务商"
        else:
            role_hint = "异地驻点生态伙伴/区域办事处"
        src_raw = _s(r.get("source_type"), "-")
        src_cn = _SOURCE_TYPE_CN.get(src_raw.lower(), src_raw)
        partners.append({
            "enterprise": ent,
            "building": _s(r.get("building_name")),
            "office_city": _s(r.get("office_city")),
            "reg_city": _s(r.get("reg_city")),
            "source_type": src_cn,
            "role_hint": role_hint,
            "office_address": _s(r.get("office_address")),
            "reg_address": _s(r.get("reg_address")),
        })
    return partners[:12]


def _mine_expansion_and_relocation_leads(
    office_points: Sequence[Mapping[str, Any]],
    prestige_profiles: Sequence[Mapping[str, Any]],
    relocations: Sequence[Mapping[str, Any]],
    offsite: Mapping[str, Any],
) -> List[Dict[str, Any]]:
    """Synthesize actionable expansion/relocation/IT/leasing leads from recruiting-source addresses, outflowing parks & official alerts."""
    leads: List[Dict[str, Any]] = []
    # 1. Official relocation signals
    for r in relocations[:4]:
        if isinstance(r, Mapping):
            leads.append({
                "signal_kind": "官方潜在迁址预警",
                "target": _s(r.get("target_city")),
                "evidence": _s(r.get("trigger_reason")),
                "commercial_action": "适合商办招商、办公装修、搬迁物流与弱电/IT机房集成商立即前置对接",
                "priority": "P0 立即跟进",
            })
    # 2. Recruiting-source leading expansion offices (often 6-12 months ahead of SAIC registration!)
    rec_offices = [
        o for o in office_points
        if isinstance(o, Mapping)
        and "招聘" in _s(o.get("source_type"), "")
        and _s(o.get("building_name"), "") not in ("", "-")
    ]
    if rec_offices:
        cities = sorted({str(o.get("city")) for o in rec_offices if o.get("city") and o.get("city") != "-"})
        blds = list(dict.fromkeys(str(o.get("building_name")) for o in rec_offices if o.get("building_name") and o.get("building_name") != "-"))
        leads.append({
            "signal_kind": "招聘先导新办公落点",
            "target": "、".join(cities[:5]) + (f" 等{len(cities)}城" if len(cities) > 5 else ""),
            "evidence": f"检出 {len(rec_offices)} 处经招聘信息捕获的实际办公点（含 {'、'.join(blds[:4])}），通常早于工商变更 6–12 个月反映新设研发/销售团队扩张",
            "commercial_action": "针对招聘活跃新落点切入办公设备采购、IT运维、团建/行政福利或扩租增容服务",
            "priority": "P1 重点跟进",
        })
    # 3. Accelerating outflow parks from 3-year yearbook trajectory
    for p in prestige_profiles:
        if p.get("is_accelerating_outflow"):
            leads.append({
                "signal_kind": "园区加速净流出外溢窗口",
                "target": _s(p.get("building")),
                "evidence": f"近 3 年迁移轨迹呈加速净流出（{p.get('yearbook_series')}），园区仍聚集 {p.get('elite_summary')}",
                "commercial_action": "周边产业园/写字楼招商与搬迁装修服务商可定向挖掘该园区外溢的高企与专精特新客群",
                "priority": "优先核实迁出企业需求",
            })
    # 4. Multi-district nationwide footprint
    act_dist = list(offsite.get("active_districts") or [])
    if len(act_dist) >= 8:
        leads.append({
            "signal_kind": "全国多区县网格化扩张触点",
            "target": f"{len(offsite.get('active_provinces') or [])} 省 / {len(offsite.get('active_cities') or [])} 城 / {len(act_dist)} 区县",
            "evidence": f"异地办公识别确认跨区高频活跃（代表区县：{'、'.join(act_dist[:6])} 等），可核实各地办公点的用途及配套需求",
            "commercial_action": "适合 SD-WAN/云桌面、全国多网点行政集采、差旅/用印数字化或跨城物业集约服务切入",
            "priority": "P1 集团集采线索",
        })
    return leads[:8]


def _build_offsite_and_shell_risk(
    sweep_model: Mapping[str, Any],
    affiliate_expansion: Optional[Mapping[str, Any]],
) -> Dict[str, Any]:
    """Assess physical operating substance vs offsite registration / shell risk."""
    offsite = sweep_model.get("offsite_summary") if isinstance(sweep_model.get("offsite_summary"), Mapping) else {}
    kpis = sweep_model.get("kpis") or {}
    act_n = int(kpis.get("actual_office_count") or 0)
    reg_n = int(kpis.get("reg_office_count") or 0)
    tot_n = act_n + reg_n
    aff = affiliate_expansion if isinstance(affiliate_expansion, Mapping) else {}
    shells_n = int(aff.get("wholly_shells_filtered") or 0)
    added_n = int(aff.get("added_office_records") or 0)

    reg_inactive = bool(offsite.get("reg_province_not_active") or offsite.get("reg_city_not_active") or offsite.get("reg_district_not_active"))
    is_holding = (tot_n < 10 and added_n >= max(10, tot_n * 2))

    if is_holding:
        verdict = "多数已核查的办公网点登记在全资子公司名下"
        level = "提示参考"
        note = f"在已核查的记录中，母公司直属网点为 {tot_n} 处，全资运营子公司另有 {added_n} 处办公网点。另有 {shells_n} 家投资或控股类子公司未纳入办公点统计。"
    elif reg_inactive:
        verdict = "注册地址与实际办公地址待核对"
        level = "中关注"
        note = f"官方异地办公核验提示「{offsite.get('reg_activity_note', '注册地非活跃')}」，建议尽调或授信时实地走访实际活跃办公地并核验租赁合同。"
    elif offsite.get("is_nationwide_layout"):
        verdict = "已发现跨地区办公记录"
        level = "正常参考"
        o_sum = str(offsite.get("summary") or "多省市实际办公活跃").rstrip("。；;")
        note = f"{o_sum}；样本中有 {act_n}/{tot_n} 处标记为实际办公。"
    elif act_n > 0:
        verdict = "实体办公特征明确"
        level = "正常参考"
        note = f"已核查资料列有实际办公地址 {act_n} 处、工商登记地址 {reg_n} 处。"
    else:
        verdict = "仅有工商登记地址，实际办公场所待核实"
        level = "中关注"
        note = "当前明细以工商注册地址为主，未捕获多源实际办公/招聘轨迹，开展授信或大额签约前建议核验实际经营场所。"

    return {
        "verdict": verdict,
        "risk_level": level,
        "note": note,
        "reg_activity_note": _s(offsite.get("reg_activity_note"), "注册地核验常规"),
        "layout_pattern": _s(offsite.get("pattern"), "常规区域布局"),
        "active_province_count": len(offsite.get("active_provinces") or []),
        "active_city_count": len(offsite.get("active_cities") or []),
        "active_district_count": len(offsite.get("active_districts") or []),
        "shells_filtered": shells_n,
    }


def _build_building_comparison(
    swept: Sequence[Mapping[str, Any]],
    prestige_profiles: Sequence[Mapping[str, Any]],
    vacancy_rows: Sequence[Mapping[str, Any]],
) -> List[Dict[str, Any]]:
    """Build a structured side-by-side benchmarking matrix when 2+ buildings are analyzed."""
    if len(swept) < 2:
        return []
    p_by_name = {str(p.get("building") or ""): p for p in prestige_profiles if isinstance(p, Mapping)}
    v_by_name = {str(v.get("building") or ""): v for v in vacancy_rows if isinstance(v, Mapping)}

    rows: List[Dict[str, Any]] = []
    for b in swept:
        nm = _s(b.get("estate_name"))
        p = p_by_name.get(nm) or {}
        v = v_by_name.get(nm) or {}
        tot_n = _int(b.get("total_enterprises")) or 0
        off_n = _int(b.get("office_settle_count")) or 0
        ht_n = int(p.get("high_tech_count") or 0)
        gi_n = int(p.get("giant_count") or 0)
        top500_n = int(p.get("top500_count") or 0)
        rows.append({
            "building": nm,
            "city": _s(b.get("city")),
            "property_type": _s(b.get("property_type")),
            "prestige_tier": _s(p.get("prestige_tier")),
            "total_enterprises": tot_n,
            "office_settle_count": off_n,
            "actual_office_ratio": _s(v.get("actual_office_ratio")),
            "high_tech_count": ht_n,
            "giant_count": gi_n,
            "top500_count": top500_n,
            "high_capital_ratio": _s(p.get("high_capital_ratio")),
            "mature_tenant_ratio": _s(p.get("mature_tenant_ratio")),
            "avg_rent_price": _s(b.get("avg_rent_price")),
            "property_costs": _s(b.get("property_costs")),
            "yearbook_series": _s(p.get("yearbook_series")),
            "yearbook_trend": _s(p.get("yearbook_trend")),
            "is_accelerating_outflow": bool(p.get("is_accelerating_outflow")),
            "risk_level": _s(v.get("risk_level"), "健康活跃"),
            "highlights": [],
        })

    # Tag transparent quantitative winners (no invented scores!)
    if rows:
        max_ent = max(r["total_enterprises"] for r in rows)
        max_tech = max(r["high_tech_count"] + r["giant_count"] for r in rows)
        for r in rows:
            tags: List[str] = []
            if max_tech > 0 and (r["high_tech_count"] + r["giant_count"]) == max_tech:
                tags.append("科创密度领先")
            if max_ent > 0 and r["total_enterprises"] == max_ent:
                tags.append("载体体量最大")
            if r["is_accelerating_outflow"]:
                tags.append("企业净流出增加")
            elif "扩张" in r["yearbook_trend"] or "净流入" in r["yearbook_trend"]:
                tags.append("企业净流入")
            r["highlights"] = tags
            r["highlight_text"] = " · ".join(tags) if tags else "均衡备选载体"
    return rows


def _build_building_mode_playbooks(
    prestige_profiles: Sequence[Mapping[str, Any]],
    building_comparison: Sequence[Mapping[str, Any]],
    onsite_partners: Sequence[Mapping[str, Any]],
    sibling_clusters: Sequence[Mapping[str, Any]],
    tenant_probes: Sequence[Mapping[str, Any]],
    vacancy_rows: Sequence[Mapping[str, Any]],
    *,
    analysis_mode: str,
) -> List[Dict[str, str]]:
    """Build 5-6 building-centric commercial action cards (zero enterprise-only clutter)."""
    cards: List[Dict[str, str]] = []
    good_probes = [x for x in tenant_probes if isinstance(x, Mapping) and not x.get("is_high_risk") and int(x.get("bid_total") or 0) > 0]
    risk_probes = [x for x in tenant_probes if isinstance(x, Mapping) and x.get("is_high_risk")]

    # 1. Asset Quality & Prestige Rating
    if prestige_profiles:
        b0 = prestige_profiles[0]
        cards.append({
            "scenario": "商办资产含金量与选址/招商评级",
            "audience": "商办招商 / 资管投资 / 企业选址",
            "signal": f"「{b0['building']}」定级 {b0['prestige_tier']}（高企 {b0['high_tech_count']} · 专精特新/瞪羚 {b0['giant_count']} · 500强/独角兽 {b0['top500_count']}）；≥1000万高资本占比 {b0['high_capital_ratio']}、≥5年成熟企业占比 {b0['mature_tenant_ratio']}",
            "action": f"硬件参考：{b0['hardware_spec']}。适合作为科创企业总部选址、大客户集聚营销或商办资产估值定价的核心量化依据。",
            "tone": "navy",
        })

    # 2. Multi-Building Benchmarking (Compare / Region Scan mode)
    if len(building_comparison) >= 2:
        top_tech = max(building_comparison, key=lambda r: (r["high_tech_count"] + r["giant_count"], r["total_enterprises"]))
        top_scale = max(building_comparison, key=lambda r: r["total_enterprises"])
        outflow_c = next((r for r in building_comparison if r.get("is_accelerating_outflow")), None)
        cmp_sig = f"横向对标 {len(building_comparison)} 栋载体：科创名企浓度最高为「{top_tech['building']}」（高企 {top_tech['high_tech_count']} / 专精特新 {top_tech['giant_count']}），入驻规模最大为「{top_scale['building']}」（{top_scale['total_enterprises']:,} 家）"
        if outflow_c:
            cmp_sig += f"；「{outflow_c['building']}」处于加速净流出窗口"
        cards.append({
            "scenario": "多载体横向对标选址与差异化定位",
            "audience": "企业选址总监 / 区域投促 / 园区运营",
            "signal": cmp_sig,
            "action": "选址决策优先锁定高企密度与高成熟度兼具的稳定载体；竞品招商团队可优先针对加速净流出载体策划定向外溢承接方案。",
            "tone": "accent",
        })

    # 3. 3-Year Migration Cycle & Vacancy/Outflow Poaching Window
    if prestige_profiles:
        outflow_b = next((p for p in prestige_profiles if p.get("is_accelerating_outflow")), None)
        target_b = outflow_b or prestige_profiles[0]
        v0 = next((v for v in vacancy_rows if v.get("building") == target_b["building"]), {})
        cards.append({
            "scenario": "近3年企业迁移与办公使用",
            "audience": "产业园招商 / 竞品挖角 / 资产运营",
            "signal": f"「{target_b['building']}」近 3 年趋势：{target_b['yearbook_trend']}（{target_b['yearbook_series']}）；实际办公占比 {v0.get('actual_office_ratio', '-')}，{v0.get('abnormal_or_inactive_hint', '-')}",
            "action": (
                "该园区的企业净流出增加。联系企业前，可先核实具体迁出企业及其办公需求。"
                if outflow_b
                else "结合实际办公占比与异常经营提示持续监测楼宇空置率，对稳态或扩张期园区重点推进配套增值服务与续租锁定。"
            ),
            "tone": "warn" if outflow_b else "navy",
        })

    # 4. B2B Whole-Building Precision Floor-Sweeping
    if tenant_probes:
        top_good = "、".join(str(x.get("name")) for x in good_probes[:3]) or "暂无符合上述条件的租户"
        cards.append({
            "scenario": "B2B 整栋楼精准园区走访",
            "audience": "区域销售 / 银行 / SaaS / 财税 BD",
            "signal": f"已对楼内重点实驻租户穿透 {len(tenant_probes)} 家：有招投标记录且未发现需复核司法事项的企业 {len(good_probes)} 家（{top_good}），司法风险预警 {len(risk_probes)} 家",
            "action": "优先联系已核实在园区办公且有招投标记录的企业。存在待核实司法事项的企业先核查记录状态。",
            "tone": "ok",
        })

    # 5. Cross-City On-Site Vendors & Anchor Group Clusters
    if onsite_partners or sibling_clusters:
        sig_bits = []
        if onsite_partners:
            p_ex = "、".join(f"{p['enterprise']}({p['reg_city']}→{p['office_city']})" for p in onsite_partners[:2])
            sig_bits.append(f"识别 {len(onsite_partners)} 家跨城驻场企业（如 {p_ex}）")
        if sibling_clusters:
            c0 = sibling_clusters[0]
            sig_bits.append(f"检出 {len(sibling_clusters)} 组同楼关联集团集群（最大：{c0['member_count']} 家 · {c0['basis']}）")
        cards.append({
            "scenario": "跨城驻场企业与楼内大集团集群还原",
            "audience": "大客户 BD / 生态合作 / 物业大客户运营",
            "signal": "；".join(sig_bits),
            "action": "跨城驻场企业多为外地头部公司的区域分支或驻场外包团队；同楼集团集群代表楼内核心大租户，建议按集团统一归口制定大客户维护或切入方案。",
            "tone": "accent",
        })

    # 6. L4 Tenant Default Risk & Renewal Quality Monitor
    if tenant_probes:
        risk_names = "、".join(str(x.get("name")) for x in risk_probes[:2]) or "当前抽样租户均无需复核的司法记录"
        cards.append({
            "scenario": "驻楼租户违约风控与续租质量监测",
            "audience": "资产运营 / 物业管理 / 商业保理",
            "signal": f"关联司法核查检出 {len(risk_probes)}/{len(tenant_probes)} 家存在被执行/失信/限高提示（{risk_names}），另有 {len(good_probes)} 家有招采记录且未发现需复核的司法事项",
            "action": "续租前可核对相关租户的租金支付与押金情况。有招投标记录的租户可另行询问扩租或续租需求。",
            "tone": "warn" if risk_probes else "ok",
        })

    return cards[:6]


def _build_scenario_playbooks(
    subject_name: str,
    *,
    sweep_model: Mapping[str, Any],
    affiliate_expansion: Optional[Mapping[str, Any]],
    prestige_profiles: Sequence[Mapping[str, Any]],
    onsite_partners: Sequence[Mapping[str, Any]],
    expansion_leads: Sequence[Mapping[str, Any]],
    shell_risk: Mapping[str, Any],
    tenant_probes: Sequence[Mapping[str, Any]],
) -> List[Dict[str, str]]:
    """Synthesize concrete, data-grounded multi-scenario action cards for business decision-makers."""
    cards: List[Dict[str, str]] = []
    aff = affiliate_expansion if isinstance(affiliate_expansion, Mapping) else {}
    ext_probes = [x for x in tenant_probes if isinstance(x, Mapping) and not x.get("is_group_affiliate")]
    good_ext = [x for x in ext_probes if not x.get("is_high_risk") and int(x.get("bid_total") or 0) > 0]
    risk_ext = [x for x in ext_probes if x.get("is_high_risk")]

    # Scenario 1: Holding/Group Footprint
    if aff.get("probed") and int(aff.get("added_office_records") or 0) > 0:
        subs = list(aff.get("subsidiary_profiles") or [])
        top_s = "、".join(str(s.get("name")) for s in subs[:2] if isinstance(s, Mapping) and s.get("name"))
        cards.append({
            "scenario": "集团架构穿透与真实总部还原",
            "audience": "大客户总监 / 集团战客团队",
            "signal": f"全资运营子公司补全 +{aff.get('added_office_records')} 处网点、净增 {len(aff.get('net_new_cities') or [])} 城 / {len(aff.get('net_new_buildings') or [])} 楼（核心：{top_s}）",
            "action": "切勿仅按母体注册地制定拜访计划；建议直接围绕核心全资运营子公司总部及异地研发/制造基地分层配置区域战客经理。",
            "tone": "accent",
        })

    # Scenario 2: B2B Floor-Sweeping Precision Prospecting
    if ext_probes:
        top_good = "、".join(str(x.get("name")) for x in good_ext[:2]) or "暂无符合上述条件的企业"
        cards.append({
            "scenario": "B2B 同楼宇精准走访拓客",
            "audience": "区域销售 / 线下 BD 团队",
            "signal": f"外部驻楼客源穿透 {len(ext_probes)} 家：有招投标记录且未发现需复核司法事项的企业 {len(good_ext)} 家（{top_good}）、风险预警 {len(risk_ext)} 家（已剔除自身及集团内部实体）",
            "action": "优先联系有招投标记录的非关联企业。存在待核实司法事项的企业先核查记录状态。",
            "tone": "ok",
        })

    # Scenario 3: Commercial Real Estate & Park Prestige / Leasing
    if prestige_profiles:
        best_b = prestige_profiles[0]
        outflow_b = next((p for p in prestige_profiles if p.get("is_accelerating_outflow")), None)
        target_b = outflow_b or best_b
        cards.append({
            "scenario": "商办楼宇配套与入驻企业评估与招商挖角",
            "audience": "产业园招商 / 商办经纪 / 企业选址",
            "signal": f"「{target_b['building']}」定级 {target_b['prestige_tier']}（{target_b['elite_summary']}）；近 3 年迁移趋势：{target_b['yearbook_trend']}（{target_b['yearbook_series']}）",
            "action": "对净流出增加的楼宇，核实迁出企业及其办公需求。选址时将租金、硬件和近三年净流向一并比较。",
            "tone": "warn" if outflow_b else "navy",
        })

    # Scenario 4: Cross-City On-Site Vendors / Ecosystem Partners
    if onsite_partners:
        p_names = "、".join(f"{p['enterprise']}({p['reg_city']}→{p['office_city']})" for p in onsite_partners[:2])
        cards.append({
            "scenario": "异地驻场外包与生态伙伴发现",
            "audience": "生态合作 / 供应链 / 人力外包 BD",
            "signal": f"在目标园区内识别 {len(onsite_partners)} 家跨城驻场企业（如 {p_names}），特征为注册地在外地但实际驻场于目标企业核心园区",
            "action": "此类主体多为大客户常驻交付团队、人力外包或生态集成商，可作为切入大客户外围生态或挖掘园区配套服务的精准突破口。",
            "tone": "accent",
        })

    # Scenario 5: Expansion / Relocation / IT Leading Leads
    if expansion_leads:
        lead0 = expansion_leads[0]
        cards.append({
            "scenario": "扩租/迁址与 IT 行政先导商机",
            "audience": "办公装修 / IT 集成 / 行政集采服务商",
            "signal": f"捕获 {len(expansion_leads)} 项空间扩张与搬迁先导线索（首项：{lead0['signal_kind']} · {lead0['target']}）",
            "action": lead0["commercial_action"],
            "tone": "ok",
        })

    # Scenario 6: Physical Substance & Offsite Shell Risk
    cards.append({
        "scenario": "注册地址与实际办公地址核对",
        "audience": "风控 / 信贷审批 / 采购准入",
        "signal": f"实体核验定级「{shell_risk['verdict']}」｜格局：{shell_risk['layout_pattern']}｜注册地：{shell_risk['reg_activity_note']}",
        "action": shell_risk["note"],
        "tone": "warn" if shell_risk.get("risk_level") == "中关注" else "navy",
    })
    return cards[:6]


def _build_dry_run_forensics(
    subject_name: str,
    *,
    sweep_enabled: bool,
    deep_probe_enabled: bool,
) -> Dict[str, Any]:
    tenant_probes = (
        [
            {
                "name": "示例云计算华南研发有限公司",
                "building": "广州周大福金融中心",
                "settle_class": "实际办公入驻",
                "industry": "软件和信息技术",
                "risk_score": "89",
                "risk_level": "已核查的公开资料中未发现相关记录",
                "risk_flags": "已核查的公开司法资料中未发现相关事项",
                "current_risk_flags": "近12月无新增",
                "historical_risk_flags": "无历史涉诉",
                "current_high_risk": False,
                "has_historical_risk": False,
                "bid_total": 14,
                "sweep_priority": "高潜活跃客户（含标讯）",
                "is_high_risk": False,
            },
            {
                "name": "示例华南供应链商务服务有限公司",
                "building": "广州周大福金融中心",
                "settle_class": "工商注册入驻",
                "industry": "商务服务",
                "risk_score": "64",
                "risk_level": "高风险关注",
                "risk_flags": "当前/近12月：近12月被执行(1)、近期开庭(2) ｜ 历史(12月前)：历史开庭(1)",
                "current_risk_flags": "近12月被执行(1)、近期开庭(2)",
                "historical_risk_flags": "历史开庭(1)",
                "current_high_risk": True,
                "has_historical_risk": True,
                "bid_total": 0,
                "sweep_priority": "需核实司法记录后再联系",
                "is_high_risk": True,
            },
            {
                "name": "示例大湾区AI视觉科技有限公司",
                "building": "腾讯滨海大厦",
                "settle_class": "实际办公入驻",
                "industry": "软件和信息技术",
                "risk_score": "92",
                "risk_level": "已核查的公开资料中未发现相关记录",
                "risk_flags": "已核查的公开司法资料中未发现相关事项",
                "current_risk_flags": "近12月无新增",
                "historical_risk_flags": "无历史涉诉",
                "current_high_risk": False,
                "has_historical_risk": False,
                "bid_total": 9,
                "sweep_priority": "高潜活跃客户（含标讯）",
                "is_high_risk": False,
            },
        ]
        if (deep_probe_enabled and sweep_enabled)
        else (
            [
                {
                    "name": subject_name,
                    "building": "目标主体自身",
                    "settle_class": "主主体",
                    "industry": "-",
                    "risk_score": "88",
                    "risk_level": "正常参考",
                    "risk_flags": "已核查的公开司法资料中未发现相关事项",
                    "bid_total": 6,
                    "sweep_priority": "高潜活跃客户（含标讯）",
                    "is_high_risk": False,
                }
            ]
            if deep_probe_enabled
            else []
        )
    )
    if not sweep_enabled:
        return {
            "dry_run": True,
            "sweep_enabled": False,
            "deep_probe_enabled": bool(deep_probe_enabled),
            "summary_kpis": {
                "anchor_industry": "按目标企业办公网点口径",
                "industry_cr3_pct": "-",
                "vacancy_risk_buildings": 0,
                "sibling_cluster_count": 0,
                "probed_tenants": len(tenant_probes),
                "high_risk_tenants": sum(1 for x in tenant_probes if x.get("is_high_risk")),
                "active_bid_tenants": sum(1 for x in tenant_probes if int(x.get("bid_total") or 0) > 0),
            },
            "industry_clusters": [],
            "vacancy_and_risk": [],
            "sibling_clusters": [],
            "tenant_probes": tenant_probes,
            "probe_errors": [],
            "methodology": "【样例演练】仅基于目标企业办公网点口径；深度园区走访核查已关闭。",
        }

    return {
        "dry_run": True,
        "sweep_enabled": True,
        "deep_probe_enabled": bool(deep_probe_enabled),
        "summary_kpis": {
            "anchor_industry": "信息传输、软件和信息技术服务业",
            "industry_cr3_pct": "约 88.2%（推算）",
            "vacancy_risk_buildings": 0,
            "sibling_cluster_count": 1,
            "probed_tenants": len(tenant_probes),
            "high_risk_tenants": sum(1 for x in tenant_probes if x.get("is_high_risk")),
            "active_bid_tenants": sum(1 for x in tenant_probes if int(x.get("bid_total") or 0) > 0),
        },
        "industry_clusters": [
            {"industry": "信息传输、软件和信息技术服务业", "office_count": 80, "reg_count": 29, "share_hint": "约 47.1%（推算，主力锚定业态）"},
            {"industry": "金融业", "office_count": 38, "reg_count": 24, "share_hint": "约 22.4%（推算）"},
            {"industry": "租赁和商务服务业", "office_count": 29, "reg_count": 16, "share_hint": "约 17.1%（推算）"},
        ],
        "vacancy_and_risk": [
            {
                "building": "广州周大福金融中心",
                "total_enterprises": 186,
                "actual_office_ratio": "约 72.0%（推算）",
                "abnormal_or_inactive_hint": "异常经营 4 家；实际办公存续率约 91.0%（推算）",
                "yearbook_net_flow": "2024 年迁入 39 / 迁出 12 / 灭失 2（净流入）",
                "risk_level": "健康活跃",
            },
            {
                "building": "腾讯滨海大厦",
                "total_enterprises": 45,
                "actual_office_ratio": "约 80.0%（推算）",
                "abnormal_or_inactive_hint": "异常经营 1 家；实际办公存续率约 94.4%（推算）",
                "yearbook_net_flow": "2024 年迁入 12 / 迁出 2 / 灭失 0（净流入）",
                "risk_level": "健康活跃",
            },
        ],
        "sibling_clusters": [
            {
                "building": "广州周大福金融中心",
                "basis": "同楼相同品牌前缀（示例）",
                "member_count": 3,
                "members": f"{subject_name}、示例云计算华南研发有限公司、示例智能工业互联网研究院",
                "note": "【样例演练】同楼存在多主体共享品牌前缀线索，拜访时建议先辨清集团采购归口避免重复触达",
            }
        ],
        "tenant_probes": tenant_probes,
        "building_prestige_profiles": [
            {
                "building": "广州周大福金融中心",
                "property_type": "写字楼",
                "prestige_tier": "S级·高密度科创/名企地标",
                "elite_summary": "规模以上服务业(31办公/14注册)、高新企业(26办公/12注册)、专精特新中小企业(11办公/5注册)、500强企业(6办公/1注册)",
                "high_tech_count": 26,
                "giant_count": 15,
                "top500_count": 6,
                "high_capital_ratio": "约 70.1%（推算）",
                "mature_tenant_ratio": "约 73.1%（推算）",
                "yearbook_trend": "持续净流入",
                "yearbook_series": "2022年(+14) → 2023年(+15) → 2024年(+25)",
                "is_accelerating_outflow": False,
                "hardware_spec": "均租 210-260 元/㎡·月 ｜ 物业费 35 元/㎡·月 ｜ 楼层 地上 111 / 地下 5 ｜ 车位 共 1705 ｜ 商圈 珠江新城CBD",
                "honor_aliases": "国家级CBD示范商务楼宇（样例）",
            }
        ],
        "onsite_ecosystem_partners": [
            {
                "enterprise": "示例云计算华南研发有限公司",
                "building": "广州周大福金融中心",
                "office_city": "广州市",
                "reg_city": "深圳市",
                "source_type": "招聘信息",
                "role_hint": "异地驻点生态伙伴/区域办事处",
                "office_address": "珠江新城兴民路222号42层（样例）",
                "reg_address": "深圳市南山区科技园南区",
            }
        ],
        "expansion_and_relocation_leads": [
            {
                "signal_kind": "官方潜在迁址预警",
                "target": "深圳市 / 广州市",
                "evidence": "近周期高新区域实际办公地址占比高、异地分支活跃",
                "commercial_action": "适合商办招商、办公装修与 IT 机房集成商前置对接",
                "priority": "P0 立即跟进",
            }
        ],
        "offsite_and_shell_risk": {
            "verdict": "已发现跨地区办公记录",
            "risk_level": "正常参考",
            "note": "多省市实际办公活跃，具备扎实线下实体支撑（样例演练）。",
            "reg_activity_note": "注册地与实际办公活跃区一致",
            "layout_pattern": "多省市办公",
            "active_province_count": 4,
            "active_city_count": 5,
            "active_district_count": 8,
            "shells_filtered": 2,
        },
        "scenario_playbooks": [
            {
                "scenario": "B2B 同楼宇精准走访拓客",
                "audience": "区域销售 / 线下 BD 团队",
                "signal": "已筛选有招投标记录且未发现需复核司法事项的外部企业，并自动隔离集团关联主体（样例演练）",
                "action": "按有招投标记录且未发现需复核司法事项的企业优先拜访，配合 Excel 路书推进线下触达。",
                "tone": "ok",
            },
            {
                "scenario": "商办楼宇配套与入驻企业评估与招商挖角",
                "audience": "产业园招商 / 商办经纪 / 企业选址",
                "signal": "广州周大福金融中心定级 S级·高密度科创/名企地标，高资本租户占比约 70.1%",
                "action": "适合作为华南区域标杆选址及大客户高密集中拜访载体。",
                "tone": "navy",
            },
        ],
        "probe_errors": [],
        "methodology": "样例包含楼宇与入驻企业、近3年企业迁移、注册地址与实际办公地址，以及部分企业的司法和招投标记录。",
    }


def build_building_forensics(
    sweep_model: Mapping[str, Any],
    *,
    probe_result: Optional[Mapping[str, Any]] = None,
    affiliate_expansion: Optional[Mapping[str, Any]] = None,
    sweep_enabled: bool = True,
    deep_probe_enabled: bool = False,
    dry_run: bool = False,
    analysis_mode: Optional[str] = None,
) -> Dict[str, Any]:
    """Compute L3 tenant cluster, vacancy/survival risk & same-building sibling detection + L4 tenant probe."""
    mode = str(analysis_mode or sweep_model.get("analysis_mode") or "enterprise")
    is_building_mode = mode in ("building", "building_compare", "region_scan")
    subject_name = _s(sweep_model.get("subject_name"), "目标楼宇" if is_building_mode else "目标企业")
    if dry_run:
        res = _build_dry_run_forensics(
            subject_name,
            sweep_enabled=sweep_enabled,
            deep_probe_enabled=deep_probe_enabled,
        )
        res["analysis_mode"] = mode
        res["affiliate_expand_enabled"] = False if is_building_mode else bool((affiliate_expansion or {}).get("enabled"))
        if is_building_mode:
            swept_dry = list(sweep_model.get("swept_buildings") or [])
            res["building_prestige_profiles"] = _compute_building_prestige(swept_dry)
            res["building_comparison"] = _build_building_comparison(
                swept_dry, res["building_prestige_profiles"], res.get("vacancy_and_risk") or []
            )
            res["offsite_and_shell_risk"] = {}
            res["scenario_playbooks"] = _build_building_mode_playbooks(
                res["building_prestige_profiles"],
                res["building_comparison"],
                res.get("onsite_ecosystem_partners") or [],
                res.get("sibling_clusters") or [],
                res.get("tenant_probes") or [],
                res.get("vacancy_and_risk") or [],
                analysis_mode=mode,
            )
        return res

    swept: List[Mapping[str, Any]] = list(sweep_model.get("swept_buildings") or []) if sweep_enabled else []
    residents: List[Mapping[str, Any]] = list(sweep_model.get("resident_enterprises") or []) if sweep_enabled else []

    # 1. Tenant industry cluster & anchor concentration (CR3推算)
    ind_office: Counter[str] = Counter()
    ind_reg: Counter[str] = Counter()
    for b in swept:
        for row in (b.get("industries") or []):
            if isinstance(row, Mapping):
                nm = _s(row.get("name"), "")
                if nm and nm != "-":
                    ind_office[nm] += int(row.get("office_count") or 0)
                    ind_reg[nm] += int(row.get("reg_count") or 0)
    if not ind_office and residents:
        for r in residents:
            nm = _s(r.get("industry"), "")
            if nm and nm != "-":
                if r.get("settle_class") == "实际办公入驻":
                    ind_office[nm] += 1
                else:
                    ind_reg[nm] += 1

    all_ind_keys = set(ind_office) | set(ind_reg)
    ind_ranked = sorted(all_ind_keys, key=lambda k: -(ind_office[k] + ind_reg[k]))
    total_ind_office = sum(ind_office.values()) or sum(ind_office[k] + ind_reg[k] for k in all_ind_keys)
    industry_clusters: List[Dict[str, Any]] = []
    for idx, k in enumerate(ind_ranked[:8]):
        vol = ind_office[k] if sum(ind_office.values()) else (ind_office[k] + ind_reg[k])
        share = f"约 {vol / total_ind_office * 100:.1f}%（推算）" if total_ind_office > 0 else "-"
        if idx == 0 and total_ind_office > 0:
            share = share.replace("）", "，主力锚定业态）")
        industry_clusters.append({
            "industry": k,
            "office_count": ind_office[k],
            "reg_count": ind_reg[k],
            "share_hint": share,
        })
    cr3_sum = sum((ind_office[k] if sum(ind_office.values()) else (ind_office[k] + ind_reg[k])) for k in ind_ranked[:3])
    cr3_text = f"约 {cr3_sum / total_ind_office * 100:.1f}%（推算）" if total_ind_office > 0 else "-"

    # 2. Survival / revoked / vacancy risk ratio + 3-year trajectory per building
    vacancy_rows: List[Dict[str, Any]] = []
    vacancy_risk_count = 0
    for b in swept:
        tot = _int(b.get("total_enterprises"))
        off_c = _int(b.get("office_settle_count"))
        off_act = _int(b.get("office_active_count"))
        abn = _int(b.get("abnormal_count"))
        actual_ratio = f"约 {off_c / tot * 100:.1f}%（推算）" if (tot and off_c is not None and tot > 0) else "-"
        hints: List[str] = []
        risk_flag = False
        if abn is not None:
            hints.append(f"异常经营 {abn} 家")
            if tot and tot > 0 and abn / tot >= 0.08:
                risk_flag = True
        if off_c and off_act is not None and off_c > 0:
            surv = off_act / off_c * 100
            hints.append(f"实际办公存续率约 {surv:.1f}%（推算）")
            if surv < 75.0:
                risk_flag = True
        yb_traj = _compute_yearbook_trajectory(b.get("yearbook") or [])
        if yb_traj["is_accelerating_outflow"] or "净流出" in yb_traj["trend_label"]:
            risk_flag = True
        if risk_flag:
            vacancy_risk_count += 1
        vacancy_rows.append({
            "building": _s(b.get("estate_name")),
            "total_enterprises": tot if tot is not None else "-",
            "actual_office_ratio": actual_ratio,
            "abnormal_or_inactive_hint": "；".join(hints) or "待补充存续统计",
            "yearbook_net_flow": f"{yb_traj['latest_summary']} ｜ 近3年：{yb_traj['series_text']}" if yb_traj["series_text"] != "-" else yb_traj["latest_summary"],
            "risk_level": "企业净流出增加" if yb_traj["is_accelerating_outflow"] else (
                "经营异常、存续或迁移情况需复核" if risk_flag else "健康活跃"
            ),
        })

    # 3. Same-building sibling / related-entity cluster detection (equity-verified + heuristic)
    affiliate_map: Mapping[str, Any] = (affiliate_expansion or {}).get("group_affiliate_map") or {}
    sibling_clusters: List[Dict[str, Any]] = []
    by_bldg: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
    for r in residents:
        by_bldg[_s(r.get("building_name"))].append(r)

    for bname, rows in by_bldg.items():
        # 3a. Equity-verified same-building group entities (catches non-brand subsidiaries!)
        eq_members: List[str] = []
        for r in rows:
            ent = _s(r.get("enterprise"), "")
            if not ent or ent == "-":
                continue
            if ent == subject_name or ent in affiliate_map:
                eq_members.append(ent)
        eq_uniq = sorted(set(eq_members))
        seen_sets: set[frozenset[str]] = set()
        if len(eq_uniq) >= 2:
            seen_sets.add(frozenset(eq_uniq))
            sibling_clusters.append({
                "building": bname,
                "basis": "工商股权记录确认（同楼集团全资/控股实体）",
                "member_count": len(eq_uniq),
                "members": "、".join(eq_uniq[:6]) + (f" 等{len(eq_uniq)}家" if len(eq_uniq) > 6 else ""),
                "note": "工商股权记录显示为同一集团内的关联企业，走访名单单独列示。",
            })

        # 3b. Heuristic clustering: shared legal rep / phone / exact floor-room / brand prefix
        rep_groups: Dict[str, List[str]] = defaultdict(list)
        phone_groups: Dict[str, List[str]] = defaultdict(list)
        addr_groups: Dict[str, List[str]] = defaultdict(list)
        prefix_groups: Dict[str, List[str]] = defaultdict(list)
        for r in rows:
            ent = _s(r.get("enterprise"), "")
            if not ent or ent == "-":
                continue
            for rep_k in ("legalRep", "operName", "legalPerson"):
                rv = _s(r.get(rep_k), "")
                if rv and rv != "-":
                    rep_groups[rv].append(ent)
                    break
            for ph_k in ("phone", "tel", "contactPhone"):
                pv = _s(r.get(ph_k), "")
                if pv and pv != "-":
                    phone_groups[pv].append(ent)
                    break
            oaddr = _s(r.get("office_address"), "")
            if oaddr and oaddr != "-" and len(oaddr) >= 8:
                addr_groups[oaddr].append(ent)
            pfx = _brand_prefix(ent)
            if pfx:
                prefix_groups[pfx].append(ent)

        for label, grp_map in (
            ("同楼共享法定代表人", rep_groups),
            ("同楼共享联系电话", phone_groups),
            ("同楼同层/同室聚合", addr_groups),
            ("同楼相同品牌前缀", prefix_groups),
        ):
            for key, members in grp_map.items():
                uniq = sorted(set(members))
                if len(uniq) < 2:
                    continue
                fs = frozenset(uniq)
                if fs in seen_sets:
                    continue
                seen_sets.add(fs)
                sibling_clusters.append({
                    "building": bname,
                    "basis": f"{label}（{key[:18]}）",
                    "member_count": len(uniq),
                    "members": "、".join(uniq[:6]) + (f" 等{len(uniq)}家" if len(uniq) > 6 else ""),
                    "note": "同楼存在关联/兄弟主体线索，建议核验集团统一采购或关联办公归口",
                })
    sibling_clusters.sort(key=lambda x: (0 if "工商股权记录确认" in x.get("basis", "") else 1, -int(x["member_count"])))
    sibling_clusters = sibling_clusters[:12]

    # 4. L4 Tenant probes (strictly empty when deep_probe_enabled is False)
    tenant_probes = list((probe_result or {}).get("tenant_probes") or []) if deep_probe_enabled else []
    probe_errors = list((probe_result or {}).get("errors") or []) if deep_probe_enabled else []
    ext_probes = [x for x in tenant_probes if not x.get("is_group_affiliate")]
    aff_probes = [x for x in tenant_probes if x.get("is_group_affiliate")]

    # 5. High-value commercial scenario engines (100% mined from real building-mcp-server data!)
    prestige_profiles = _compute_building_prestige(swept) if sweep_enabled else []
    building_comparison = _build_building_comparison(swept, prestige_profiles, vacancy_rows) if sweep_enabled else []
    onsite_partners = _mine_onsite_ecosystem_partners(
        residents, "" if is_building_mode else subject_name, affiliate_map
    ) if sweep_enabled else []
    expansion_leads = _mine_expansion_and_relocation_leads(
        [] if is_building_mode else (sweep_model.get("office_points") or []),
        prestige_profiles,
        [] if is_building_mode else (sweep_model.get("relocation_signals") or []),
        {} if is_building_mode else (sweep_model.get("offsite_summary") or {}),
    )
    shell_risk = {} if is_building_mode else _build_offsite_and_shell_risk(sweep_model, affiliate_expansion)
    if is_building_mode:
        scenario_playbooks = _build_building_mode_playbooks(
            prestige_profiles,
            building_comparison,
            onsite_partners,
            sibling_clusters,
            tenant_probes,
            vacancy_rows,
            analysis_mode=mode,
        )
    else:
        scenario_playbooks = _build_scenario_playbooks(
            subject_name,
            sweep_model=sweep_model,
            affiliate_expansion=affiliate_expansion,
            prestige_profiles=prestige_profiles,
            onsite_partners=onsite_partners,
            expansion_leads=expansion_leads,
            shell_risk=shell_risk,
            tenant_probes=tenant_probes,
        )

    return {
        "dry_run": False,
        "analysis_mode": mode,
        "sweep_enabled": bool(sweep_enabled),
        "deep_probe_enabled": bool(deep_probe_enabled),
        "affiliate_expand_enabled": False if is_building_mode else bool((affiliate_expansion or {}).get("enabled")),
        "summary_kpis": {
            "anchor_industry": industry_clusters[0]["industry"] if industry_clusters else "-",
            "industry_cr3_pct": cr3_text,
            "vacancy_risk_buildings": vacancy_risk_count,
            "sibling_cluster_count": len(sibling_clusters),
            "probed_tenants": len(tenant_probes),
            "external_probed_tenants": len(ext_probes),
            "group_affiliate_tenants": len(aff_probes),
            "high_risk_tenants": sum(1 for x in ext_probes if x.get("is_high_risk")),
            "historical_risk_tenants": sum(1 for x in ext_probes if (not x.get("is_high_risk")) and x.get("has_historical_risk")),
            "active_bid_tenants": sum(1 for x in ext_probes if int(x.get("bid_total") or 0) > 0),
            "onsite_partner_count": len(onsite_partners),
            "expansion_lead_count": len(expansion_leads),
            "elite_high_tech_total": sum(int(p.get("high_tech_count") or 0) for p in prestige_profiles),
            "elite_giant_total": sum(int(p.get("giant_count") or 0) for p in prestige_profiles),
        },
        "industry_clusters": industry_clusters,
        "vacancy_and_risk": vacancy_rows,
        "sibling_clusters": sibling_clusters,
        "building_prestige_profiles": prestige_profiles,
        "building_comparison": building_comparison,
        "onsite_ecosystem_partners": onsite_partners,
        "expansion_and_relocation_leads": expansion_leads,
        "offsite_and_shell_risk": shell_risk,
        "scenario_playbooks": scenario_playbooks,
        "tenant_probes": tenant_probes,
        "probe_errors": probe_errors,
        "methodology": (
            "楼宇载体直出模式：基于楼宇硬件、23类榜单名企、资本/年限分布、近3年迁移轨迹、跨城驻场伙伴与同楼集团集群建模，并通过专项数据能力完成重点租户风控与标讯核查。"
            if is_building_mode
            else "基于清洗后数据执行楼宇配套与入驻企业（榜单名企/资本/成熟度/硬件）、近3年迁移轨迹、异地驻场生态伙伴挖掘、招聘披露地址及办公地址的核验；全资子公司关联核查与驻楼风控/标讯核验均通过专项数据能力完成。"
        ),
    }
