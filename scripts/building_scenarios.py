#!/usr/bin/env python3
"""Dedicated high-value scenario analytical models for building-skill.

Currently powers:
  - ``footprint``: National Offsite Workplace & Cross-Province Expansion Footprint
    (strictly single-MCP closed loop over building-mcp-server):
      1. Full `building_bigdata_offsite_office` (provinces / cities / districts + reg activity)
      2. Full `building_bigdata_office_address_stats` (national city distribution)
      3. Multi-page `building_bigdata_office_address_details` (actual vs registered + recruiting leads)
      4. `building_bigdata_enterprise_invest_info` regional subsidiary footprint cross-check
      5. Multi-page `building_bigdata_bidding_info` regional commercial win correlation
      6. `building_bigdata_litigation_risk_profile` Current (近12月/当前存续) vs Historical (12月前) dual-track split
      7. Honest empirical boundary for `building_bigdata_potential_relocation` (omitted cleanly when empty)
"""
from __future__ import annotations

import datetime as dt
import re
from collections import Counter
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from risk_time_split import analyze_risk_bundle_dual
from v2_visual_kit import sanitize_scope_copy

# --------------------------------------------------------------------------- #
# Scenario metadata & filename registry
# --------------------------------------------------------------------------- #

SCENARIO_META: Dict[str, Dict[str, str]] = {
    "footprint": {
        "label": "全国异地办公与跨省扩张足迹模式",
        "html_prefix": "全国异地办公与跨省扩张看板",
        "xlsx_prefix": "全国异地办公与跨省扩张台账",
        "docx_prefix": "全国异地办公与跨省扩张专报",
        "brief_prefix": "异地办公与跨省扩张速报",
        "cover_tag": "全国异地办公与跨省扩张足迹 · 专项决策报告",
        "report_title_suffix": "全国异地办公与跨省扩张足迹分析",
    },
}


def resolve_scenario_mode(payload: Mapping[str, Any]) -> str:
    subj = payload.get("subject") or {}
    ds = payload.get("data_source") or {}
    core = payload.get("core_analysis") or {}
    raw = str(
        subj.get("analysis_mode")
        or ds.get("scenario_mode")
        or core.get("scenario_mode")
        or ""
    ).strip().lower()
    if raw in SCENARIO_META:
        return raw
    if core.get("footprint_expansion"):
        return "footprint"
    return raw or "enterprise"


def get_scenario_meta(mode: str) -> Dict[str, str]:
    return dict(SCENARIO_META.get(mode, SCENARIO_META["footprint"]))


# --------------------------------------------------------------------------- #
# Comprehensive China Province & Prefecture-City Canonical Mapping
# --------------------------------------------------------------------------- #

_PROVINCE_SHORT_TO_FULL: Dict[str, str] = {
    "北京": "北京市", "天津": "天津市", "上海": "上海市", "重庆": "重庆市",
    "河北": "河北省", "山西": "山西省", "辽宁": "辽宁省", "吉林": "吉林省", "黑龙江": "黑龙江省",
    "江苏": "江苏省", "浙江": "浙江省", "安徽": "安徽省", "福建": "福建省", "江西": "江西省",
    "山东": "山东省", "河南": "河南省", "湖北": "湖北省", "湖南": "湖南省", "广东": "广东省",
    "海南": "海南省", "四川": "四川省", "贵州": "贵州省", "云南": "云南省", "陕西": "陕西省",
    "甘肃": "甘肃省", "青海": "青海省", "台湾": "台湾省",
    "内蒙古": "内蒙古自治区", "广西": "广西壮族自治区", "西藏": "西藏自治区",
    "宁夏": "宁夏回族自治区", "新疆": "新疆维吾尔自治区",
    "香港": "香港特别行政区", "澳门": "澳门特别行政区",
}

_PROV_TO_CITIES_RAW: Dict[str, Tuple[str, ...]] = {
    "北京": ("北京",),
    "天津": ("天津",),
    "上海": ("上海",),
    "重庆": ("重庆",),
    "河北": ("石家庄", "唐山", "秦皇岛", "邯郸", "邢台", "保定", "张家口", "承德", "沧州", "廊坊", "衡水", "雄安"),
    "山西": ("太原", "大同", "阳泉", "长治", "晋城", "朔州", "晋中", "运城", "忻州", "临汾", "吕梁"),
    "内蒙古": ("呼和浩特", "包头", "乌海", "赤峰", "通辽", "鄂尔多斯", "呼伦贝尔", "巴彦淖尔", "乌兰察布", "兴安", "锡林郭勒", "阿拉善"),
    "辽宁": ("沈阳", "大连", "鞍山", "抚顺", "本溪", "丹东", "锦州", "营口", "阜新", "辽阳", "盘锦", "铁岭", "朝阳", "葫芦岛"),
    "吉林": ("长春", "吉林", "四平", "辽源", "通化", "白山", "松原", "白城", "延边"),
    "黑龙江": ("哈尔滨", "齐齐哈尔", "鸡西", "鹤岗", "双鸭山", "大庆", "伊春", "佳木斯", "七台河", "牡丹江", "黑河", "绥化", "大兴安岭"),
    "江苏": ("南京", "无锡", "徐州", "常州", "苏州", "南通", "连云港", "淮安", "盐城", "扬州", "镇江", "泰州", "宿迁", "昆山", "江阴", "张家港", "常熟"),
    "浙江": ("杭州", "宁波", "温州", "嘉兴", "湖州", "绍兴", "金华", "衢州", "舟山", "台州", "丽水", "义乌"),
    "安徽": ("合肥", "芜湖", "蚌埠", "淮南", "马鞍山", "淮北", "铜陵", "安庆", "黄山", "滁州", "阜阳", "宿州", "六安", "亳州", "池州", "宣城"),
    "福建": ("福州", "厦门", "莆田", "三明", "泉州", "漳州", "南平", "龙岩", "宁德"),
    "江西": ("南昌", "景德镇", "萍乡", "九江", "新余", "鹰潭", "赣州", "吉安", "宜春", "抚州", "上饶"),
    "山东": ("济南", "青岛", "淄博", "枣庄", "东营", "烟台", "潍坊", "济宁", "泰安", "威海", "日照", "临沂", "德州", "聊城", "滨州", "菏泽"),
    "河南": ("郑州", "开封", "洛阳", "平顶山", "安阳", "鹤壁", "新乡", "焦作", "濮阳", "许昌", "漯河", "三门峡", "南阳", "商丘", "信阳", "周口", "驻马店", "济源"),
    "湖北": ("武汉", "黄石", "十堰", "宜昌", "襄阳", "鄂州", "荆门", "孝感", "荆州", "黄冈", "咸宁", "随州", "恩施", "仙桃", "潜江", "天门"),
    "湖南": ("长沙", "株洲", "湘潭", "衡阳", "邵阳", "岳阳", "常德", "张家界", "益阳", "郴州", "永州", "怀化", "娄底", "湘西"),
    "广东": ("广州", "韶关", "深圳", "珠海", "汕头", "佛山", "江门", "湛江", "茂名", "肇庆", "惠州", "梅州", "汕尾", "河源", "阳江", "清远", "东莞", "中山", "潮州", "揭阳", "云浮"),
    "广西": ("南宁", "柳州", "桂林", "梧州", "北海", "防城港", "钦州", "贵港", "玉林", "百色", "贺州", "河池", "来宾", "崇左"),
    "海南": ("海口", "三亚", "三沙", "儋州", "琼海", "文昌", "万宁", "陵水", "澄迈"),
    "四川": ("成都", "自贡", "攀枝花", "泸州", "德阳", "绵阳", "广元", "遂宁", "内江", "乐山", "南充", "眉山", "宜宾", "广安", "达州", "雅安", "巴中", "资阳", "阿坝", "甘孜", "凉山"),
    "贵州": ("贵阳", "六盘水", "遵义", "安顺", "毕节", "铜仁", "黔西南", "黔东南", "黔南", "贵安"),
    "云南": ("昆明", "曲靖", "玉溪", "保山", "昭通", "丽江", "普洱", "临沧", "楚雄", "红河", "文山", "西双版纳", "大理", "德宏", "怒江", "迪庆"),
    "西藏": ("拉萨", "日喀则", "昌都", "林芝", "山南", "那曲", "阿里"),
    "陕西": ("西安", "铜川", "宝鸡", "咸阳", "渭南", "延安", "汉中", "榆林", "安康", "商洛", "西咸"),
    "甘肃": ("兰州", "嘉峪关", "金昌", "白银", "天水", "武威", "张掖", "平凉", "酒泉", "庆阳", "定西", "陇南", "临夏", "甘南"),
    "青海": ("西宁", "海东", "海北", "黄南", "海南藏族", "果洛", "玉树", "海西"),
    "宁夏": ("银川", "石嘴山", "吴忠", "固原", "中卫"),
    "新疆": ("乌鲁木齐", "克拉玛依", "吐鲁番", "哈密", "昌吉", "博尔塔拉", "巴音郭楞", "阿克苏", "克孜勒苏", "喀什", "和田", "伊犁", "塔城", "阿勒泰", "石河子"),
    "香港": ("香港",),
    "澳门": ("澳门",),
    "台湾": ("台北", "高雄", "台中", "新竹", "桃园", "台南"),
}

CITY_PREFIX_TO_PROVINCE: Dict[str, str] = {}
for _p_short, _c_list in _PROV_TO_CITIES_RAW.items():
    for _c in _c_list:
        CITY_PREFIX_TO_PROVINCE[_c] = _p_short

# Longest prefix first to prevent ambiguous prefix hits (e.g. 海南藏族 vs 海南)
_SORTED_CITY_PREFIXES: Tuple[str, ...] = tuple(sorted(CITY_PREFIX_TO_PROVINCE.keys(), key=len, reverse=True))
_SORTED_PROV_SHORTS: Tuple[str, ...] = tuple(sorted(_PROVINCE_SHORT_TO_FULL.keys(), key=len, reverse=True))


def norm_province_short(raw: Any) -> str:
    """Normalize any province name into canonical short key (e.g. '广东省' -> '广东', '北京市' -> '北京')."""
    if isinstance(raw, Mapping):
        raw = raw.get("province") or raw.get("city") or raw.get("value") or ""
    s = " ".join(str(raw or "").split()).strip()
    if not s or s == "-":
        return ""
    for suffix in ("维吾尔自治区", "壮族自治区", "回族自治区", "自治区", "特别行政区", "省", "市"):
        if s.endswith(suffix) and len(s) > len(suffix):
            s = s[: -len(suffix)]
            break
    if s in _PROVINCE_SHORT_TO_FULL:
        return s
    for p in _SORTED_PROV_SHORTS:
        if s.startswith(p):
            return p
    return ""


def city_to_province_short(city_name: Any) -> str:
    s = " ".join(str(city_name or "").split()).strip()
    if not s or s == "-":
        return ""
    for pref in _SORTED_CITY_PREFIXES:
        if s.startswith(pref):
            return CITY_PREFIX_TO_PROVINCE[pref]
    return norm_province_short(s)


def resolve_province_short(prov: Any = "", city: Any = "", addr: Any = "") -> str:
    p = norm_province_short(prov)
    if p:
        return p
    c = city_to_province_short(city)
    if c:
        return c
    if isinstance(addr, Mapping):
        p2 = norm_province_short(addr.get("province"))
        if p2:
            return p2
        c2 = city_to_province_short(addr.get("city"))
        if c2:
            return c2
        addr = addr.get("value") or addr.get("address") or ""
    astr = " ".join(str(addr or "").split()).strip()
    if not astr or astr == "-":
        return ""
    for p_cand in _SORTED_PROV_SHORTS:
        if astr.startswith(p_cand) or (_PROVINCE_SHORT_TO_FULL[p_cand] in astr[:10]):
            return p_cand
    for pref in _SORTED_CITY_PREFIXES:
        if pref in astr[:16]:
            return CITY_PREFIX_TO_PROVINCE[pref]
    return ""


# --------------------------------------------------------------------------- #
# Pure Formatting & Extraction Helpers
# --------------------------------------------------------------------------- #

_SHELL_RE = re.compile(r"(?:投资|基金|合伙|私募|创投|创业投资|股权|资产管理|资本|控股|持股平台)")
_INACTIVE_RE = re.compile(r"(?:注销|吊销|清算|迁出|停业)")
_SOURCE_CN = {
    "enterprise": "工商登记",
    "office": "办公地址",
    "recruiting": "招聘信息",
    "registered": "工商登记",
    "bidding": "招投标信息",
}


def _text(v: Any, default: str = "-") -> str:
    if v in (None, "", [], {}):
        return default
    if isinstance(v, Mapping):
        for k in ("value", "address", "name"):
            if v.get(k):
                return " ".join(str(v[k]).split()) or default
        parts = [str(v[k]).strip() for k in ("province", "city", "district") if v.get(k)]
        return "".join(parts) or default
    s = " ".join(str(v).split()).strip()
    return s or default


def _int_val(v: Any) -> int:
    if isinstance(v, bool) or v in (None, "", "-"):
        return 0
    if isinstance(v, (int, float)):
        return int(v)
    m = re.search(r"-?\d+", str(v).replace(",", ""))
    return int(m.group(0)) if m else 0


def _float_wan(v: Any) -> Optional[float]:
    if v in (None, "", "-") or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        val = float(v)
        return val if val > 0 else None
    s = str(v).replace(",", "").strip()
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(亿|万)?", s)
    if not m:
        return None
    num = float(m.group(1))
    unit = m.group(2) or ""
    if unit == "亿":
        return num * 10000.0
    if "元" in s and "万" not in s and "亿" not in s and num >= 10000:
        return num / 10000.0
    return num if num > 0 else None


def _fmt_wan(val: Optional[float]) -> str:
    if val is None or val <= 0:
        return "-"
    if val >= 10000:
        return f"{val / 10000:,.2f} 亿元"
    return f"{val:,.2f} 万元"


def _format_source_ratio_exact(raw: Any) -> Tuple[str, Optional[float]]:
    """Preserve upstream ratio precision strictly (AGENTS.md Numerical Discipline)."""
    if raw in (None, "", "-", "—") or isinstance(raw, bool):
        return "-", None
    if isinstance(raw, str):
        s = raw.strip()
        if "%" in s:
            try:
                num = float(s.replace("%", "").replace(",", "").strip())
                return s, num
            except ValueError:
                return s, None
        try:
            f = float(s.replace(",", ""))
        except ValueError:
            return s, None
    elif isinstance(raw, (int, float)):
        f = float(raw)
    else:
        return "-", None

    if f == 0:
        return "0%", 0.0
    pct = f * 100.0 if 0.0 < f <= 1.0 else f
    if abs(pct - round(pct)) < 1e-9:
        return f"{int(round(pct))}%", pct
    return f"{pct:g}%", pct


def _format_capital(raw: Any) -> Tuple[str, float]:
    if isinstance(raw, Mapping):
        val = raw.get("value") if raw.get("value") is not None else raw.get("amount")
        coin = str(raw.get("coinType") or raw.get("currency") or raw.get("unit") or "").strip()
        if val in (None, ""):
            return "-", 0.0
        try:
            num = float(val)
        except (TypeError, ValueError):
            return _text(val), 0.0
        if num >= 1e8:
            disp = f"{num / 1e8:,.2f} 亿" + (f" {coin}" if coin else "")
            return disp, num / 10000.0
        if num >= 1e4:
            disp = f"{num / 1e4:,.2f} 万" + (f" {coin}" if coin else "")
            return disp, num / 10000.0
        return f"{num:,.0f}" + (f" {coin}" if coin else ""), num / 10000.0
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        num = float(raw)
        if num >= 1e8:
            return f"{num / 1e8:,.2f} 亿元", num / 10000.0
        if num >= 1e4:
            return f"{num / 1e4:,.2f} 万元", num / 10000.0
        return f"{num:,.0f} 元", num / 10000.0
    s = _text(raw)
    return s, _float_wan(s) or 0.0


def _extract_rows(raw: Any, keys: Sequence[str] = ("resultList", "list", "items", "data")) -> List[Dict[str, Any]]:
    if isinstance(raw, list):
        return [x for x in raw if isinstance(x, Mapping)]
    if isinstance(raw, Mapping):
        if raw.get("_error") or raw.get("error"):
            return []
        inner = raw.get("result") if isinstance(raw.get("result"), Mapping) else raw
        for k in keys:
            v = inner.get(k)
            if isinstance(v, list):
                return [dict(x) for x in v if isinstance(x, Mapping)]
    return []


def _is_empty_relocation(raw: Any) -> bool:
    if raw in (None, "", [], {}):
        return True
    if isinstance(raw, Mapping):
        if raw.get("error") or raw.get("_error"):
            return True
        blob = " ".join(str(raw.get(k) or "") for k in ("text", "message", "msg"))
        if "查询数据为空" in blob:
            return True
        if set(raw.keys()) <= {"error", "_error", "text", "message", "msg", "code", "status", "success", "total"}:
            return True
    return False


# --------------------------------------------------------------------------- #
# Core Scenario Model Builder: National Offsite & Cross-Province Footprint
# --------------------------------------------------------------------------- #

def build_footprint_expansion_model(
    *,
    enterprise: str,
    profile: Optional[Mapping[str, Any]] = None,
    offsite_raw: Any = None,
    office_stats_raw: Any = None,
    office_details_raw: Any = None,
    invest_raw: Any = None,
    bidding_raw: Any = None,
    litigation_raw: Any = None,
    relocation_raw: Any = None,
    pagination_info: Optional[Mapping[str, Any]] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Build full National Offsite Workplace & Cross-Province Expansion Footprint model."""
    prof = dict(profile or {})
    pag = dict(pagination_info or {})

    # 1. Offsite Office National Map (30 provinces / 109 cities / 188 districts for Huawei Tech!)
    off_inner: Mapping[str, Any] = {}
    if isinstance(offsite_raw, Mapping) and not offsite_raw.get("error") and not offsite_raw.get("_error"):
        off_inner = offsite_raw.get("result") if isinstance(offsite_raw.get("result"), Mapping) else offsite_raw

    raw_off_provs = [str(x).strip() for x in (off_inner.get("activeProvince") or []) if str(x or "").strip()]
    raw_off_cities = [str(x).strip() for x in (off_inner.get("activeCity") or []) if str(x or "").strip()]
    raw_off_districts = [str(x).strip() for x in (off_inner.get("activeDistrict") or []) if str(x or "").strip()]

    off_prov_shorts: List[str] = []
    for p in raw_off_provs:
        ps = norm_province_short(p)
        if ps and ps not in off_prov_shorts:
            off_prov_shorts.append(ps)

    off_cities_by_prov: Dict[str, List[str]] = {}
    for c in raw_off_cities:
        ps = city_to_province_short(c)
        if ps:
            lst = off_cities_by_prov.setdefault(ps, [])
            if c not in lst:
                lst.append(c)
            if ps not in off_prov_shorts:
                off_prov_shorts.append(ps)

    reg_addr_obj = off_inner.get("address") if isinstance(off_inner.get("address"), Mapping) else {}
    reg_address = _text(reg_addr_obj) if reg_addr_obj else _text(prof.get("address"))
    reg_prov = resolve_province_short(reg_addr_obj.get("province") if isinstance(reg_addr_obj, Mapping) else "", reg_addr_obj.get("city") if isinstance(reg_addr_obj, Mapping) else "", reg_address)
    reg_city = _text(reg_addr_obj.get("city"), "") if isinstance(reg_addr_obj, Mapping) else ""
    reg_prov_inactive = bool(off_inner.get("regAddressProvinceNotActive"))
    reg_city_inactive = bool(off_inner.get("regAddressCityNotActive"))
    reg_dist_inactive = bool(off_inner.get("regAddressDistrictNotActive"))
    if reg_prov_inactive:
        reg_activity_note = "注册省份非活跃（需核验注册地与实际经营地分离风险）"
    elif reg_city_inactive:
        reg_activity_note = "注册城市非活跃（存在跨城异地办公分离特征）"
    elif reg_dist_inactive:
        reg_activity_note = "注册区县非活跃（同城跨区办公特征）"
    else:
        reg_activity_note = "注册地省市区均处于实际办公活跃状态"

    is_nationwide = bool(off_inner.get("isNationwideLayout")) or len(off_prov_shorts) >= 10
    is_prod_int = bool(off_inner.get("isProductionIntegration"))
    is_prod_sep = bool(off_inner.get("isProductionSeparation"))
    if is_nationwide and is_prod_int:
        layout_pattern = f"全国网格化产研一体布局（{len(off_prov_shorts)} 省 / {len(raw_off_cities)} 城 / {len(raw_off_districts)} 区县）"
    elif is_nationwide and is_prod_sep:
        layout_pattern = f"全国网格化产销分离布局（{len(off_prov_shorts)} 省 / {len(raw_off_cities)} 城 / {len(raw_off_districts)} 区县）"
    elif is_nationwide:
        layout_pattern = f"全国多省网格化布局（{len(off_prov_shorts)} 省 / {len(raw_off_cities)} 城）"
    elif len(raw_off_cities) >= 2:
        layout_pattern = f"多城办公（{len(off_prov_shorts)} 省 / {len(raw_off_cities)} 城）"
    else:
        layout_pattern = "本地聚焦型办公布局"

    # 2. National Office Address City Stats (full 94 cities / 217 total offices)
    stats_inner: Mapping[str, Any] = {}
    if isinstance(office_stats_raw, Mapping) and not office_stats_raw.get("error") and not office_stats_raw.get("_error"):
        stats_inner = office_stats_raw.get("result") if isinstance(office_stats_raw.get("result"), Mapping) else office_stats_raw
    raw_city_stats = [dict(x) for x in (stats_inner.get("officeCityStats") or []) if isinstance(x, Mapping) and x.get("city")]
    city_stats_map: Dict[str, int] = {}
    stats_by_prov: Dict[str, int] = Counter()
    stats_cities_by_prov: Dict[str, List[Tuple[str, int]]] = {}
    for row in raw_city_stats:
        cname = _text(row.get("city"), "")
        cnt = _int_val(row.get("count") or row.get("value"))
        if not cname or cnt <= 0:
            continue
        city_stats_map[cname] = city_stats_map.get(cname, 0) + cnt
        ps = city_to_province_short(cname)
        if ps:
            stats_by_prov[ps] += cnt
            stats_cities_by_prov.setdefault(ps, []).append((cname, cnt))
    total_office_stats = sum(city_stats_map.values())
    stats_city_count = max(len(city_stats_map), _int_val(stats_inner.get("cityCount")))

    # Net-extra offsite active cities not in fixed office_address_stats
    stats_city_set_norm = {c.rstrip("市") for c in city_stats_map}
    net_offsite_only_cities = [
        c for c in raw_off_cities if c.rstrip("市") not in stats_city_set_norm
    ]

    # 3. Full Multi-Page Office Address Details (clean + dedup)
    det_rows_raw = _extract_rows(office_details_raw)
    det_upstream_total = _int_val(office_details_raw.get("total") if isinstance(office_details_raw, Mapping) else 0) or len(det_rows_raw)
    seen_office_keys: Set[Tuple[str, str]] = set()
    office_ledger: List[Dict[str, Any]] = []
    office_dedup_removed = 0
    det_by_prov: Counter[str] = Counter()
    rec_by_prov: Counter[str] = Counter()
    settle_counter: Counter[str] = Counter()
    source_counter: Counter[str] = Counter()
    recruiting_leads: List[Dict[str, Any]] = []
    explicit_building_ids: Set[str] = set()

    for row in det_rows_raw:
        oa = row.get("officeAddress") if isinstance(row.get("officeAddress"), Mapping) else {}
        addr_val = _text(oa)
        city_v = _text(oa.get("city") if isinstance(oa, Mapping) else "", "-")
        dist_v = _text(oa.get("district") if isinstance(oa, Mapping) else "", "-")
        prov_s = resolve_province_short(oa.get("province") if isinstance(oa, Mapping) else "", city_v, addr_val)
        bldg_nm = _text(row.get("estateName"))
        bldg_id = _text(row.get("estateId"))
        key = (addr_val, bldg_nm)
        if key in seen_office_keys:
            office_dedup_removed += 1
            continue
        seen_office_keys.add(key)

        settle_raw = _text(row.get("officeSettleType"), "未标注")
        settle_cls = "实际办公入驻" if ("办公" in settle_raw) else ("工商注册挂靠" if "注册" in settle_raw else settle_raw)
        src_raw = _text(row.get("officeSourceType"), "其他").lower()
        src_cn = _SOURCE_CN.get(src_raw, _text(row.get("officeSourceType"), "其他"))
        is_rec = ("招聘" in src_cn) or (src_raw == "recruiting")

        settle_counter[settle_cls] += 1
        source_counter[src_cn] += 1
        if prov_s:
            det_by_prov[prov_s] += 1
            if is_rec:
                rec_by_prov[prov_s] += 1
        if bldg_id != "-":
            explicit_building_ids.add(bldg_id)

        entry = {
            "index": len(office_ledger) + 1,
            "province": prov_s or "未归类",
            "city": city_v,
            "district": dist_v,
            "address": addr_val,
            "building_name": bldg_nm,
            "building_id": bldg_id,
            "settle_class": settle_cls,
            "source_type": src_cn,
            "is_recruiting_lead": is_rec,
        }
        office_ledger.append(entry)
        if is_rec:
            recruiting_leads.append(entry)

    # 4. Outward Investment Regional Subsidiary Cross-Check (filter inactive/cancelled!)
    inv_rows_raw = _extract_rows(invest_raw)
    inv_upstream_total = _int_val(invest_raw.get("total") if isinstance(invest_raw, Mapping) else 0) or len(inv_rows_raw)
    seen_subs: Set[str] = set()
    active_subs: List[Dict[str, Any]] = []
    inactive_subs_filtered = 0
    shell_subs_count = 0
    sub_by_prov: Counter[str] = Counter()
    wholly_sub_by_prov: Counter[str] = Counter()
    sub_by_city: Counter[str] = Counter()
    sub_names_by_prov: Dict[str, List[str]] = {}

    for row in inv_rows_raw:
        nm = _text(row.get("name") or row.get("entName") or row.get("investEnterprise"), "")
        if not nm or nm == "-" or nm == enterprise or nm in seen_subs:
            continue
        seen_subs.add(nm)
        status = _text(row.get("operStatus") or row.get("status"), "存续")
        if _INACTIVE_RE.search(status):
            inactive_subs_filtered += 1
            continue
        raw_ratio = row.get("ratio") if row.get("ratio") is not None else (row.get("fundedRatio") or row.get("subRate"))
        ratio_disp, ratio_pct = _format_source_ratio_exact(raw_ratio)
        cap_disp, cap_wan = _format_capital(row.get("regCapital") or row.get("subscriptionAmount"))
        addr_obj = row.get("addressValue") if isinstance(row.get("addressValue"), Mapping) else {}
        addr_str = _text(addr_obj if addr_obj else row.get("address"))
        sub_city = _text(addr_obj.get("city") if isinstance(addr_obj, Mapping) else "", "-")
        sub_prov = resolve_province_short(addr_obj.get("province") if isinstance(addr_obj, Mapping) else "", sub_city, addr_str)
        found_dt = _text(row.get("foundTime") or row.get("establishTime"))[:10]
        is_shell = bool(_SHELL_RE.search(nm))
        if is_shell:
            shell_subs_count += 1
        if ratio_pct is not None and ratio_pct >= 99.9:
            rel_tier = "全资投资/控股壳" if is_shell else "全资运营子公司"
            is_wholly = True
        elif ratio_pct is not None and ratio_pct >= 50.0:
            rel_tier = "控股子公司"
            is_wholly = False
        else:
            rel_tier = "参股关联实体"
            is_wholly = False

        if sub_prov:
            sub_by_prov[sub_prov] += 1
            if is_wholly and not is_shell:
                wholly_sub_by_prov[sub_prov] += 1
            lst = sub_names_by_prov.setdefault(sub_prov, [])
            if len(lst) < 4:
                lst.append(nm)
        if sub_city and sub_city != "-":
            sub_by_city[sub_city] += 1

        active_subs.append({
            "name": nm,
            "ratio_display": ratio_disp,
            "ratio_pct": ratio_pct,
            "relation_tier": rel_tier,
            "is_shell": is_shell,
            "status": status,
            "found_date": found_dt,
            "reg_capital": cap_disp,
            "cap_wan": cap_wan,
            "province": sub_prov or "未归类",
            "city": sub_city,
            "address": addr_str,
            "legal_rep": _text(row.get("legalRepresentative")),
        })
    active_subs.sort(key=lambda x: (0 if x["relation_tier"] == "全资运营子公司" else (1 if x["relation_tier"] == "控股子公司" else 2), -x["cap_wan"], x["name"]))

    # 5. Multi-Page Regional Bidding Commercial Win Correlation
    bid_rows_raw = _extract_rows(bidding_raw)
    bid_upstream_total = _int_val(bidding_raw.get("total") if isinstance(bidding_raw, Mapping) else 0) or len(bid_rows_raw)
    seen_bids: Set[str] = set()
    bid_dedup_removed = 0
    bidding_ledger: List[Dict[str, Any]] = []
    bid_total_by_prov: Counter[str] = Counter()
    bid_win_by_prov: Counter[str] = Counter()
    bid_amt_by_prov: Dict[str, float] = Counter()
    bid_by_city: Counter[str] = Counter()
    bid_by_year: Counter[str] = Counter()
    win_rows_total = 0
    disclosed_amt_total_wan = 0.0
    disclosed_amt_count = 0

    for row in bid_rows_raw:
        bid_id = _text(row.get("biddingId"), "")
        title = _text(row.get("title") or row.get("biddingAnncTitle"))
        pdate = _text(row.get("publishDate") or row.get("biddingPublishTime"))[:10]
        dedup_k = bid_id if (bid_id and bid_id != "-") else f"{pdate}|{title}"
        if dedup_k in seen_bids:
            bid_dedup_removed += 1
            continue
        seen_bids.add(dedup_k)

        role = _text(row.get("role"), "-")
        itype = _text(row.get("infoType") or row.get("biddingInfoType"), "-")
        is_win = role in ("中标", "候选") or any(k in itype for k in ("中标", "成交", "结果", "候选"))
        reg_obj = row.get("projectRegion") if isinstance(row.get("projectRegion"), Mapping) else {}
        b_city = _text(reg_obj.get("city") if isinstance(reg_obj, Mapping) else "", "-")
        b_prov = resolve_province_short(reg_obj.get("province") if isinstance(reg_obj, Mapping) else "", b_city, title)
        amt_wan = _float_wan(row.get("projectAmount") or row.get("biddingWinningVolume"))
        buyers_raw = row.get("purchasingBidderList") or row.get("biddingPurchasingInfoList") or []
        buyers = [
            _text(b.get("name") if isinstance(b, Mapping) else b, "")
            for b in (buyers_raw if isinstance(buyers_raw, list) else [])
        ]
        buyers = [b for b in buyers if b and b != "-"]
        subjs = [str(s).strip() for s in (row.get("subjectMatterList") or []) if str(s or "").strip()]

        if is_win:
            win_rows_total += 1
        if amt_wan is not None and amt_wan > 0:
            disclosed_amt_total_wan += amt_wan
            disclosed_amt_count += 1
        if len(pdate) >= 4 and pdate[:4].isdigit():
            bid_by_year[pdate[:4]] += 1
        if b_prov:
            bid_total_by_prov[b_prov] += 1
            if is_win:
                bid_win_by_prov[b_prov] += 1
            if amt_wan is not None and amt_wan > 0:
                bid_amt_by_prov[b_prov] += amt_wan
        if b_city and b_city != "-":
            bid_by_city[b_city] += 1

        bidding_ledger.append({
            "publish_date": pdate,
            "role": role,
            "info_type": itype,
            "is_win": is_win,
            "province": b_prov or "未披露",
            "city": b_city,
            "title": title,
            "buyer": "、".join(buyers[:2]) or "-",
            "amount_wan": round(amt_wan, 2) if amt_wan else None,
            "amount_display": _fmt_wan(amt_wan),
            "subject": "、".join(subjs[:3]) or "-",
        })
    bidding_ledger.sort(key=lambda r: (r["publish_date"], r["amount_wan"] or 0.0), reverse=True)

    # 6. Cross-Province 3-Track Spatial-Commercial Synergy Matrix
    all_provs: Set[str] = (
        set(off_prov_shorts)
        | set(stats_by_prov.keys())
        | set(det_by_prov.keys())
        | set(sub_by_prov.keys())
        | set(bid_total_by_prov.keys())
    )
    tier_order = {
        "网点、子公司及中标": 0,
        "办公及中标记录": 1,
        "有网点或子公司": 2,
        "其他办公或标讯记录": 3,
    }
    province_matrix: List[Dict[str, Any]] = []
    tier_counts: Counter[str] = Counter()
    for ps in all_provs:
        if not ps or ps == "未归类":
            continue
        is_off = ps in off_prov_shorts
        off_c_list = off_cities_by_prov.get(ps) or []
        st_cnt = int(stats_by_prov.get(ps) or 0)
        st_cities = sorted(stats_cities_by_prov.get(ps) or [], key=lambda kv: (-kv[1], kv[0]))
        det_cnt = int(det_by_prov.get(ps) or 0)
        rec_cnt = int(rec_by_prov.get(ps) or 0)
        sub_cnt = int(sub_by_prov.get(ps) or 0)
        wh_cnt = int(wholly_sub_by_prov.get(ps) or 0)
        b_tot = int(bid_total_by_prov.get(ps) or 0)
        b_win = int(bid_win_by_prov.get(ps) or 0)
        b_amt = float(bid_amt_by_prov.get(ps) or 0.0)

        if st_cnt > 0 and sub_cnt > 0 and b_win > 0:
            tier = "网点、子公司及中标"
        elif (st_cnt > 0 or is_off) and b_win > 0 and sub_cnt == 0:
            tier = "办公及中标记录"
        elif st_cnt > 0 or sub_cnt > 0:
            tier = "有网点或子公司"
        else:
            tier = "其他办公或标讯记录"
        tier_counts[tier] += 1

        city_preview = "、".join(f"{c}({n})" for c, n in st_cities[:4])
        if not city_preview and off_c_list:
            city_preview = "、".join(off_c_list[:4])
        if len(st_cities) > 4:
            city_preview += f" 等{len(st_cities)}城"
        elif not st_cities and len(off_c_list) > 4:
            city_preview += f" 等{len(off_c_list)}城"

        province_matrix.append({
            "province": ps,
            "province_full": _PROVINCE_SHORT_TO_FULL.get(ps, ps),
            "synergy_tier": tier,
            "offsite_active": is_off,
            "offsite_cities_count": len(off_c_list),
            "office_stats_count": st_cnt,
            "office_detail_sample": det_cnt,
            "recruiting_leads_count": rec_cnt,
            "active_sub_count": sub_cnt,
            "wholly_sub_count": wh_cnt,
            "top_subsidiaries": "、".join(sub_names_by_prov.get(ps, [])[:2]) or "-",
            "bidding_total": b_tot,
            "bidding_wins": b_win,
            "bidding_amount_display": _fmt_wan(b_amt),
            "top_cities_display": city_preview or "-",
        })
    province_matrix.sort(
        key=lambda r: (
            tier_order.get(r["synergy_tier"], 9),
            -(r["office_stats_count"] + r["active_sub_count"] * 3 + r["bidding_wins"]),
            -r["offsite_cities_count"],
            r["province"],
        )
    )

    # City leaderboard (94 stats cities + net-extra offsite cities)
    city_leaderboard: List[Dict[str, Any]] = []
    off_city_norm_set = {c.rstrip("市") for c in raw_off_cities}
    seen_lb_cities: Set[str] = set()
    for cname, cnt in sorted(city_stats_map.items(), key=lambda kv: (-kv[1], kv[0])):
        ps = city_to_province_short(cname)
        in_off = cname.rstrip("市") in off_city_norm_set
        seen_lb_cities.add(cname.rstrip("市"))
        city_leaderboard.append({
            "city": cname,
            "province": ps or "未归类",
            "office_count": cnt,
            "is_offsite_active": in_off,
            "active_sub_count": int(sub_by_city.get(cname) or sub_by_city.get(cname.rstrip("市")) or 0),
            "bidding_count": int(bid_by_city.get(cname) or 0),
            "city_tag": "固定网点+异地活跃" if in_off else "固定在册网点",
        })
    for cname in sorted(net_offsite_only_cities):
        if cname.rstrip("市") in seen_lb_cities:
            continue
        ps = city_to_province_short(cname)
        city_leaderboard.append({
            "city": cname,
            "province": ps or "未归类",
            "office_count": 0,
            "is_offsite_active": True,
            "active_sub_count": int(sub_by_city.get(cname) or 0),
            "bidding_count": int(bid_by_city.get(cname) or 0),
            "city_tag": "纯异地活跃新增城",
        })

    # 7. Dual-Track Risk Time Split (Current / 12m vs Historical / >12m)
    risk_dual = analyze_risk_bundle_dual(litigation_profile=litigation_raw if isinstance(litigation_raw, Mapping) else None)

    # 8. Honest Relocation Empirical Boundary Check
    relocation_empty = _is_empty_relocation(relocation_raw)

    # 9. 4 Crisp Offline ECharts Charts
    top15_cities = [r for r in city_leaderboard if r["office_count"] > 0][:15]
    chart_top_cities = {
        "type": "bar",
        "orient": "h",
        "names": [r["city"].rstrip("市") for r in top15_cities][::-1],
        "values": [int(r["office_count"]) for r in top15_cities][::-1],
    }

    top12_provs = sorted(
        province_matrix,
        key=lambda r: (-(r["office_stats_count"] + r["bidding_wins"] + r["active_sub_count"]), r["province"]),
    )[:12]
    chart_prov_synergy = {
        "type": "bar",
        "names": [r["province"] for r in top12_provs],
        "series": [
            {"name": "全量在册办公网点", "data": [int(r["office_stats_count"]) for r in top12_provs]},
            {"name": "近期标讯中标/候选", "data": [int(r["bidding_wins"]) for r in top12_provs]},
            {"name": "在营对外投资子公司", "data": [int(r["active_sub_count"]) for r in top12_provs]},
        ],
    }

    tier_pie_data = [
        {"name": k, "value": int(tier_counts[k])}
        for k in ("网点、子公司及中标", "办公及中标记录", "有网点或子公司", "其他办公或标讯记录")
        if tier_counts.get(k, 0) > 0
    ]
    chart_synergy_donut = {
        "type": "pie",
        "donut": True,
        "data": tier_pie_data or [{"name": "常规覆盖省份", "value": max(1, len(province_matrix))}],
    }

    # Chart 4: Current vs Historical Risk Dual-Track Comparison (or yearly bidding trend fallback if 0 litigation)
    r_dims = risk_dual.get("dimensions") or {}
    r_cur_ca = sum(int(x.get("count") or 0) for x in (risk_dual.get("current_items") or []) if "法院公告" in str(x.get("category") or ""))
    r_hist_ca = sum(int(x.get("count") or 0) for x in (risk_dual.get("historical_items") or []) if "法院公告" in str(x.get("category") or ""))
    risk_dim_cats: List[str] = []
    risk_dim_cur: List[int] = []
    risk_dim_hist: List[int] = []
    for dk, lbl in (("enforcement", "被执行人"), ("judgments", "裁判文书(样本)"), ("court_hearings", "开庭公告(样本)")):
        if dk in r_dims:
            risk_dim_cats.append(lbl)
            risk_dim_cur.append(int(r_dims[dk].get("current") or 0))
            risk_dim_hist.append(int(r_dims[dk].get("historical") or 0))
    if r_cur_ca or r_hist_ca:
        risk_dim_cats.append("法院公告(样本)")
        risk_dim_cur.append(r_cur_ca)
        risk_dim_hist.append(r_hist_ca)

    if risk_dim_cats and (sum(risk_dim_cur) + sum(risk_dim_hist)) > 0:
        chart4_title = "近期及历史司法记录"
        chart4_sub = f"日期分界：{risk_dual.get('cutoff_date', '-')}"
        chart4_spec: Dict[str, Any] = {
            "type": "bar",
            "names": risk_dim_cats,
            "series": [
                {"name": "当前存续 / 近12个月", "data": risk_dim_cur},
                {"name": "历史已结 / 12个月前", "data": risk_dim_hist},
            ],
        }
    else:
        yr_sorted = sorted(bid_by_year.keys())[-7:] or ["2022", "2023", "2024", "2025", "2026"]
        chart4_title = "商业标讯样本年度分布走势"
        chart4_sub = "基于多页标讯样本按发布年份统计"
        chart4_spec = {
            "type": "line",
            "x": yr_sorted,
            "series": [{"name": "公开标讯样本数", "data": [int(bid_by_year.get(y, 0)) for y in yr_sorted]}],
            "area": True,
        }

    # 10. Top KPIs & CR3 Concentration
    top3_sum = sum(r["office_count"] for r in top15_cities[:3])
    cr3_city_pct = round(top3_sum / total_office_stats * 100.0, 1) if total_office_stats > 0 else 0.0
    top3_city_names = "、".join(f"{r['city']}({r['office_count']})" for r in top15_cities[:3]) or "-"
    tri_track_provs = [r for r in province_matrix if r["synergy_tier"] == "网点、子公司及中标"]
    dual_track_provs = [r for r in province_matrix if r["synergy_tier"] == "办公及中标记录"]

    # 11. Executive Highlights (4 institutional conclusion cards)
    exec_cards: List[Dict[str, str]] = [
        {
            "tone": "navy",
            "tag": "全国异地扩张广度",
            "title": f"覆盖 {len(off_prov_shorts)} 省 / {len(raw_off_cities)} 城 / {len(raw_off_districts)} 区县",
            "body": (
                f"「{enterprise}」呈现「{layout_pattern}」：官方异地办公活跃覆盖 {len(off_prov_shorts)} 个省级行政区、"
                f"{len(raw_off_cities)} 座城市与 {len(raw_off_districts)} 个区县；全国在册固定办公网点覆盖 {stats_city_count} 城共 {total_office_stats} 处"
                f"（前三城 {top3_city_names}，CR3 约 {cr3_city_pct:.1f}%），另有 {len(net_offsite_only_cities)} 座纯异地活跃新增城市（如 {'、'.join(net_offsite_only_cities[:5]) or '-'}）。"
            ),
        },
        {
            "tone": "ok",
            "tag": "办公网点、子公司与中标分布",
            "title": f"{len(tri_track_provs)} 省同时有网点、在营子公司和中标记录",
            "body": (
                f"交叉核验在营对外投资子公司 {len(active_subs)} 家（已剔除注销主体 {inactive_subs_filtered} 家）与多页标讯 {len(bidding_ledger)} 条（中标/候选 {win_rows_total} 条）："
                f"「{'、'.join(r['province'] for r in tri_track_provs[:6]) or '-'}」等 {len(tri_track_provs)} 省兼具办公网点、在营子公司与中标或中标候选记录；"
                f"另有 {len(dual_track_provs)} 个省份有办公及中标记录，未发现当地在营子公司。"
            ),
        },
        {
            "tone": "accent",
            "tag": "办公地址来源",
            "title": f"多页明细实驻率约 {round(settle_counter.get('实际办公入驻', 0) / max(1, len(office_ledger)) * 100, 1):.1f}% · 捕获 {len(recruiting_leads)} 处招聘披露的办公地址",
            "body": (
                f"多页穿透 {len(office_ledger)}/{det_upstream_total} 条办公明细：实际办公入驻 {settle_counter.get('实际办公入驻', 0)} 处、"
                f"关联明确商办楼宇 {len(explicit_building_ids)} 栋，其中 {len(recruiting_leads)} 处来自招聘信息，需核实实际启用情况。"
                f"注册地核验：{reg_activity_note}。"
            ),
        },
    ]
    cur_r_cnt = int(risk_dual.get("current_count") or 0)
    hist_r_cnt = int(risk_dual.get("historical_count") or 0)
    enf_dim = r_dims.get("enforcement") or {}
    enf_cur = int(enf_dim.get("current") or 0)
    enf_hist = int(enf_dim.get("historical") or 0)
    r_tone = "warn" if any(x.get("severity") == "high" for x in (risk_dual.get("current_items") or [])) else "ok"
    exec_cards.append({
        "tone": r_tone,
        "tag": "近期及历史司法记录",
        "title": f"当前及近12个月涉及 {cur_r_cnt} 类事项，历史记录涉及 {hist_r_cnt} 类事项",
        "body": (
            f"日期分界为 {risk_dual.get('cutoff_date', '-')}。{risk_dual.get('verdict', '已核查的公开资料中未发现相关记录')}。"
            + (
                f"被执行人记录共 {enf_dim.get('total', 0)} 条，其中近12月新增 {enf_cur} 条"
                + (f"（最新 {enf_dim.get('latest_current')}）" if enf_dim.get("latest_current") else "")
                + f"，更早的记录 {enf_hist} 条（最新 {enf_dim.get('latest_historical') or '-'}），可进一步核实近期案件的办理进展。"
                if enf_dim
                else "各类司法记录见本报告明细。"
            )
        ),
    })

    # 12. Data Hygiene Findings & Actions
    raw_total_count = len(det_rows_raw) + len(inv_rows_raw) + len(bid_rows_raw)
    clean_total_count = len(office_ledger) + len(active_subs) + len(bidding_ledger)
    dedup_total_count = office_dedup_removed + bid_dedup_removed
    findings_actions: List[Dict[str, str]] = [
        {
            "问题类型": "对外投资注销主体过滤与壳主体标注",
            "发现情况": f"在对外投资 {len(inv_rows_raw)}/{inv_upstream_total} 家记录中检出 {inactive_subs_filtered} 家已注销/吊销主体，以及 {shell_subs_count} 家投资/控股类壳主体。",
            "处理方式": f"已自动过滤 {inactive_subs_filtered} 家非存续主体不计入区域实体落地统计，保留 {len(active_subs)} 家存续在营实体并按全资运营/控股/参股分层标注。",
        },
        {
            "问题类型": "跨数据源省市名称归一化与多页去重",
            "发现情况": f"异地办公({len(raw_off_cities)}城)、全国网点统计({stats_city_count}城)、多页办公明细({len(det_rows_raw)}条)与标讯({len(bid_rows_raw)}条)存在省市简称/全称混用，且检出重复记录 {dedup_total_count} 条。",
            "处理方式": "已建立覆盖全国地级市的规范省市映射字典完成五维口径精准对齐，并自动去重归并确保省级办公及中标记录无错配。",
        },
        {
            "问题类型": "涉诉记录日期与状态",
            "发现情况": f"公开资料中，当前存续或近 12 个月新增的事项有 {cur_r_cnt} 类，历史记录有 {hist_r_cnt} 类。",
            "处理方式": f"以 {risk_dual.get('cutoff_date', '-')} 为日期分界，结合事项状态分别列示。",
        },
    ]
    data_hygiene = {
        "raw_records": raw_total_count,
        "clean_records": clean_total_count,
        "dedup_removed": dedup_total_count,
        "anomaly_count": inactive_subs_filtered + shell_subs_count,
        "findings_and_actions": findings_actions,
        "summary_text": (
            f"共核查办公明细、对外投资与标讯原始记录 {raw_total_count} 条（清洗有效 {clean_total_count} 条，去重 {dedup_total_count} 条），"
            f"自动过滤 {inactive_subs_filtered} 家已注销对外投资主体，统一省市名称，并按日期和状态列示司法记录。"
        ),
    }

    # 13. Formal 3-Part Caliber (Honest Empty Relocation Boundary Included!)
    attn_points = [
        "公开性边界：异地办公活跃省市、办公网点统计、对外投资及招投标记录均来自公开可查数据，未公开内部研发基地、涉密场所或非公开议标项目不在覆盖范围内。",
        (
            "潜在迁址预测边界：上游公开潜在迁址预测维度当前返回为空（未检出官方迁址预警记录），本报告严格遵循客观披露原则，省略空迁址卡片与空明细表，不作无依据推定。"
            if relocation_empty
            else "迁址与扩张线索边界：潜在迁址与招聘先导地址均属公开前瞻线索，实际搬迁或扩编进展需结合现场走访核实。"
        ),
        f"多页样本与全量统计分层：异地办公（{len(off_prov_shorts)}省/{len(raw_off_cities)}城）与全国办公城市统计（{stats_city_count}城/{total_office_stats}处）为全量统计口径；办公地址明细（{len(office_ledger)}/{det_upstream_total}条）与标讯记录（{len(bidding_ledger)}/{bid_upstream_total}条）为多页采集样本，阅读时请按「全量看广度、样本看结构」对照使用。",
        "数值与风险时效口径：对外投资持股比例严格保留原始披露精度；分列当前存续及近12个月新增记录与12个月前的历史记录。",
    ]
    caliber_formal = {
        "data_scope": (
            f"分析对象为「{enterprise}」；覆盖全国异地办公活跃地图（{len(off_prov_shorts)} 省 / {len(raw_off_cities)} 城 / {len(raw_off_districts)} 区县）、"
            f"全国办公城市全量统计（{stats_city_count} 城 / {total_office_stats} 处）、多页办公地址明细（{len(office_ledger)}/{det_upstream_total} 条）、"
            f"对外投资区域实体（在营 {len(active_subs)} 家，扫描 {len(inv_rows_raw)}/{inv_upstream_total} 条）、多页区域标讯（{len(bidding_ledger)}/{bid_upstream_total} 条）"
            f"及当前存续、近 12 个月新增及历史司法记录。"
        ),
        "reference_basis": "公开企业异地办公识别模型、全国商业办公地址统计与多页明细、工商对外投资登记、公开招投标中标公告及司法涉诉时效分层记录。",
        "attention_points": attn_points,
        "attention_text": " ".join(f"{i}. {pt}" for i, pt in enumerate(attn_points, start=1)),
    }

    kpis = {
        "active_province_count": len(off_prov_shorts),
        "active_city_count": len(raw_off_cities),
        "active_district_count": len(raw_off_districts),
        "stats_city_count": stats_city_count,
        "stats_total_offices": total_office_stats,
        "net_offsite_only_cities_count": len(net_offsite_only_cities),
        "detail_sample_count": len(office_ledger),
        "detail_upstream_total": det_upstream_total,
        "actual_office_count": int(settle_counter.get("实际办公入驻", 0)),
        "recruiting_leads_count": len(recruiting_leads),
        "explicit_building_count": len(explicit_building_ids),
        "active_subsidiary_count": len(active_subs),
        "wholly_operating_count": sum(1 for x in active_subs if x["relation_tier"] == "全资运营子公司"),
        "inactive_subsidiary_filtered": inactive_subs_filtered,
        "bidding_sample_count": len(bidding_ledger),
        "bidding_upstream_total": bid_upstream_total,
        "bidding_win_count": win_rows_total,
        "bidding_disclosed_amount": _fmt_wan(disclosed_amt_total_wan),
        "tri_track_province_count": len(tri_track_provs),
        "cr3_city_pct": cr3_city_pct,
        "top3_cities_display": top3_city_names,
        "risk_current_count": cur_r_cnt,
        "risk_historical_count": hist_r_cnt,
        "relocation_empty": relocation_empty,
    }

    return {
        "scenario_mode": "footprint",
        "enterprise": enterprise,
        "profile": prof,
        "offsite_footprint": {
            "active_provinces": off_prov_shorts,
            "active_provinces_full": [_PROVINCE_SHORT_TO_FULL.get(p, p) for p in off_prov_shorts],
            "active_cities": raw_off_cities,
            "active_districts": raw_off_districts,
            "net_offsite_only_cities": net_offsite_only_cities,
            "is_nationwide_layout": is_nationwide,
            "is_production_integration": is_prod_int,
            "is_production_separation": is_prod_sep,
            "reg_address": reg_address,
            "reg_province": reg_prov,
            "reg_city": reg_city,
            "reg_activity_note": reg_activity_note,
            "layout_pattern": layout_pattern,
        },
        "relocation_status": "empty" if relocation_empty else "populated",
        "kpis": kpis,
        "province_matrix": province_matrix,
        "city_leaderboard": city_leaderboard,
        "office_ledger": office_ledger,
        "recruiting_leads": recruiting_leads,
        "subsidiary_ledger": active_subs,
        "bidding_ledger": bidding_ledger[:200],
        "risk_dual_track": risk_dual,
        "executive_highlights": exec_cards,
        "charts": {
            "top_cities_bar": chart_top_cities,
            "province_synergy_bar": chart_prov_synergy,
            "synergy_tier_donut": chart_synergy_donut,
            "chart4": {
                "title": chart4_title,
                "subtitle": chart4_sub,
                "spec": chart4_spec,
            },
        },
        "data_hygiene": data_hygiene,
        "caliber_formal": caliber_formal,
        "pagination": pag,
        "dry_run": dry_run,
    }


def build_footprint_dry_run_payload(enterprise: str) -> Dict[str, Any]:
    """Deterministic offline dry-run payload for `--mode footprint`."""
    ent = enterprise.strip() or "示例科技集团有限公司"
    offsite_sample = {
        "activeProvince": ["广东省", "北京市", "上海市", "浙江省", "江苏省", "四川省", "陕西省", "湖北省", "山东省", "福建省"],
        "activeCity": ["深圳市", "广州市", "东莞市", "北京市", "上海市", "杭州市", "南京市", "苏州市", "成都市", "西安市", "武汉市", "济南市", "厦门市", "合肥市"],
        "activeDistrict": ["南山区", "龙岗区", "海淀区", "浦东新区", "滨江区", "建邺区", "高新区", "洪山区", "天河区", "思明区"],
        "isNationwideLayout": 1,
        "isProductionIntegration": 1,
        "isProductionSeparation": 0,
        "address": {"province": "广东省", "city": "深圳市", "district": "龙岗区", "value": "广东省深圳市龙岗区坂田基地（样例）"},
        "regAddressProvinceNotActive": 0,
        "regAddressCityNotActive": 0,
        "regAddressDistrictNotActive": 0,
    }
    stats_sample = {
        "cityCount": 11,
        "officeCityStats": [
            {"city": "深圳市", "count": 12}, {"city": "北京市", "count": 9}, {"city": "上海市", "count": 8},
            {"city": "杭州市", "count": 6}, {"city": "南京市", "count": 5}, {"city": "成都市", "count": 5},
            {"city": "西安市", "count": 4}, {"city": "武汉市", "count": 4}, {"city": "广州市", "count": 4},
            {"city": "苏州市", "count": 3}, {"city": "东莞市", "count": 3},
        ],
    }
    details_sample = {
        "total": 63,
        "resultList": [
            {"estateId": "DRY-001", "estateName": "深圳湾科技生态园", "officeAddress": {"province": "广东省", "city": "深圳市", "district": "南山区", "value": "广东省深圳市南山区高新南九道（样例）"}, "officeSettleType": "办公地址入驻", "officeSourceType": "office"},
            {"estateId": "DRY-002", "estateName": "中关村环保科技示范园", "officeAddress": {"province": "北京市", "city": "北京市", "district": "海淀区", "value": "北京市海淀区地锦路（样例）"}, "officeSettleType": "办公地址入驻", "officeSourceType": "recruiting"},
            {"estateId": "DRY-003", "estateName": "张江人工智能岛", "officeAddress": {"province": "上海市", "city": "上海市", "district": "浦东新区", "value": "上海市浦东新区金海路（样例）"}, "officeSettleType": "办公地址入驻", "officeSourceType": "recruiting"},
            {"estateId": "DRY-004", "estateName": "杭州滨江研发基地", "officeAddress": {"province": "浙江省", "city": "杭州市", "district": "滨江区", "value": "浙江省杭州市滨江区六和路（样例）"}, "officeSettleType": "办公地址入驻", "officeSourceType": "office"},
            {"estateId": "DRY-005", "estateName": "西安软件园", "officeAddress": {"province": "陕西省", "city": "西安市", "district": "雁塔区", "value": "陕西省西安市高新区科技二路（样例）"}, "officeSettleType": "办公地址入驻", "officeSourceType": "recruiting"},
        ],
    }
    invest_sample = {
        "total": 6,
        "resultList": [
            {"name": "示例北京数字技术有限公司", "ratio": 1.0, "operStatus": "营业 > 存续", "foundTime": "2012-03-08", "regCapital": {"coinType": "人民币", "value": 200000000.0}, "addressValue": {"province": "北京", "city": "北京市", "district": "海淀区", "value": "北京市海淀区地锦路1号（样例）"}, "legalRepresentative": "张明"},
            {"name": "示例上海研发中心有限公司", "ratio": 1.0, "operStatus": "营业 > 存续", "foundTime": "2015-06-12", "regCapital": {"coinType": "人民币", "value": 150000000.0}, "addressValue": {"province": "上海", "city": "上海市", "district": "浦东新区", "value": "上海市浦东新区金海路188号（样例）"}, "legalRepresentative": "李华"},
            {"name": "示例杭州云智科技有限公司", "ratio": 1.0, "operStatus": "营业 > 存续", "foundTime": "2018-11-20", "regCapital": {"coinType": "人民币", "value": 80000000.0}, "addressValue": {"province": "浙江省", "city": "杭州市", "district": "滨江区", "value": "浙江省杭州市滨江区六和路310号（样例）"}, "legalRepresentative": "王峰"},
            {"name": "示例华南旧贸易有限公司", "ratio": 1.0, "operStatus": "注销 > 注销", "foundTime": "2008-05-01", "regCapital": {"coinType": "人民币", "value": 10000000.0}, "addressValue": {"province": "广东省", "city": "深圳市", "district": "福田区", "value": "深圳市福田区（样例注销）"}, "legalRepresentative": "陈刚"},
        ],
    }
    bidding_sample = {
        "total": 120,
        "resultList": [
            {"biddingId": "BD-1", "publishDate": "2026-08-18", "role": "中标", "infoType": "中标公告", "projectRegion": {"province": "广东省", "city": "深圳市"}, "title": "华南智能算力底座集成采购项目（样例）", "projectAmount": 1280.0, "purchasingBidderList": [{"name": "示例华南数据集团"}], "subjectMatterList": ["算力服务器", "云平台"]},
            {"biddingId": "BD-2", "publishDate": "2026-06-12", "role": "中标", "infoType": "中标公告", "projectRegion": {"province": "北京", "city": "北京市"}, "title": "某大型金融机构核心网络升级中标公告（样例）", "projectAmount": 650.0, "purchasingBidderList": [{"name": "示例国有商业银行"}], "subjectMatterList": ["核心交换机", "网络安全"]},
            {"biddingId": "BD-3", "publishDate": "2025-11-03", "role": "中标", "infoType": "中标公告", "projectRegion": {"province": "浙江省", "city": "杭州市"}, "title": "浙江省政务云二期扩容项目中标公示（样例）", "projectAmount": 420.0, "purchasingBidderList": [{"name": "示例浙江政务大数据中心"}], "subjectMatterList": ["政务云"]},
            {"biddingId": "BD-4", "publishDate": "2025-07-15", "role": "候选", "infoType": "中标候选人公示", "projectRegion": {"province": "陕西省", "city": "西安市"}, "title": "西北能源智慧园区通信专网项目（样例）", "projectAmount": 280.0, "purchasingBidderList": [{"name": "示例西北能源集团"}], "subjectMatterList": ["专网通信"]},
        ],
    }
    litigation_sample = {
        "edTotal": 0,
        "limitedTotal": 0,
        "enforcementTotal": 4,
        "enforcementList": [
            {"efCaseCreateTime": "2026-07-10", "efCaseNumberDetail": "(2026)粤03执102号"},
            {"efCaseCreateTime": "2024-03-15", "efCaseNumberDetail": "(2024)京01执881号"},
            {"efCaseCreateTime": "2023-09-20", "efCaseNumberDetail": "(2023)沪01执512号"},
            {"efCaseCreateTime": "2022-05-11", "efCaseNumberDetail": "(2022)浙01执304号"},
        ],
        "jdTotal": 18,
        "jdList": [
            {"jdPublishDate": "2026-09-01", "jdCaseNumber": "(2026)粤03民初110号"},
            {"jdPublishDate": "2024-06-15", "jdCaseNumber": "(2024)粤03民终82号"},
        ],
        "caTotal": 12,
        "caList": [
            {"caPublishDate": "2026-10-12", "caType": "开庭传票"},
            {"caPublishDate": "2024-04-20", "caType": "起诉状副本"},
        ],
        "caKaitingTotal": 15,
        "caKaitingList": [
            {"caRelatedCaseNumber": "(2026)粤03民初110号"},
            {"caRelatedCaseNumber": "(2023)京01民初901号"},
        ],
    }
    model = build_footprint_expansion_model(
        enterprise=ent,
        profile={"name": ent, "reg_capital": 40000000000, "reg_capital_coin": "人民币", "found_time": "2000-09-15", "oper_status": "存续"},
        offsite_raw=offsite_sample,
        office_stats_raw=stats_sample,
        office_details_raw=details_sample,
        invest_raw=invest_sample,
        bidding_raw=bidding_sample,
        litigation_raw=litigation_sample,
        relocation_raw={"error": "查询数据为空"},
        pagination_info={
            "办公地址明细": {"fetched": 5, "total": 63, "pages_fetched": 1},
            "招投标记录": {"fetched": 4, "total": 120, "pages_fetched": 1},
        },
        dry_run=True,
    )
    return assemble_footprint_payload(model, dry_run=True)


def assemble_footprint_payload(model: Mapping[str, Any], *, dry_run: bool = False) -> Dict[str, Any]:
    """Wrap footprint_expansion model into standard V2 HandaaS data.json envelope."""
    ent = str(model.get("enterprise") or "目标企业")
    kpis = model.get("kpis") or {}
    cf = model.get("caliber_formal") or {}
    hyg = model.get("data_hygiene") or {}
    dual = model.get("risk_dual_track") or {}
    exec_hl = list(model.get("executive_highlights") or [])

    metrics = [
        {"label": "异地办公活跃省市", "value": f"{kpis.get('active_province_count', 0)} 省 / {kpis.get('active_city_count', 0)} 城", "hint": f"下沉覆盖 {kpis.get('active_district_count', 0)} 个区县"},
        {"label": "全国在册办公网点", "value": f"{kpis.get('stats_total_offices', 0)} 处（{kpis.get('stats_city_count', 0)} 城）", "hint": f"CR3 约 {kpis.get('cr3_city_pct', 0):.1f}% · 另增 {kpis.get('net_offsite_only_cities_count', 0)} 城纯异地活跃"},
        {"label": "有网点、子公司和中标记录的省份", "value": f"{kpis.get('tri_track_province_count', 0)} 省", "hint": "兼具固定办公网点、在营子公司实体与区域中标"},
        {"label": "在营对外投资子公司", "value": f"{kpis.get('active_subsidiary_count', 0)} 家", "hint": f"全资运营 {kpis.get('wholly_operating_count', 0)} 家 · 已过滤注销 {kpis.get('inactive_subsidiary_filtered', 0)} 家"},
        {"label": "多页标讯样本 / 中标候选", "value": f"{kpis.get('bidding_sample_count', 0)} / {kpis.get('bidding_win_count', 0)} 条", "hint": f"上游总量 {kpis.get('bidding_upstream_total', 0)} 条 · 披露额 {kpis.get('bidding_disclosed_amount', '-')}"},
        {"label": "司法风险时效分层", "value": f"近12月 {kpis.get('risk_current_count', 0)} 类 / 历史 {kpis.get('risk_historical_count', 0)} 类", "hint": str(dual.get("verdict") or "已核查的公开资料中未发现相关记录")},
    ]

    sections = [
        {"key": "footprint_expansion", "title": "全国异地办公与跨省扩张足迹总览", "kind": "summary"},
        {"key": "province_matrix", "title": "各省办公地点、子公司及中标", "kind": "table"},
        {"key": "city_leaderboard", "title": "全国办公城市密度与异地活跃新增城排行", "kind": "table"},
        {"key": "office_ledger", "title": "多页办公地址明细与招聘先导扩张点", "kind": "table"},
        {"key": "subsidiary_ledger", "title": "对外投资区域子公司落地核验", "kind": "table"},
        {"key": "bidding_ledger", "title": "区域商业招投标联动台账", "kind": "table"},
    ]
    core: Dict[str, Any] = {
        "sections": sections,
        "scenario_mode": "footprint",
        "footprint_expansion": dict(model),
        "province_matrix": list(model.get("province_matrix") or []),
        "city_leaderboard": list(model.get("city_leaderboard") or []),
        "office_ledger": list(model.get("office_ledger") or []),
        "subsidiary_ledger": list(model.get("subsidiary_ledger") or []),
        "bidding_ledger": list(model.get("bidding_ledger") or []),
    }
    populated = sum(1 for s in sections if core.get(s["key"]))
    qr = {
        "total_sections": len(sections),
        "populated_sections": populated,
        "empty_sections": len(sections) - populated,
        "coverage_pct": round(populated / max(1, len(sections)) * 100),
    }

    abstract = (
        f"本报告围绕「{ent}」开展全国异地办公与跨省扩张足迹分析："
        f"异地办公活跃覆盖 {kpis.get('active_province_count', 0)} 省 / {kpis.get('active_city_count', 0)} 城 / {kpis.get('active_district_count', 0)} 区县，"
        f"全国在册办公网点覆盖 {kpis.get('stats_city_count', 0)} 城共 {kpis.get('stats_total_offices', 0)} 处，"
        f"交叉核验在营对外投资实体 {kpis.get('active_subsidiary_count', 0)} 家与多页区域标讯 {kpis.get('bidding_sample_count', 0)} 条，"
        f"其中 {kpis.get('tri_track_province_count', 0)} 个省份同时有固定办公网点、在营子公司和中标或中标候选记录。司法记录按近12个月和历史分列。"
    )

    products = [
        {"name": "企业异地办公识别", "product_id": "6858d2f89ae50a5069dfe24c"},
        {"name": "企业办公地址统计", "product_id": "6786528b1677add9f934359d"},
        {"name": "企业办公地址详情", "product_id": "6786528b1677add9f934358f"},
        {"name": "企业对外投资信息", "product_id": "669e5ee54efb02e6f96c7c9c"},
        {"name": "企业招投标信息", "product_id": "66bf124bf134a4c21b4fc2fa"},
        {"name": "企业诉讼风险概况", "product_id": "66bb1aa834d3cd3e43928163"},
    ]

    return {
        "schema_version": "v2",
        "report_type": "building_footprint_analysis",
        "title": f"{ent} · 全国异地办公与跨省扩张足迹分析",
        "subject": {
            "enterprise": ent,
            "target_name": ent,
            "matchKeyword": ent,
            "keywordType": "name",
            "match_raw": ent,
            "resolved": True,
            "analysis_mode": "footprint",
            "mode_label": SCENARIO_META["footprint"]["label"],
        },
        "abstract": abstract,
        "summary": abstract,
        "executive_highlights": exec_hl,
        "executive_summary": [f"【{c['tag']}】{c['title']}：{c['body']}" for c in exec_hl],
        "metrics": metrics,
        "caliber": {
            "match_target": ent,
            "match_type": "按企业法定全称匹配全国异地办公、办公网点、对外投资、招投标与司法风险公开记录",
            "data_scope": cf.get("data_scope", ""),
            "reference_basis": cf.get("reference_basis", ""),
            "products": [p["name"] for p in products],
            "limit": cf.get("attention_text", ""),
        },
        "risk_dual_track": dual,
        "core_analysis": core,
        "representative_records": list(model.get("office_ledger") or [])[:20],
        "insights": [
            {"feature": c["title"], "evidence": c["tag"], "interpretation": c["body"]}
            for c in exec_hl
        ],
        "data_source": {
            "mcp_server": "building-mcp-server",
            "scenario_mode": "footprint",
            "products": products,
            "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "dry_run": dry_run,
            "tool_errors": [],
            "pagination": dict(model.get("pagination") or {}),
            "data_hygiene": hyg,
            "relocation_status": model.get("relocation_status", "empty"),
            "enabled_modules": {
                "analysis_mode": "footprint",
                "offsite_enabled": True,
                "affiliate_expand_enabled": True,
                "bidding_correlation_enabled": True,
                "risk_dual_track_enabled": True,
            },
            "quality_report": qr,
        },
    }
