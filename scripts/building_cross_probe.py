#!/usr/bin/env python3
"""Cross-MCP deep resident tenant risk & bidding probe for building-skill."""
from __future__ import annotations

import asyncio
import contextlib
import datetime
import json
import math
import os
import re
import threading
import time
import pathlib
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from mcp_server_wrapper import local_stdio_env


# 单 MCP 闭环配置：生产环境严格仅连接当前 Skill 专属 MCP 服务（building-mcp-server）；
# 仅在研发测试阶段显式设置 HANDAAS_ALLOW_EXPERIMENTAL_CROSS_MCP=1 时才允许跨源实验探查。
OWN_ENV_PREFIX = 'BUILDING'
OWN_SERVER_DIR = 'building-mcp-server'
SINGLE_MCP_ONLY = True
OWN_ALLOWED_TOOLS = frozenset(['building_bigdata_bidding_info', 'building_bigdata_building_basic_info', 'building_bigdata_building_electronic_fence', 'building_bigdata_building_query', 'building_bigdata_building_yearbook', 'building_bigdata_enterprise_invest_info', 'building_bigdata_fuzzy_search', 'building_bigdata_litigation_risk_profile', 'building_bigdata_office_address_details', 'building_bigdata_office_address_stats', 'building_bigdata_offsite_office', 'building_bigdata_potential_relocation', 'building_bigdata_resident_distribution_stats', 'building_bigdata_resident_enterprise_details', 'building_bigdata_resident_type_stats'])
PRUNED_TOOLS = frozenset(['enterprise_risk_insight_score'])

_SHELL_ENTITY_RE = re.compile(r"(?:投资|基金|合伙|私募|创投|创业投资|股权|资产管理|资本|控股|持股平台)")
_INACTIVE_STATUS_RE = re.compile(r"(?:注销|吊销|清算|迁出|停业)")


def _allow_experimental_cross_mcp() -> bool:
    return os.environ.get("HANDAAS_ALLOW_EXPERIMENTAL_CROSS_MCP", "").strip().lower() in ("1", "true", "yes")


def _is_placeholder(value: str) -> bool:
    t = (value or "").strip().lower()
    return not t or "your_" in t or "example" in t or t in {"todo", "xxx"}


def _find_repo_root() -> Optional[pathlib.Path]:
    env_root = os.environ.get("HANDAAS_MCP_SERVER_ROOT", "").strip()
    if env_root:
        p = pathlib.Path(env_root).expanduser()
        if p.exists():
            return p
    here = pathlib.Path(__file__).resolve()
    for parent in here.parents:
        cand = parent / "handaas-mcp-server"
        if cand.is_dir():
            return cand
    return None


def _get_own_connection() -> Optional[Dict[str, str]]:
    url = os.environ.get(f"{OWN_ENV_PREFIX}_MCP_URL", "").strip() or os.environ.get("HANDAAS_MCP_URL", "").strip()
    if url and not _is_placeholder(url):
        tok = os.environ.get(f"{OWN_ENV_PREFIX}_MCP_TOKEN", "").strip()
        return {"mode": "remote", "url": url, "token": tok}
    repo_root = _find_repo_root()
    if repo_root:
        spath = repo_root / OWN_SERVER_DIR / "server" / "mcp_server.py"
        if spath.is_file():
            return {"mode": "local", "server_path": str(spath)}
    return None


def _get_experimental_connection(domain: str) -> Optional[Dict[str, str]]:
    if not _allow_experimental_cross_mcp():
        return None
    raw_map = os.environ.get("HANDAAS_EXPERIMENTAL_CROSS_SERVERS", "").strip()
    if not raw_map:
        return None
    try:
        mapping = json.loads(raw_map)
    except Exception:
        return None
    cfg = mapping.get(domain) if isinstance(mapping, dict) else None
    if isinstance(cfg, dict):
        url = str(cfg.get("url") or "").strip()
        if url and not _is_placeholder(url):
            return {"mode": "remote", "url": url, "token": str(cfg.get("token") or "").strip()}
        sdir = str(cfg.get("server_dir") or "").strip()
        repo_root = _find_repo_root()
        if sdir and repo_root:
            spath = repo_root / sdir / "server" / "mcp_server.py"
            if spath.is_file():
                return {"mode": "local", "server_path": str(spath)}
    return None


def _get_connection(domain: str = "own") -> Optional[Dict[str, str]]:
    if domain in ("", "own", OWN_SERVER_DIR):
        return _get_own_connection()
    return _get_experimental_connection(domain)


def _resolve_wrapper_path() -> pathlib.Path:
    return pathlib.Path(__file__).resolve().parent / "mcp_server_wrapper.py"

def _sys_exec() -> str:
    py = os.environ.get("HANDAAS_MCP_PYTHON", "").strip()
    if py:
        return py
    repo_root = _find_repo_root()
    if repo_root:
        venv_py = repo_root / "mcp_env" / "bin" / "python"
        if venv_py.is_file():
            return str(venv_py)
    return sys.executable or "python3"


def _plain(obj: Any) -> Any:
    if hasattr(obj, "model_dump"):
        return _plain(obj.model_dump())
    if isinstance(obj, dict):
        return {k: _plain(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_plain(v) for v in obj]
    return obj


def _extract_result(res: Any) -> Any:
    raw = _plain(res)
    if isinstance(raw, dict):
        sc = raw.get("structuredContent")
        if sc is not None:
            return sc
        for blk in raw.get("content") or []:
            if isinstance(blk, dict) and isinstance(blk.get("text"), str):
                txt = blk["text"].strip()
                try:
                    return json.loads(txt)
                except Exception:
                    return {"text": txt}
    return raw


def _as_result(raw: Any) -> Any:
    if isinstance(raw, dict) and isinstance(raw.get("result"), (dict, list)):
        return raw["result"]
    return raw


def _is_err(res: Any) -> bool:
    return isinstance(res, dict) and "_error" in res


def _text(v: Any, limit: int = 0) -> str:
    if v in (None, "", [], {}):
        return ""
    s = " ".join(str(v).split())
    return s[:limit] if limit and len(s) > limit else s


def _int_val(v: Any) -> Optional[int]:
    if v in (None, "", "-", "—", []) or isinstance(v, bool):
        return None
    try:
        return int(float(str(v).replace(",", "").strip()))
    except (ValueError, TypeError):
        return None


def _pick_int(d: Mapping[str, Any], *keys: str) -> Optional[int]:
    for k in keys:
        if k in d and d[k] not in (None, ""):
            iv = _int_val(d[k])
            if iv is not None:
                return iv
    return None


def _first_list(raw: Any) -> List[Dict[str, Any]]:
    obj = _as_result(raw)
    if isinstance(obj, list):
        return [x for x in obj if isinstance(x, dict)]
    if isinstance(obj, dict):
        for k in ("resultList", "items", "list", "rows", "records", "data"):
            v = obj.get(k)
            if isinstance(v, list):
                return [x for x in v if isinstance(x, dict)]
    return []


def _total_of(raw: Any, fallback_len: int) -> int:
    obj = _as_result(raw)
    if isinstance(obj, dict):
        for k in ("total", "totalCount", "count"):
            iv = _int_val(obj.get(k))
            if iv is not None:
                return iv
    return fallback_len


DEFAULT_PRODUCT_QPS = 5.0

_TOOL_PRODUCT_IDS: Dict[str, tuple[str, ...]] = {
    "building_bigdata_bidding_info": ("66bf124bf134a4c21b4fc2fa",),
    "building_bigdata_litigation_risk_profile": ("66bb1aa834d3cd3e43928163",),
    "building_bigdata_enterprise_invest_info": ("669e5ee54efb02e6f96c7c9c",),
    "building_bigdata_office_address_details": ("6786528b1677add9f934358f",),
    "building_bigdata_office_address_stats": ("6786528b1677add9f934359d",),
}


def _resolve_product_qps(default: float = DEFAULT_PRODUCT_QPS) -> float:
    raw = os.environ.get("HANDAAS_PRODUCT_QPS")
    if raw is None or not str(raw).strip():
        return default
    try:
        val = float(str(raw).strip())
    except ValueError:
        return default
    if val != val or val == float("inf") or val == float("-inf"):
        return default
    return val


def _product_keys_for_tool(tool: str) -> tuple[str, ...]:
    return _TOOL_PRODUCT_IDS.get(tool) or (tool,)


class _AsyncProductRateLimiter:
    """相同 product_id 的异步频率限制器（默认 5 QPS，不同商品互不阻塞）。"""

    def __init__(self, qps: Optional[float] = None) -> None:
        self._fixed_qps = qps
        self._lock = threading.Lock()
        self._next_allowed: Dict[str, float] = {}

    def _qps(self) -> float:
        return _resolve_product_qps() if self._fixed_qps is None else self._fixed_qps

    def _reserve_wait(self, product_ids: Sequence[str]) -> float:
        qps = self._qps()
        keys = tuple(dict.fromkeys(pid for pid in product_ids if pid))
        if qps <= 0 or not keys:
            return 0.0
        interval = 1.0 / qps
        with self._lock:
            now = time.monotonic()
            if len(self._next_allowed) > 1024:
                self._next_allowed = {k: v for k, v in self._next_allowed.items() if v > now}
            scheduled = max([now, *(self._next_allowed.get(k, now) for k in keys)])
            next_slot = scheduled + interval
            for k in keys:
                self._next_allowed[k] = next_slot
            return max(0.0, scheduled - now)

    async def acquire(self, *product_ids: str) -> float:
        wait = self._reserve_wait(product_ids)
        if wait > 0:
            await asyncio.sleep(wait)
        return wait

    def reset(self, product_id: Optional[str] = None) -> None:
        with self._lock:
            if product_id is None:
                self._next_allowed.clear()
            else:
                self._next_allowed.pop(product_id, None)


_PRODUCT_RATE_LIMITER = _AsyncProductRateLimiter()


class _SiblingClient:
    """Persistent multi-server client scoped strictly to enterprise-risk and bidding."""

    def __init__(self, domains: Sequence[str]) -> None:
        self._domains = list(domains)
        self._sessions: Dict[str, Any] = {}
        self._domain_locks: Dict[str, asyncio.Lock] = {}
        self._tools: Dict[str, set[str]] = {}
        self._stack = contextlib.AsyncExitStack()

    async def __aenter__(self) -> "_SiblingClient":
        await self._stack.__aenter__()
        return self

    async def __aexit__(self, *exc: Any) -> None:
        try:
            await self._stack.__aexit__(*exc)
        except BaseException:
            pass
        self._sessions.clear()

    async def ensure(self, domain: str) -> Optional[Any]:
        if domain in self._sessions:
            return self._sessions[domain]
        lock = self._domain_locks.setdefault(domain, asyncio.Lock())
        async with lock:
            return await self._ensure_locked(domain)

    async def _ensure_locked(self, domain: str) -> Optional[Any]:
        if domain in self._sessions:
            return self._sessions[domain]
        conn = _get_connection(domain)
        if not conn:
            return None
        try:
            from mcp import ClientSession, StdioServerParameters
            if conn["mode"] == "remote":
                import httpx
                from mcp.client.streamable_http import streamable_http_client

                from mcp_client import _make_sse_safe_http_client

                headers: Dict[str, str] = {}
                tok = conn.get("token", "")
                if tok and "token=" not in conn["url"]:
                    headers["Authorization"] = f"Bearer {tok}"
                hc = await self._stack.enter_async_context(
                    _make_sse_safe_http_client(httpx, headers=headers, timeout=httpx.Timeout(60, read=120), follow_redirects=True)
                )
                streams = await self._stack.enter_async_context(streamable_http_client(url=conn["url"], http_client=hc))
                r, w, *_ = streams
            else:
                from mcp.client.stdio import stdio_client

                spath = pathlib.Path(conn["server_path"])
                cwd = str(spath.resolve().parents[1])
                wp = _resolve_wrapper_path()
                wrapper_args = [str(wp), str(spath)]
                params = StdioServerParameters(command=_sys_exec(), args=wrapper_args, env=local_stdio_env(), cwd=cwd)
                streams = await self._stack.enter_async_context(stdio_client(params))
                r, w, *_ = streams
            session = await self._stack.enter_async_context(ClientSession(r, w))
            await session.initialize()
            tlist = _plain(await session.list_tools())
            self._tools[domain] = {str(t.get("name")) for t in (tlist.get("tools") or []) if isinstance(t, dict) and t.get("name")}
            self._sessions[domain] = session
            return session
        except Exception:
            return None

    async def call(self, domain: str, tool: str, args: Dict[str, Any], *, timeout: int = 45) -> Any:
        if tool in PRUNED_TOOLS:
            return {"_pruned": True, "_error": f"已剔除低价值冗余工具: {tool}"}
        if tool in OWN_ALLOWED_TOOLS:
            target_domain = "own"
        elif _allow_experimental_cross_mcp():
            target_domain = domain
        else:
            return {"_error": f"单MCP闭环模式已禁止运行时跨源调用: {tool}"}
        sess = await self.ensure(target_domain)
        if sess is None:
            return {"_error": f"{OWN_SERVER_DIR} MCP 不可用"}
        if self._tools.get(target_domain) and tool not in self._tools[target_domain]:
            return {"_error": f"{OWN_SERVER_DIR}:{tool} 未注册"}
        try:
            await _PRODUCT_RATE_LIMITER.acquire(*_product_keys_for_tool(tool))
            res = await asyncio.wait_for(sess.call_tool(tool, args), timeout=timeout)
            return _extract_result(res)
        except Exception as exc:
            return {"_error": f"[{OWN_SERVER_DIR}:{tool}] {exc}"}


def _parse_ratio_pct(raw: Any) -> float:
    if raw in (None, "", "-", "—") or isinstance(raw, bool):
        return -1.0
    if isinstance(raw, (int, float)):
        f = float(raw)
        return f * 100.0 if 0.0 < f <= 1.0 else f
    s = str(raw).strip()
    has_pct = "%" in s
    try:
        f = float(s.replace("%", "").replace(",", "").strip())
        return f * 100.0 if (not has_pct and 0.0 < f <= 1.0) else f
    except ValueError:
        return -1.0


def _format_ratio_keep_precision(raw: Any, pct_val: float) -> str:
    if isinstance(raw, str) and "%" in raw:
        return raw.strip()
    if pct_val >= 99.999:
        return "100%"
    if pct_val > 0:
        return f"{pct_val:g}%"
    return "-"


def _parse_capital_wan(raw: Any) -> Tuple[float, str]:
    if isinstance(raw, dict):
        val = raw.get("value") if raw.get("value") is not None else raw.get("amount")
        unit = str(raw.get("unit") or raw.get("currency") or "").strip()
        disp = f"{val} {unit}".strip() if val not in (None, "") else "-"
        s = disp
    elif isinstance(raw, (int, float)) and not isinstance(raw, bool):
        num = float(raw)
        if num <= 0:
            return 0.0, "-"
        if num >= 1e8:
            return num / 10000.0, f"{num / 1e8:,.2f} 亿元"
        if num >= 1e4:
            return num / 10000.0, f"{num / 1e4:,.2f} 万元"
        return num / 10000.0, f"{num:,.0f} 元"
    else:
        disp = _text(raw) or "-"
        s = disp
    if not s or s == "-":
        return 0.0, "-"
    m = re.search(r"\d+(?:\.\d+)?", s.replace(",", ""))
    if not m:
        return 0.0, disp
    num = float(m.group(0))
    if "亿" in s:
        return num * 10000.0, disp
    if "万元" in s or "万" in s:
        return num, disp
    if re.fullmatch(r"\d+(?:\.\d+)?", s.replace(",", "").strip()):
        if num >= 1e8:
            return num / 10000.0, f"{num / 1e8:,.2f} 亿元"
        if num >= 1e4:
            return num / 10000.0, f"{num / 1e4:,.2f} 万元"
    return (num / 10000.0 if num >= 100000.0 else num), disp


def _status_text(raw: Any) -> str:
    if isinstance(raw, dict):
        return _text(raw.get("value") or raw.get("second") or raw.get("first"))
    return _text(raw)


def _found_year(raw: Any) -> Optional[int]:
    s = _text(raw)
    m = re.search(r"(19|20)\d{2}", s)
    return int(m.group(0)) if m else None


def compute_adaptive_affiliate_budget(parent_office_records: int, requested_top: Optional[int] = None) -> int:
    """Adaptive subsidiary expansion budget: Top 6 for sparse/holding parents (<15), Top 4 for rich parents (>=15)."""
    if requested_top is not None:
        return max(0, min(int(requested_top), 10))
    return 6 if int(parent_office_records or 0) < 15 else 4


def rank_wholly_owned_operating_subsidiaries(
    invest_rows: Sequence[Mapping[str, Any]],
    parent_name: str,
    *,
    as_of_year: Optional[int] = None,
) -> Dict[str, Any]:
    """Classify active outward investments into mature wholly-owned operating subs, filtered shells, and group affiliate map."""
    ref_year = as_of_year or datetime.date.today().year
    wholly_operating: List[Dict[str, Any]] = []
    wholly_shells: List[Dict[str, Any]] = []
    group_affiliate_map: Dict[str, Dict[str, str]] = {}
    seen: Set[str] = set()

    for row in invest_rows:
        if not isinstance(row, Mapping):
            continue
        nm = _text(row.get("name") or row.get("entName") or row.get("investEnterprise"))
        if not nm or nm == "-" or nm == parent_name or nm in seen:
            continue
        seen.add(nm)
        st = _status_text(row.get("operStatus") or row.get("status"))
        if _INACTIVE_STATUS_RE.search(st):
            continue
        raw_ratio = row.get("ratio") if row.get("ratio") is not None else (row.get("fundedRatio") or row.get("subRate"))
        pct = _parse_ratio_pct(raw_ratio)
        ratio_disp = _format_ratio_keep_precision(raw_ratio, pct)
        if pct >= 99.9:
            group_affiliate_map[nm] = {"ratio": ratio_disp, "relation": "集团全资子公司"}
        elif pct >= 50.0:
            group_affiliate_map[nm] = {"ratio": ratio_disp, "relation": "集团控股关联方"}
        else:
            continue

        if pct < 99.9:
            continue

        cap_wan, cap_disp = _parse_capital_wan(row.get("regCapital") or row.get("registeredCapital") or row.get("subscriptionAmount"))
        f_date = _text(row.get("foundTime") or row.get("establishTime"))[:10] or "-"
        fy = _found_year(f_date)
        age = (ref_year - fy) if fy is not None else None
        is_mature = (age is not None and age >= 2)
        maturity_tier = 0 if is_mature else (1 if age is None else 2)
        score = round((100.0 if is_mature else (50.0 if age is None else 20.0)) + math.log1p(max(0.0, cap_wan)) * 5.0, 2)
        item = {
            "name": nm,
            "ratio": ratio_disp,
            "status": st or "存续",
            "found_date": f_date,
            "age_years": age,
            "reg_capital": cap_disp,
            "cap_wan": cap_wan,
            "reg_address": _text(row.get("addressValue") or row.get("address")) or "-",
            "maturity_tier": maturity_tier,
            "rank_score": score,
        }
        if _SHELL_ENTITY_RE.search(nm):
            wholly_shells.append(item)
        else:
            wholly_operating.append(item)

    wholly_operating.sort(key=lambda x: (x["maturity_tier"], -x["cap_wan"], x["name"]))
    return {
        "total_invest_scanned": len(invest_rows),
        "wholly_operating": wholly_operating,
        "wholly_shells": wholly_shells,
        "group_affiliate_map": group_affiliate_map,
    }


def _parse_sub_office(det_raw: Any, stat_raw: Any) -> Dict[str, Any]:
    rows = _first_list(det_raw) if not _is_err(det_raw) else []
    total = _total_of(det_raw, len(rows)) if not _is_err(det_raw) else 0
    cities: Set[str] = set()
    buildings: Set[str] = set()
    addresses: List[str] = []
    for r in rows:
        oa = r.get("officeAddress") if isinstance(r.get("officeAddress"), dict) else {}
        c = _text(oa.get("city") or r.get("city"))
        b = _text(r.get("estateName") or r.get("buildingName"))
        val = _text(oa.get("value") or oa.get("address") or r.get("address"))
        if c and c != "-":
            cities.add(c)
        if b and b != "-":
            buildings.add(b)
        if val and val != "-":
            addresses.append(val)
    stat_u = _as_result(stat_raw) if not _is_err(stat_raw) else {}
    if isinstance(stat_u, dict):
        for item in (stat_u.get("officeCityStats") or []):
            if isinstance(item, dict):
                c = _text(item.get("city") or item.get("name"))
                if c and c != "-":
                    cities.add(c)
    return {
        "office_records": total,
        "cities": sorted(cities),
        "buildings": sorted(buildings),
        "sample_address": addresses[0] if addresses else "-",
    }


def _build_dry_run_affiliate_expansion(enterprise: str) -> Dict[str, Any]:
    return {
        "enabled": True,
        "probed": True,
        "dry_run": True,
        "strategy": "【样例演练】自适应展开 Top 4 成熟高资本全资运营子公司（已过滤投资/控股壳）",
        "total_invest_scanned": 12,
        "wholly_operating_total": 5,
        "wholly_shells_filtered": 2,
        "probed_subsidiaries_count": 2,
        "hit_subsidiaries_count": 2,
        "added_office_records": 11,
        "net_new_cities": ["苏州市", "武汉市"],
        "net_new_buildings": ["示例华东研发中心大楼", "光谷软件园B座"],
        "group_affiliate_map": {
            "示例华东智能研发有限公司": {"ratio": "100%", "relation": "集团全资子公司"},
            "示例华中数字科技有限公司": {"ratio": "100%", "relation": "集团全资子公司"},
            "示例云计算华南研发有限公司": {"ratio": "100%", "relation": "集团全资子公司"},
        },
        "subsidiary_profiles": [
            {
                "name": "示例华东智能研发有限公司",
                "ratio": "100%",
                "found_date": "2018-04-12",
                "reg_capital": "50000 万元",
                "office_records": 7,
                "cities": ["苏州市", "上海市"],
                "buildings": ["示例华东研发中心大楼"],
                "net_new_cities": ["苏州市"],
                "net_new_buildings": ["示例华东研发中心大楼"],
                "sample_address": "江苏省苏州市工业园区星湖街328号研发中心大楼",
            },
            {
                "name": "示例华中数字科技有限公司",
                "ratio": "100%",
                "found_date": "2020-06-18",
                "reg_capital": "20000 万元",
                "office_records": 4,
                "cities": ["武汉市"],
                "buildings": ["光谷软件园B座"],
                "net_new_cities": ["武汉市"],
                "net_new_buildings": ["光谷软件园B座"],
                "sample_address": "湖北省武汉市洪山区光谷软件园B座9层",
            },
        ],
        "errors": [],
    }


async def _probe_affiliates_async(
    enterprise: str,
    *,
    parent_office_records: int,
    parent_cities: Sequence[str],
    parent_buildings: Sequence[str],
    max_subs: Optional[int],
) -> Dict[str, Any]:
    budget = compute_adaptive_affiliate_budget(parent_office_records, max_subs)
    strategy_note = (
        f"自适应展开 Top {budget}（母体直属网点 {parent_office_records} 条 {'< 15，自动增强穿透' if parent_office_records < 15 else '≥ 15，精简补全核心基地'}；已过滤投资/控股壳并优先成熟高资本实体）"
        if max_subs is None
        else f"按指定上限展开 Top {budget} 成熟高资本全资运营子公司（已过滤投资/控股壳）"
    )
    empty = {
        "enabled": True,
        "probed": False,
        "strategy": strategy_note,
        "total_invest_scanned": 0,
        "wholly_operating_total": 0,
        "wholly_shells_filtered": 0,
        "probed_subsidiaries_count": 0,
        "hit_subsidiaries_count": 0,
        "added_office_records": 0,
        "net_new_cities": [],
        "net_new_buildings": [],
        "group_affiliate_map": {},
        "subsidiary_profiles": [],
        "errors": [],
    }
    if not enterprise or enterprise == "-" or budget <= 0:
        return empty
    if not _get_connection("own"):
        empty["errors"].append(f"{OWN_SERVER_DIR} 未配置，跳过全资子公司网点穿透")
        return empty

    p_cities = {str(c).strip() for c in parent_cities if str(c or "").strip() and str(c).strip() != "-"}
    p_buildings = {str(b).strip() for b in parent_buildings if str(b or "").strip() and str(b).strip() != "-"}
    errors: List[str] = []

    async with _SiblingClient(["own"]) as cli:
        inv_res = await cli.call("own", "building_bigdata_enterprise_invest_info", {"keyword": enterprise})
        if _is_err(inv_res):
            empty["errors"].append(f"对外投资清单获取失败: {inv_res.get('_error')}")
            return empty
        inv_rows = _first_list(inv_res)
        ranked = rank_wholly_owned_operating_subsidiaries(inv_rows, enterprise)
        targets = ranked["wholly_operating"][:budget]

        async def _probe_sub(sub: Dict[str, Any]) -> Dict[str, Any]:
            nm = sub["name"]
            det_r, stat_r = await asyncio.gather(
                cli.call("own", "building_bigdata_office_address_details", {"matchKeyword": nm, "keywordType": "name", "pageIndex": 1, "pageSize": 10}),
                cli.call("own", "building_bigdata_office_address_stats", {"matchKeyword": nm, "keywordType": "name"}),
            )
            # Multi-page pagination for rich operating subsidiaries (up to 3 pages / 30 rows)
            if not _is_err(det_r):
                first_rows = _first_list(det_r)
                tot_est = _total_of(det_r, len(first_rows))
                all_det_rows = list(first_rows)
                if tot_est > len(all_det_rows) and len(first_rows) >= 10:
                    extra_pages = min(3, (tot_est + 9) // 10)
                    for pg in range(2, extra_pages + 1):
                        nxt = await cli.call("own", "building_bigdata_office_address_details", {"matchKeyword": nm, "keywordType": "name", "pageIndex": pg, "pageSize": 10})
                        if _is_err(nxt):
                            break
                        nxt_rows = _first_list(nxt)
                        if not nxt_rows:
                            break
                        all_det_rows.extend(nxt_rows)
                        if len(nxt_rows) < 10:
                            break
                det_r = {"resultList": all_det_rows, "total": tot_est}
            parsed = _parse_sub_office(det_r, stat_r)
            nc = sorted(set(parsed["cities"]) - p_cities)
            nb = sorted(set(parsed["buildings"]) - p_buildings)
            return {
                "name": nm,
                "ratio": sub["ratio"],
                "found_date": sub["found_date"],
                "reg_capital": sub["reg_capital"],
                "office_records": parsed["office_records"],
                "cities": parsed["cities"],
                "buildings": parsed["buildings"][:8],
                "net_new_cities": nc,
                "net_new_buildings": nb[:8],
                "sample_address": parsed["sample_address"] if parsed["sample_address"] != "-" else sub["reg_address"],
            }

        sub_profiles = list(await asyncio.gather(*(_probe_sub(s) for s in targets))) if targets else []

    sub_profiles.sort(key=lambda x: (-int(x["office_records"]), -len(x["net_new_buildings"]), x["name"]))
    net_cities: Set[str] = set()
    net_buildings: Set[str] = set()
    added_records = 0
    hits = 0
    for sp in sub_profiles:
        if sp["office_records"] > 0:
            hits += 1
        added_records += int(sp["office_records"])
        net_cities.update(sp["net_new_cities"])
        net_buildings.update(sp["net_new_buildings"])

    return {
        "enabled": True,
        "probed": True,
        "strategy": strategy_note,
        "total_invest_scanned": ranked["total_invest_scanned"],
        "wholly_operating_total": len(ranked["wholly_operating"]),
        "wholly_shells_filtered": len(ranked["wholly_shells"]),
        "probed_subsidiaries_count": len(sub_profiles),
        "hit_subsidiaries_count": hits,
        "added_office_records": added_records,
        "net_new_cities": sorted(net_cities),
        "net_new_buildings": sorted(net_buildings),
        "group_affiliate_map": ranked["group_affiliate_map"],
        "subsidiary_profiles": sub_profiles,
        "errors": errors,
    }


def probe_wholly_owned_affiliates(
    enterprise: str,
    *,
    parent_office_records: int = 0,
    parent_cities: Sequence[str] = (),
    parent_buildings: Sequence[str] = (),
    max_subs: Optional[int] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Expand spatial footprint via mature wholly-owned operating subsidiaries over the single building-mcp-server."""
    if dry_run:
        return _build_dry_run_affiliate_expansion(enterprise)
    try:
        return asyncio.run(
            _probe_affiliates_async(
                enterprise,
                parent_office_records=parent_office_records,
                parent_cities=parent_cities,
                parent_buildings=parent_buildings,
                max_subs=max_subs,
            )
        )
    except Exception as exc:
        return {
            "enabled": True,
            "probed": False,
            "strategy": "全资子公司穿透异常降级",
            "total_invest_scanned": 0,
            "wholly_operating_total": 0,
            "wholly_shells_filtered": 0,
            "probed_subsidiaries_count": 0,
            "hit_subsidiaries_count": 0,
            "added_office_records": 0,
            "net_new_cities": [],
            "net_new_buildings": [],
            "group_affiliate_map": {},
            "subsidiary_profiles": [],
            "errors": [f"全资子公司网点穿透异常: {exc}"],
        }


_BRAND_STOP_RE = re.compile(
    r"(有限|股份|责任|公司|集团|科技|技术|信息|数据|智能|咨询|管理|投资|控股|贸易|实业|电子|网络|软件|服务|中心|研究院|合伙|事务所|分部|分公司|计算机|系统|数码|云计算|终端|汽车|电池|能源|地产|置业|建设|工程|通信|传媒|金融|资本|商业|商贸|物流|制造).*"
)
_BRAND_REGION_RE = re.compile(
    r"^(?:北京|上海|天津|重庆|广州|深圳|杭州|南京|苏州|成都|武汉|长沙|西安|佛山|东莞|珠海|惠州|宁波|厦门|青岛|济南|合肥|郑州|广东|浙江|江苏|四川|湖北|湖南|福建|山东|中国|中华|华夏|华南|华东|华北|大湾区|粤港澳)(?:省|市|区|县|特别行政区)?"
)


def _brand_core(name: str) -> str:
    n = _text(name)
    if not n or n == "-":
        return ""
    n = re.sub(r"[（）()\[\]【】\s]", "", n)
    n = _BRAND_REGION_RE.sub("", n)
    core = _BRAND_STOP_RE.sub("", n)
    return core if len(core) >= 2 else ""


def _is_same_brand_sister(name: str, target_brand: str) -> bool:
    if not target_brand or len(target_brand) < 2:
        return False
    n = re.sub(r"[（）()\[\]【】\s]", "", _text(name))
    n_no_reg = _BRAND_REGION_RE.sub("", n)
    return _brand_core(name) == target_brand or n_no_reg.startswith(target_brand)


def select_top_tenants(
    residents: Sequence[Mapping[str, Any]],
    fallback_enterprise: str,
    max_entities: int,
    *,
    affiliate_map: Optional[Mapping[str, Mapping[str, str]]] = None,
) -> List[Dict[str, str]]:
    """Select top resident enterprises for L4 risk & bidding probe.

    Automatically excludes the target enterprise itself and prioritizes external B2B prospects
    over known wholly-owned/controlled affiliates and same-brand group sister entities.
    """
    aff = affiliate_map or {}
    out: List[Dict[str, str]] = []
    seen: Set[str] = set()
    target_norm = _text(fallback_enterprise)
    target_brand = _brand_core(target_norm)

    def _sort_key(r: Mapping[str, Any]) -> Tuple[int, int, int]:
        nm = _text(r.get("enterprise") or r.get("name"))
        is_aff = 1 if (nm in aff or _is_same_brand_sister(nm, target_brand)) else 0
        is_office = 0 if r.get("settle_class") == "实际办公入驻" else 1
        return (is_aff, is_office, int(r.get("index") or 999))

    ordered = sorted([r for r in residents if isinstance(r, Mapping)], key=_sort_key)
    for r in ordered:
        if len(out) >= max_entities:
            break
        nm = _text(r.get("enterprise") or r.get("name"))
        if not nm or nm == "-" or nm in seen:
            continue
        if target_norm and target_norm != "-" and nm == target_norm:
            continue
        seen.add(nm)
        rel_info = aff.get(nm)
        if isinstance(rel_info, Mapping):
            relation = str(rel_info.get("relation") or "集团关联主体")
        elif _is_same_brand_sister(nm, target_brand):
            relation = "集团同品牌关联实体"
        else:
            relation = "外部潜在客源"
        out.append({
            "name": nm,
            "building": _text(r.get("building_name")) or "-",
            "settle_class": _text(r.get("settle_class")) or "-",
            "industry": _text(r.get("industry")) or "-",
            "entity_relation": relation,
        })
    if not out and fallback_enterprise and fallback_enterprise != "-":
        out.append({
            "name": fallback_enterprise,
            "building": "目标主体自身",
            "settle_class": "主主体",
            "industry": "-",
            "entity_relation": "目标主主体",
        })
    return out[:max_entities]


async def _probe_async(
    residents: Sequence[Mapping[str, Any]],
    fallback_enterprise: str,
    max_entities: int,
    *,
    affiliate_map: Optional[Mapping[str, Mapping[str, str]]] = None,
) -> Dict[str, Any]:
    from risk_time_split import analyze_risk_bundle_dual

    errors: List[str] = []
    targets = select_top_tenants(residents, fallback_enterprise, max_entities, affiliate_map=affiliate_map) if max_entities > 0 else []
    if not targets:
        return {"tenant_probes": [], "probed_count": 0, "errors": [], "risk_dual_track": {}}

    merged_lp: Dict[str, Any] = {
        "edTotal": 0,
        "limitedTotal": 0,
        "enforcementTotal": 0,
        "enforcementList": [],
        "jdTotal": 0,
        "jdList": [],
        "caTotal": 0,
        "caList": [],
        "caKaitingTotal": 0,
        "caKaitingList": [],
    }
    lp_lock = asyncio.Lock()

    async with _SiblingClient(["own"]) as cli:
        async def _one(t: Dict[str, str]) -> Dict[str, Any]:
            nm = t["name"]
            rel = t.get("entity_relation") or "外部潜在客源"
            is_internal = rel in ("集团全资子公司", "集团控股关联方", "集团关联主体", "集团同品牌关联实体")
            lt_res, bid_res = await asyncio.gather(
                cli.call("own", "building_bigdata_litigation_risk_profile", {"matchKeyword": nm, "keywordType": "name"}),
                cli.call("own", "building_bigdata_bidding_info", {"matchKeyword": nm, "keywordType": "name", "pageIndex": 1, "pageSize": 50}),
            )
            if _is_err(lt_res) and _is_err(bid_res):
                errors.append(f"{nm}: 专项核查失败")

            lt = _as_result(lt_res) if not _is_err(lt_res) else {}
            lp = lt.get("profile") if isinstance(lt, dict) and isinstance(lt.get("profile"), dict) else (lt if isinstance(lt, dict) else {})
            ex_cnt = _pick_int(lp, "enforcementTotal", "executedCount", "bzxrCount") or 0
            sx_cnt = _pick_int(lp, "edTotal", "dishonestCount", "sxCount") or 0
            xg_cnt = _pick_int(lp, "limitedTotal", "limitHighCount", "xgCount") or 0
            kt_cnt = _pick_int(lp, "caKaitingTotal", "courtCount", "ktggCount") or 0
            jd_cnt = _pick_int(lp, "jdTotal") or 0
            ca_cnt = _pick_int(lp, "caTotal") or 0

            # Dual-track time split (Current / 12m vs Historical / >12m)
            dual = analyze_risk_bundle_dual(litigation_profile=lp) if lp else {}
            dims = dual.get("dimensions") or {}
            cur_enf = int((dims.get("enforcement") or {}).get("current") or 0)
            hist_enf = int((dims.get("enforcement") or {}).get("historical") or 0)
            cur_jd = int((dims.get("judgments") or {}).get("current") or 0)
            hist_jd = int((dims.get("judgments") or {}).get("historical") or 0)
            cur_kt = int((dims.get("court_hearings") or {}).get("current") or 0)
            hist_kt = int((dims.get("court_hearings") or {}).get("historical") or 0)
            cur_ca = sum(int(x.get("count") or 0) for x in (dual.get("current_items") or []) if "法院公告" in str(x.get("category") or ""))
            hist_ca = sum(int(x.get("count") or 0) for x in (dual.get("historical_items") or []) if "法院公告" in str(x.get("category") or ""))

            # Aggregate into park-level merged litigation profile for dual-track summary
            if lp:
                async with lp_lock:
                    merged_lp["edTotal"] += sx_cnt
                    merged_lp["limitedTotal"] += xg_cnt
                    merged_lp["enforcementTotal"] += ex_cnt
                    merged_lp["jdTotal"] += jd_cnt
                    merged_lp["caTotal"] += ca_cnt
                    merged_lp["caKaitingTotal"] += kt_cnt
                    for lk in ("enforcementList", "jdList", "caList", "caKaitingList"):
                        lst = lp.get(lk)
                        if isinstance(lst, list):
                            merged_lp[lk].extend(x for x in lst if isinstance(x, dict))

            bid_rows = _first_list(bid_res) if not _is_err(bid_res) else []
            bid_total = _total_of(bid_res, len(bid_rows)) if not _is_err(bid_res) else 0

            cur_flags: List[str] = []
            if sx_cnt > 0:
                cur_flags.append(f"失信({sx_cnt})")
            if xg_cnt > 0:
                cur_flags.append(f"限高({xg_cnt})")
            if cur_enf > 0:
                cur_flags.append(f"近12月被执行({cur_enf})")
            elif ex_cnt > 0 and not (lp.get("enforcementList") if isinstance(lp, dict) else []):
                cur_flags.append(f"被执行({ex_cnt})")
            if cur_kt > 0:
                cur_flags.append(f"近期开庭({cur_kt})")
            if cur_jd > 0:
                cur_flags.append(f"近12月裁判({cur_jd})")
            if cur_ca > 0:
                cur_flags.append(f"近12月公告({cur_ca})")

            hist_flags: List[str] = []
            if hist_enf > 0:
                hist_flags.append(f"历史被执行({hist_enf})")
            if hist_kt > 0:
                hist_flags.append(f"历史开庭({hist_kt})")
            if hist_jd > 0:
                hist_flags.append(f"历史裁判({hist_jd})")
            if hist_ca > 0:
                hist_flags.append(f"历史公告({hist_ca})")

            # Build readable dual-track summary string
            cur_txt = "、".join(cur_flags) if cur_flags else "近12月无新增"
            hist_txt = "、".join(hist_flags) if hist_flags else "无历史涉诉"
            if not cur_flags and not hist_flags:
                combined_flags = "已核查的公开司法资料中未发现相关事项"
            elif cur_flags and hist_flags:
                combined_flags = f"当前/近12月：{cur_txt} ｜ 历史(12月前)：{hist_txt}"
            elif cur_flags:
                combined_flags = f"当前/近12月：{cur_txt}"
            else:
                combined_flags = f"当前清洁 ｜ 历史(12月前)：{hist_txt}"

            current_high_risk = bool(sx_cnt > 0 or xg_cnt > 0 or cur_enf > 0 or (ex_cnt > 0 and not (lp.get("enforcementList") if isinstance(lp, dict) else [])))
            has_historical_enf = bool(hist_enf > 0)
            is_high_risk = current_high_risk

            if is_internal:
                sweep_tag = f"{rel}（集团内部实体，非外部客源）"
            elif current_high_risk:
                sweep_tag = "需核实司法记录后再联系"
            elif has_historical_enf:
                sweep_tag = "当前清洁·含历史被执行（可正常跟进）" if bid_total > 0 else "历史记录参考（近12月清洁）"
            elif bid_total > 0:
                sweep_tag = "高潜活跃客户（含标讯）"
            else:
                sweep_tag = "常规拜访参考"

            return {
                "name": nm,
                "building": t["building"],
                "settle_class": t["settle_class"],
                "industry": t["industry"],
                "entity_relation": rel,
                "is_group_affiliate": is_internal,
                "risk_score": "-",
                "risk_level": "高风险关注" if current_high_risk else ("历史关注" if has_historical_enf else ("中度关注" if cur_flags else "已核查的公开资料中未发现相关记录")),
                "risk_flags": combined_flags,
                "current_risk_flags": cur_txt,
                "historical_risk_flags": hist_txt,
                "current_high_risk": current_high_risk,
                "has_historical_risk": bool(hist_flags),
                "risk_dual_verdict": str(dual.get("verdict") or "已核查的公开资料中未发现相关记录"),
                "bid_total": bid_total,
                "sweep_priority": sweep_tag,
                "is_high_risk": is_high_risk,
            }

        results = await asyncio.gather(*(_one(t) for t in targets))

    results = sorted(
        results,
        key=lambda x: (
            1 if x.get("is_group_affiliate") else 0,
            0 if x["is_high_risk"] else (1 if x["bid_total"] > 0 else 2),
            -int(x["bid_total"]),
            x["name"],
        ),
    )
    park_dual = analyze_risk_bundle_dual(litigation_profile=merged_lp) if any(
        merged_lp[k] for k in ("edTotal", "limitedTotal", "enforcementTotal", "jdTotal", "caTotal", "caKaitingTotal")
    ) else {}
    if park_dual:
        park_dual["scope_label"] = f"驻楼重点租户聚合（穿透 {len(results)} 家）"
        park_dual["tenant_counts"] = {
            "probed": len(results),
            "current_high_risk": sum(1 for x in results if x.get("current_high_risk")),
            "current_any_risk": sum(1 for x in results if x.get("current_risk_flags") not in ("", "近12月无新增")),
            "historical_only": sum(1 for x in results if (not x.get("current_high_risk")) and x.get("has_historical_risk")),
            "clean": sum(1 for x in results if (x.get("current_risk_flags") == "近12月无新增") and (not x.get("has_historical_risk"))),
        }
    return {
        "tenant_probes": results,
        "probed_count": len(results),
        "errors": errors[:10],
        "risk_dual_track": park_dual,
    }


def probe_resident_tenants(
    residents: Sequence[Mapping[str, Any]],
    fallback_enterprise: str,
    *,
    max_entities: int = 10,
    affiliate_map: Optional[Mapping[str, Mapping[str, str]]] = None,
) -> Dict[str, Any]:
    """Synchronously probe top resident tenants via building-mcp-server merged risk & bidding tools."""
    try:
        return asyncio.run(
            _probe_async(
                residents,
                fallback_enterprise,
                max_entities=max_entities,
                affiliate_map=affiliate_map,
            )
        )
    except Exception as exc:
        return {"tenant_probes": [], "probed_count": 0, "errors": [f"驻楼企业深度穿透异常: {exc}"]}
