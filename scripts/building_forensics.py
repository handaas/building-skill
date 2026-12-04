#!/usr/bin/env python3
"""L3 tenant industry cluster, vacancy/revoked risk & sibling-entity cluster forensics + L4 tenant probe for building-skill."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any, Dict, List, Mapping, Optional, Sequence


_PREFIX_STOP = re.compile(
    r"(有限|股份|责任|公司|集团|科技|技术|信息|数据|智能|咨询|管理|投资|控股|贸易|实业|电子|网络|软件|服务|中心|研究院|合伙|事务所|分部|分公司).*"
)
_REGION_PREFIX = re.compile(
    r"^(北京|上海|天津|重庆|广州|深圳|杭州|南京|苏州|成都|武汉|长沙|西安|佛山|东莞|珠海|惠州|宁波|厦门|青岛|济南|合肥|郑州|广东|浙江|江苏|四川|湖北|湖南|福建|山东|中国|中华|华夏|华南|华东|华北|大湾区|粤港澳)"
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
                "risk_level": "正常参考",
                "risk_flags": "暂无红线命中",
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
                "risk_level": "中关注",
                "risk_flags": "被执行(1)、开庭(3)",
                "bid_total": 0,
                "sweep_priority": "风险预警（先核验后拜访）",
                "is_high_risk": True,
            },
            {
                "name": "示例大湾区AI视觉科技有限公司",
                "building": "腾讯滨海大厦",
                "settle_class": "实际办公入驻",
                "industry": "软件和信息技术",
                "risk_score": "92",
                "risk_level": "正常参考",
                "risk_flags": "暂无红线命中",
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
                    "risk_flags": "暂无红线命中",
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
            "methodology": "【样例演练】仅基于目标企业办公网点口径；深度楼宇扫楼已关闭。",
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
        "probe_errors": [],
        "methodology": "【样例演练】L3 执行驻楼行业锚定集中度、存续/空置/迁出风险率与同楼关联实体聚类；L4 跨风险与标讯 MCP 穿透重点驻楼企业。",
    }


def build_building_forensics(
    sweep_model: Mapping[str, Any],
    *,
    probe_result: Optional[Mapping[str, Any]] = None,
    sweep_enabled: bool = True,
    deep_probe_enabled: bool = False,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Compute L3 tenant cluster, vacancy/survival risk & same-building sibling detection + L4 tenant probe."""
    subject_name = _s(sweep_model.get("subject_name"), "目标企业")
    if dry_run:
        return _build_dry_run_forensics(
            subject_name,
            sweep_enabled=sweep_enabled,
            deep_probe_enabled=deep_probe_enabled,
        )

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

    # 2. Survival / revoked / vacancy risk ratio per building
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
        yb = b.get("yearbook") or []
        net_flow = "未返回年鉴迁移记录"
        if yb:
            latest = yb[-1]
            si = _int(latest.get("settle_in_count")) or 0
            mo = _int(latest.get("move_out_count")) or 0
            ls = _int(latest.get("loss_count")) or 0
            net_status = "净流出预警" if (mo + ls) > si else "净流入"
            if (mo + ls) > si:
                risk_flag = True
            net_flow = f"{latest.get('year')} 年迁入 {si} / 迁出 {mo} / 灭失 {ls}（{net_status}）"
        if risk_flag:
            vacancy_risk_count += 1
        vacancy_rows.append({
            "building": _s(b.get("estate_name")),
            "total_enterprises": tot if tot is not None else "-",
            "actual_office_ratio": actual_ratio,
            "abnormal_or_inactive_hint": "；".join(hints) or "待补充存续统计",
            "yearbook_net_flow": net_flow,
            "risk_level": "空置/流失关注" if risk_flag else "健康活跃",
        })

    # 3. Same-building sibling / related-entity cluster detection
    sibling_clusters: List[Dict[str, Any]] = []
    by_bldg: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
    for r in residents:
        by_bldg[_s(r.get("building_name"))].append(r)

    for bname, rows in by_bldg.items():
        # Group by shared legal rep / phone / exact floor-room / brand prefix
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

        seen_sets: set[frozenset[str]] = set()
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
    sibling_clusters.sort(key=lambda x: -int(x["member_count"]))
    sibling_clusters = sibling_clusters[:12]

    # 4. L4 Tenant probes (strictly empty when deep_probe_enabled is False)
    tenant_probes = list((probe_result or {}).get("tenant_probes") or []) if deep_probe_enabled else []
    probe_errors = list((probe_result or {}).get("errors") or []) if deep_probe_enabled else []

    return {
        "dry_run": False,
        "sweep_enabled": bool(sweep_enabled),
        "deep_probe_enabled": bool(deep_probe_enabled),
        "summary_kpis": {
            "anchor_industry": industry_clusters[0]["industry"] if industry_clusters else "-",
            "industry_cr3_pct": cr3_text,
            "vacancy_risk_buildings": vacancy_risk_count,
            "sibling_cluster_count": len(sibling_clusters),
            "probed_tenants": len(tenant_probes),
            "high_risk_tenants": sum(1 for x in tenant_probes if x.get("is_high_risk")),
            "active_bid_tenants": sum(1 for x in tenant_probes if int(x.get("bid_total") or 0) > 0),
        },
        "industry_clusters": industry_clusters,
        "vacancy_and_risk": vacancy_rows,
        "sibling_clusters": sibling_clusters,
        "tenant_probes": tenant_probes,
        "probe_errors": probe_errors,
        "methodology": "L3 基于清洗后驻楼/楼宇数据执行业态锚定集中度（CR3 推算）、存续/空置/净流出风险评估与同楼关联实体聚类；L4 开启时穿透重点驻楼企业的司法风险与招投标活跃度。",
    }
