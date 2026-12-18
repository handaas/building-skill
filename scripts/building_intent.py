#!/usr/bin/env python3
"""Automatic user-intent & analysis-mode router for building-skill.

Routes natural-language queries or explicit CLI parameters into one of 4 native modes:
  1. ``enterprise``       — Start from an enterprise: national office footprint, wholly-owned
                            subsidiary expansion, offsite/shell check & same-building sweep.
  2. ``building``         — Start from a single building/park: deep asset quality, 4-dim tenant
                            structure, 3-yr migration cycle, cross-city onsite partners & L4 risk/bid.
  3. ``building_compare`` — Side-by-side benchmarking of 2-4 buildings/parks for site selection
                            or competitive leasing / tenant poaching.
  4. ``region_scan``      — Screen buildings/parks in a city/province/property-type and deep-dive
                            the top high-density carriers.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple


MODE_LABELS: Dict[str, str] = {
    "enterprise": "企业办公网点与全资穿透模式",
    "building": "单楼宇/园区深度体检与走访模式",
    "building_compare": "多楼宇/园区横向对标与选址模式",
    "region_scan": "区域/商圈载体筛选与扫描模式",
    "footprint": "全国异地办公与跨省扩张足迹模式",
}

# City/Municipality -> MCP building_bigdata_building_query comma-separated address
_CITY_TO_MCP_ADDR: Dict[str, str] = {
    "北京": "北京",
    "上海": "上海",
    "天津": "天津",
    "重庆": "重庆",
    "深圳": "广东省,深圳市",
    "广州": "广东省,广州市",
    "佛山": "广东省,佛山市",
    "东莞": "广东省,东莞市",
    "珠海": "广东省,珠海市",
    "惠州": "广东省,惠州市",
    "中山": "广东省,中山市",
    "杭州": "浙江省,杭州市",
    "宁波": "浙江省,宁波市",
    "温州": "浙江省,温州市",
    "嘉兴": "浙江省,嘉兴市",
    "绍兴": "浙江省,绍兴市",
    "南京": "江苏省,南京市",
    "苏州": "江苏省,苏州市",
    "无锡": "江苏省,无锡市",
    "常州": "江苏省,常州市",
    "南通": "江苏省,南通市",
    "成都": "四川省,成都市",
    "绵阳": "四川省,绵阳市",
    "武汉": "湖北省,武汉市",
    "长沙": "湖南省,长株潭" if False else "湖南省,长沙市",
    "西安": "陕西省,西安市",
    "郑州": "河南省,郑州市",
    "合肥": "安徽省,合肥市",
    "福州": "福建省,福州市",
    "厦门": "福建省,厦门市",
    "泉州": "福建省,泉州市",
    "济南": "山东省,济南市",
    "青岛": "山东省,青岛市",
    "烟台": "山东省,烟台市",
    "沈阳": "辽宁省,沈阳市",
    "大连": "辽宁省,大连市",
    "哈尔滨": "黑龙江省,哈尔滨市",
    "长春": "吉林省,长春市",
    "昆明": "云南省,昆明市",
    "贵阳": "贵州省,贵阳市",
    "南宁": "广西壮族自治区,南宁市",
    "海口": "海南省,海口市",
    "石家庄": "河北省,石家庄市",
    "太原": "山西省,太原市",
    "南昌": "江西省,南昌市",
    "呼和浩特": "内蒙古自治区,呼和浩特市",
    "兰州": "甘肃省,兰州市",
    "银川": "宁夏回族自治区,银川市",
    "西宁": "青海省,西宁市",
    "乌鲁木齐": "新疆维吾尔自治区,乌鲁木齐市",
    "拉萨": "西藏自治区,拉萨市",
}

_PROVINCES = (
    "广东省", "浙江省", "江苏省", "四川省", "湖北省", "湖南省", "陕西省", "河南省",
    "安徽省", "福建省", "山东省", "辽宁省", "黑龙江省", "吉林省", "云南省", "贵州省",
    "广西壮族自治区", "海南省", "河北省", "山西省", "江西省", "内蒙古自治区", "甘肃省",
    "宁夏回族自治区", "青海省", "新疆维吾尔自治区", "西藏自治区",
)

_PROPERTY_TYPES = ("写字楼", "产业园", "综合体", "公寓酒店", "展会中心")

_ENT_LEGAL_RE = re.compile(
    r"([\u4e00-\u9fa5A-Za-z0-9()（）·]{2,42}?(?:股份有限公司|有限责任公司|有限公司|合伙企业|律师事务所|会计师事务所|事务所|集团公司|集团))"
)
_ENT_INTENT_CUES = (
    "办公网点", "办公地点", "办公地址", "全国网点", "异地办公", "全资子公司", "子公司",
    "母公司", "控股", "企业搬迁", "潜在搬迁", "同楼客户", "同楼宇客户", "空壳", "挂靠",
)
_COMPARE_CUES_RE = re.compile(r"(?:对比|比较|横向|选址对比|PK|pk|\bvs\b|\bVS\b|哪家更|哪个更|和|与)")
_SCAN_CUES = ("扫描", "筛选", "有哪些", "盘点", "排行", "排名", "推荐", "找楼", "优质园区", "头部写字楼", "载体清单", "园区清单")

_BLDG_SUFFIX_PAT = (
    r"(?:科技生态园|生态科技园|高新技术产业园|高科技园区|产业园区|软件园区|科技园区|科学园区|"
    r"产业园|软件园|科技园|科学园|生态园|工业园|创业园|创意园|孵化园|示范园|物流园|园区|"
    r"金融中心|国际中心|商务中心|研发中心|科创中心|创新中心|会展中心|展会中心|中心|"
    r"科技广场|国际广场|商务广场|广场|写字楼|办公楼|商务楼|大楼|大厦|科技城|科学城|智谷|数谷|商务港|创新港|国际城|基地)"
    r"(?:[-—]?(?:[A-Za-z0-9]+|[一二三四五六七八九十]+)(?:区|期|栋|座|号楼|幢))?"
)
_BLDG_ENTITY_RE = re.compile(rf"([\u4e00-\u9fa5A-Za-z0-9·]{{2,28}}?{_BLDG_SUFFIX_PAT})")
_HEX_ESTATE_ID_RE = re.compile(r"^[0-9a-fA-F]{16}$")

_ENT_CLEAN_LEAD_RE = re.compile(
    r"^(?:请|帮我|帮忙|麻烦|我想|我要|能否|可以|能不能|查一下|查一查|查下|查|查询|看看|看一下|了解|分析|剖析|评估|调研|关于|针对|目标|企业|公司)+"
)
_BLDG_NOISE_INSIDE_RE = re.compile(r"(?:有哪些|哪些|什么|值得|推荐|适合|扫楼|看看|查一下|帮我|的|里|内|周边|附近|所有|全部|热门|头部|优质|著名)")
_FILLER_SUFFIX_RE = re.compile(
    r"(?:怎么样|好不好|值不值得|值得去吗|值得入驻吗|适合选址吗|适合扫楼吗|的情况|的分析|的画像|的报告|的数据|的信息|入驻企业|入驻情况|租户情况|办公网点|全国网点|扫楼名录|扫楼|分析|剖析|评估|体检|报告|画像|对比|比较|选址|招商|挖角|哪家好|哪个好|吧|吗|呢|\?|？|。|!|！)+$"
)
_REGION_ONLY_PREFIX_RE = re.compile(
    r"^(?:(?:广东|浙江|江苏|四川|湖北|湖南|陕西|河南|安徽|福建|山东|辽宁|黑龙江|吉林|云南|贵州|广西|海南|河北|山西|江西|内蒙古|甘肃|宁夏|青海|新疆|西藏)(?:省|自治区)?)?"
    r"(?:北京|上海|天津|重庆|深圳|广州|佛山|东莞|珠海|惠州|中山|杭州|宁波|温州|嘉兴|绍兴|南京|苏州|无锡|常州|南通|成都|绵阳|武汉|长沙|西安|郑州|合肥|福州|厦门|泉州|济南|青岛|烟台|沈阳|大连|哈尔滨|长春|昆明|贵阳|南宁|海口|石家庄|太原|南昌|呼和浩特|兰州|银川|西宁|乌鲁木齐|拉萨)(?:市)?"
    r"(?:[\u4e00-\u9fa5]{1,5}(?:区|县|新区|高新区|开发区|经开区|商圈|片区))?(?:的|内|里|周边|附近)?$"
)


def normalize_mcp_address(raw: Optional[str]) -> Optional[str]:
    """Normalize any region string into building_bigdata_building_query comma format (e.g. '广东省,深圳市' or '北京')."""
    if not raw or not str(raw).strip():
        return None
    s = str(raw).strip()
    # Strip JSON-bracket forms like '[["广东省","深圳市"]]' -> '广东省,深圳市'
    if s.startswith("["):
        parts = [p.strip() for p in re.findall(r'"([^"]+)"', s) if p.strip()]
        if parts:
            s = ",".join(parts[:2])
    if "," in s:
        segs = [x.strip() for x in s.split(",") if x.strip()]
        if len(segs) >= 2:
            if segs[0] in ("北京", "北京市", "上海", "上海市", "天津", "天津市", "重庆", "重庆市"):
                return segs[0].rstrip("市")
            return f"{segs[0]},{segs[1]}"
        s = segs[0] if segs else ""
    for city, mapped in _CITY_TO_MCP_ADDR.items():
        if city in s:
            return mapped
    for prov in _PROVINCES:
        if prov in s or prov.rstrip("省自治区") in s:
            return prov
    return s or None


def _extract_region_from_text(text: str) -> Optional[str]:
    for city, mapped in _CITY_TO_MCP_ADDR.items():
        if city in text:
            return mapped
    for prov in _PROVINCES:
        short = prov.rstrip("省壮族回族维吾尔自治区")
        if prov in text or (len(short) >= 2 and short in text):
            return prov
    return None


def _extract_property_type(text: str) -> Optional[str]:
    for pt in _PROPERTY_TYPES:
        if pt in text:
            return pt
    if any(k in text for k in ("软件园", "科技园", "生态园", "科学园", "工业园", "园区")):
        return "产业园"
    if any(k in text for k in ("商务楼", "办公楼", "甲级楼", "甲级")):
        return "写字楼"
    return None


_FILLER_PREFIX_RE = re.compile(
    r"^(?:请|帮我|帮忙|麻烦|我想|我要|能否|可以|能不能|深入|深度|全面|详细|重点|快速|分析|剖析|调研|评估|体检|查一下|查一查|查下|查|查询|看看|看一下|了解|检索|搜索|扫楼|扫描|对比|比较|关于|针对|从楼宇出发|按楼宇|按企业|的|一下|下|这个|该)+"
)


def _clean_building_token(raw: str) -> str:
    s = str(raw or "").strip()
    s = re.sub(r"[「」『』《》\"'“”‘’]", "", s)
    s = _FILLER_PREFIX_RE.sub("", s).strip()
    s = _FILLER_SUFFIX_RE.sub("", s).strip()
    s = re.sub(r"^(?:对|把|将|给|在|于|查看|看下)", "", s).strip()
    return s


def _clean_enterprise_name(raw: str) -> str:
    s = str(raw or "").strip()
    s = re.sub(r"[「」『』《》\"'“”‘’]", "", s)
    s = _ENT_CLEAN_LEAD_RE.sub("", s).strip()
    return s


def _is_generic_region_building(candidate: str) -> bool:
    """Return True if candidate is just '<region> + generic property type' like '深圳南山区产业园'."""
    m = re.match(r"^(.*?)(写字楼|产业园|产业园区|园区|综合体|公寓酒店|展会中心|办公楼|商务楼)$", candidate)
    if not m:
        return False
    stem = m.group(1).strip()
    if not stem:
        return True
    return bool(_REGION_ONLY_PREFIX_RE.match(stem))


def _extract_building_candidates(text: str) -> List[str]:
    """Extract distinct concrete building/park names from natural-language text."""
    # First strip any explicit legal company names so 'XX科技园运营有限公司' isn't misread as a building
    masked = _ENT_LEGAL_RE.sub(" ", text)
    # Split on explicit compare delimiters first for crisp multi-building capture
    chunks = re.split(r"(?:\s+vs\s+|\s+VS\s+|vs|VS|PK|pk|对比|比较|和|与|、|，|,|/|｜|\|)", masked)
    found: List[str] = []
    seen: set[str] = set()
    for ch in chunks:
        c_clean = _clean_building_token(ch)
        if not c_clean:
            continue
        # If the cleaned chunk itself ends with a building suffix and is short enough, prefer the full chunk
        # (preserves prefixes like '深圳湾科技生态园-二区' or '广州周大福金融中心')
        matches = list(_BLDG_ENTITY_RE.finditer(c_clean))
        if not matches:
            continue
        for m in matches:
            cand = _clean_building_token(m.group(1))
            if not cand or len(cand) < 3:
                continue
            if _BLDG_NOISE_INSIDE_RE.search(cand):
                continue
            if _is_generic_region_building(cand):
                continue
            # Avoid taking pure '研发中心'/'信息中心' when preceded by a full company intent cue
            if cand in ("研发中心", "数据中心", "营销中心", "运营中心", "产业园", "写字楼", "综合体", "软件园", "科技园"):
                continue
            if cand not in seen:
                seen.add(cand)
                found.append(cand)
    return found[:4]


def _split_explicit_list(val: Optional[str]) -> List[str]:
    if not val:
        return []
    parts = re.split(r"[,，、|｜;；]+|\s+(?:vs|VS|PK|pk|对比|和|与)\s+", str(val).strip())
    out: List[str] = []
    for p in parts:
        c = _clean_building_token(p)
        if c and c not in out:
            out.append(c)
    return out


def infer_analysis_intent(
    *,
    query: Optional[str] = None,
    enterprise: Optional[str] = None,
    building: Optional[str] = None,
    building_id: Optional[str] = None,
    address: Optional[str] = None,
    property_type: Optional[str] = None,
) -> Dict[str, Any]:
    """Deterministically infer the analysis mode and clean parameters from CLI args or free-form user query."""
    norm_addr = normalize_mcp_address(address)
    raw_q = str(query or "").strip()

    # 1. Explicit --enterprise takes top priority (100% backward compatible with existing workflows/tests)
    if enterprise and str(enterprise).strip():
        ent = str(enterprise).strip()
        b_ids = _split_explicit_list(building_id)
        return {
            "mode": "enterprise",
            "mode_label": MODE_LABELS["enterprise"],
            "reason": "显式指定企业主体参数（--enterprise）",
            "enterprise": ent,
            "buildings": _split_explicit_list(building),
            "building_ids": b_ids,
            "address": norm_addr,
            "property_type": property_type,
            "region_keyword": None,
            "raw_query": raw_q or ent,
            "ambiguous_fallback": False,
        }

    # 2. Explicit --building or --building-id (without --enterprise)
    explicit_bldgs = _split_explicit_list(building)
    explicit_ids = [x.strip() for x in re.split(r"[,，、\s]+", str(building_id or "").strip()) if x.strip()]
    if explicit_bldgs or explicit_ids:
        total_targets = max(len(explicit_bldgs), len(explicit_ids))
        mode = "building_compare" if total_targets >= 2 else "building"
        return {
            "mode": mode,
            "mode_label": MODE_LABELS[mode],
            "reason": f"显式指定 {total_targets} 个目标楼宇/园区参数",
            "enterprise": None,
            "buildings": explicit_bldgs,
            "building_ids": explicit_ids,
            "address": norm_addr,
            "property_type": property_type,
            "region_keyword": None,
            "raw_query": raw_q or " vs ".join(explicit_bldgs or explicit_ids),
            "ambiguous_fallback": False,
        }

    # 3. Explicit --address / --property-type without --query or --enterprise
    if (norm_addr or property_type) and not raw_q:
        return {
            "mode": "region_scan",
            "mode_label": MODE_LABELS["region_scan"],
            "reason": "显式指定地区/物业类型筛选参数",
            "enterprise": None,
            "buildings": [],
            "building_ids": [],
            "address": norm_addr,
            "property_type": property_type,
            "region_keyword": None,
            "raw_query": f"{norm_addr or '全国'} {property_type or '楼宇/园区'}".strip(),
            "ambiguous_fallback": False,
        }

    # 4. Natural-language automatic routing via --query
    if not raw_q:
        raise ValueError("必须提供 --query、--enterprise、--building、--building-id 或 --address/--property-type 中至少一项")

    # 4a. Direct 16-char hex estateId
    if _HEX_ESTATE_ID_RE.match(raw_q):
        return {
            "mode": "building",
            "mode_label": MODE_LABELS["building"],
            "reason": "自动识别为 16 位楼宇 ID（estateId）",
            "enterprise": None,
            "buildings": [],
            "building_ids": [raw_q],
            "address": norm_addr,
            "property_type": property_type,
            "region_keyword": None,
            "raw_query": raw_q,
            "ambiguous_fallback": False,
        }

    inferred_addr = norm_addr or _extract_region_from_text(raw_q)
    inferred_ptype = property_type or _extract_property_type(raw_q)
    bldg_cands = _extract_building_candidates(raw_q)
    ent_match = _ENT_LEGAL_RE.search(raw_q)
    has_ent_cue = any(c in raw_q for c in _ENT_INTENT_CUES)
    has_compare_cue = bool(_COMPARE_CUES_RE.search(raw_q))
    has_scan_cue = any(c in raw_q for c in _SCAN_CUES)

    # 4b. Multi-building comparison (e.g., "对比西安软件园和深圳湾科技生态园", "国贸大厦 vs 财富金融中心")
    if len(bldg_cands) >= 2 and not ent_match:
        return {
            "mode": "building_compare",
            "mode_label": MODE_LABELS["building_compare"],
            "reason": f"自动识别为多楼宇/园区横向对标需求（识别目标：{' vs '.join(bldg_cands)}）",
            "enterprise": None,
            "buildings": bldg_cands,
            "building_ids": [],
            "address": norm_addr,  # Do NOT lock cross-city comparison to 1 city!
            "property_type": property_type,
            "region_keyword": None,
            "raw_query": raw_q,
            "ambiguous_fallback": False,
        }

    # 4c. Explicit enterprise legal name (e.g., "帮我查华为投资控股有限公司全国网点和子公司")
    if ent_match:
        ent_name = _clean_enterprise_name(ent_match.group(1))
        return {
            "mode": "enterprise",
            "mode_label": MODE_LABELS["enterprise"],
            "reason": f"自动识别为企业法定全称「{ent_name}」，启用企业网点与全资穿透模式",
            "enterprise": ent_name,
            "buildings": bldg_cands,
            "building_ids": [],
            "address": norm_addr,
            "property_type": property_type,
            "region_keyword": None,
            "raw_query": raw_q,
            "ambiguous_fallback": False,
        }

    # 4d. Single concrete building/park name (e.g., "深度体检深圳湾科技生态园", "西安软件园租户和空置分析")
    if len(bldg_cands) == 1 and not has_ent_cue:
        b_name = bldg_cands[0]
        # Avoid forcing city filter if the building name itself doesn't need it, unless user explicitly passed --address
        return {
            "mode": "building",
            "mode_label": MODE_LABELS["building"],
            "reason": f"自动识别为楼宇/园区对象「{b_name}」，启用单楼宇深度体检与走访模式",
            "enterprise": None,
            "buildings": [b_name],
            "building_ids": [],
            "address": norm_addr,
            "property_type": property_type,
            "region_keyword": None,
            "raw_query": raw_q,
            "ambiguous_fallback": False,
        }

    # 4e. Regional / Business-circle carrier screening (e.g., "扫描深圳南山区产业园", "北京有哪些值得扫楼的写字楼")
    if (inferred_addr and (inferred_ptype or has_scan_cue)) or (has_scan_cue and inferred_ptype):
        kw_hint = None
        for special_kw in ("软件园", "科技园", "生态园", "科学园", "工业园", "金融中心"):
            if special_kw in raw_q and not bldg_cands:
                kw_hint = special_kw
                break
        return {
            "mode": "region_scan",
            "mode_label": MODE_LABELS["region_scan"],
            "reason": f"自动识别为区域载体筛选需求（地区：{inferred_addr or '全国'}，类型：{inferred_ptype or '不限'}）",
            "enterprise": None,
            "buildings": [],
            "building_ids": [],
            "address": inferred_addr,
            "property_type": inferred_ptype,
            "region_keyword": kw_hint,
            "raw_query": raw_q,
            "ambiguous_fallback": False,
        }

    # 4f. Enterprise-intent cues with short brand name (e.g., "查一下腾讯全国办公网点")
    cleaned_subj = _clean_building_token(raw_q)
    # Remove trailing enterprise intent cues
    for cue in _ENT_INTENT_CUES:
        cleaned_subj = cleaned_subj.replace(cue, " ")
    cleaned_subj = re.sub(r"(?:的|全国|所有|全部|深度|详细|分布|情况|列表|名单|在哪|在哪里)", " ", cleaned_subj)
    cleaned_subj = " ".join(cleaned_subj.split()).strip() or raw_q

    if has_ent_cue:
        return {
            "mode": "enterprise",
            "mode_label": MODE_LABELS["enterprise"],
            "reason": f"自动识别为企业空间布局分析意图（主体：「{cleaned_subj}」）",
            "enterprise": cleaned_subj,
            "buildings": [],
            "building_ids": [],
            "address": norm_addr,
            "property_type": property_type,
            "region_keyword": None,
            "raw_query": raw_q,
            "ambiguous_fallback": False,
        }

    # 4g. Ambiguous short name (e.g., "华为", "国贸", "张江") -> default enterprise with live disambiguation enabled
    return {
        "mode": "enterprise",
        "mode_label": MODE_LABELS["enterprise"],
        "reason": f"输入「{cleaned_subj}」不含明确后缀，将在实采阶段自动判别企业主体或楼宇载体",
        "enterprise": cleaned_subj,
        "buildings": [],
        "building_ids": [],
        "address": norm_addr,
        "property_type": property_type,
        "region_keyword": None,
        "raw_query": raw_q,
        "ambiguous_fallback": not has_compare_cue,
    }
