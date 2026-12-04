#!/usr/bin/env python3
"""Cross-MCP deep resident tenant risk & bidding probe for building-skill."""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import pathlib
import sys
from typing import Any, Dict, List, Mapping, Optional, Sequence


_SERVER_MAP = {
    "enterprise-risk": ("ENTERPRISE_RISK", "enterprise-risk-mcp-server"),
    "bidding": ("BIDDING", "bidding-mcp-server"),
}


def _find_repo_root() -> Optional[pathlib.Path]:
    env_root = os.environ.get("HANDAAS_MCP_SERVER_ROOT")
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


def _get_connection(domain: str) -> Optional[Dict[str, str]]:
    prefix, server_dir = _SERVER_MAP[domain]
    url = os.environ.get(f"{prefix}_MCP_URL", "").strip()
    tok = os.environ.get(f"{prefix}_MCP_TOKEN", "").strip()
    if url:
        return {"mode": "remote", "url": url, "token": tok}
    repo_root = _find_repo_root()
    if repo_root:
        spath = repo_root / server_dir / "server" / "mcp_server.py"
        if spath.is_file():
            return {"mode": "local", "server_path": str(spath)}
    return None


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


class _SiblingClient:
    """Persistent multi-server client scoped strictly to enterprise-risk and bidding."""

    def __init__(self, domains: Sequence[str]) -> None:
        self._domains = list(domains)
        self._sessions: Dict[str, Any] = {}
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
        conn = _get_connection(domain)
        if not conn:
            return None
        try:
            from mcp import ClientSession, StdioServerParameters
            if conn["mode"] == "remote":
                import httpx
                from mcp.client.streamable_http import streamable_http_client

                headers: Dict[str, str] = {}
                tok = conn.get("token", "")
                if tok and "token=" not in conn["url"]:
                    headers["Authorization"] = f"Bearer {tok}"
                hc = await self._stack.enter_async_context(
                    httpx.AsyncClient(headers=headers, timeout=httpx.Timeout(60, read=120), follow_redirects=True)
                )
                streams = await self._stack.enter_async_context(streamable_http_client(url=conn["url"], http_client=hc))
                r, w, *_ = streams
            else:
                from mcp.client.stdio import stdio_client

                spath = pathlib.Path(conn["server_path"])
                cwd = str(spath.resolve().parents[1])
                wrapper = str(pathlib.Path(__file__).resolve().parents[2] / "assets" / "mcp_server_wrapper.py")
                params = StdioServerParameters(command=_sys_exec(), args=[wrapper, str(spath)], env=None, cwd=cwd)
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
        sess = await self.ensure(domain)
        if sess is None:
            return {"_error": f"{domain} MCP 不可用"}
        if self._tools.get(domain) and tool not in self._tools[domain]:
            return {"_error": f"{domain}:{tool} 未注册"}
        try:
            res = await asyncio.wait_for(sess.call_tool(tool, args), timeout=timeout)
            return _extract_result(res)
        except Exception as exc:
            return {"_error": f"[{domain}:{tool}] {exc}"}


def select_top_tenants(
    residents: Sequence[Mapping[str, Any]],
    fallback_enterprise: str,
    max_entities: int,
) -> List[Dict[str, str]]:
    """Select top resident enterprises (prioritizing actual office occupancy) for L4 risk & bidding probe."""
    out: List[Dict[str, str]] = []
    seen: set[str] = set()
    ordered = sorted(
        [r for r in residents if isinstance(r, Mapping)],
        key=lambda r: (0 if r.get("settle_class") == "实际办公入驻" else 1, int(r.get("index") or 999)),
    )
    for r in ordered:
        if len(out) >= max_entities:
            break
        nm = _text(r.get("enterprise") or r.get("name"))
        if not nm or nm == "-" or nm in seen:
            continue
        seen.add(nm)
        out.append({
            "name": nm,
            "building": _text(r.get("building_name")) or "-",
            "settle_class": _text(r.get("settle_class")) or "-",
            "industry": _text(r.get("industry")) or "-",
        })
    if not out and fallback_enterprise and fallback_enterprise != "-":
        out.append({"name": fallback_enterprise, "building": "目标主体自身", "settle_class": "主主体", "industry": "-"})
    return out[:max_entities]


async def _probe_async(
    residents: Sequence[Mapping[str, Any]],
    fallback_enterprise: str,
    max_entities: int,
) -> Dict[str, Any]:
    errors: List[str] = []
    targets = select_top_tenants(residents, fallback_enterprise, max_entities) if max_entities > 0 else []
    if not targets:
        return {"tenant_probes": [], "probed_count": 0, "errors": []}

    async with _SiblingClient(["enterprise-risk", "bidding"]) as cli:
        async def _one(t: Dict[str, str]) -> Dict[str, Any]:
            nm = t["name"]
            sc_res, lt_res, bid_res = await asyncio.gather(
                cli.call("enterprise-risk", "enterprise_risk_insight_score", {"matchKeyword": nm, "keywordType": "name"}),
                cli.call("enterprise-risk", "risk_insight_litigation_risk_profile", {"matchKeyword": nm, "keywordType": "name"}),
                cli.call("bidding", "bid_bigdata_bidding_info", {"matchKeyword": nm, "keywordType": "name", "pageIndex": 1, "pageSize": 10}),
            )
            if _is_err(sc_res) and _is_err(lt_res) and _is_err(bid_res):
                errors.append(f"{nm}: 跨MCP探测失败")

            sc = _as_result(sc_res) if not _is_err(sc_res) else {}
            lt = _as_result(lt_res) if not _is_err(lt_res) else {}
            lp = lt.get("profile") if isinstance(lt, dict) and isinstance(lt.get("profile"), dict) else (lt if isinstance(lt, dict) else {})
            ex_cnt = _pick_int(lp, "enforcementTotal", "executedCount", "bzxrCount") or 0
            sx_cnt = _pick_int(lp, "edTotal", "dishonestCount", "sxCount") or 0
            xg_cnt = _pick_int(lp, "limitedTotal", "limitHighCount", "xgCount") or 0
            kt_cnt = _pick_int(lp, "caKaitingTotal", "courtCount", "ktggCount") or 0
            score_v = sc.get("score") if isinstance(sc, dict) else None
            risk_level = _text(sc.get("riskLevel") or sc.get("grade")) or "-" if isinstance(sc, dict) else "-"

            bid_rows = _first_list(bid_res) if not _is_err(bid_res) else []
            bid_total = _total_of(bid_res, len(bid_rows)) if not _is_err(bid_res) else 0

            risk_flags: List[str] = []
            if sx_cnt > 0:
                risk_flags.append(f"失信({sx_cnt})")
            if xg_cnt > 0:
                risk_flags.append(f"限高({xg_cnt})")
            if ex_cnt > 0:
                risk_flags.append(f"被执行({ex_cnt})")
            if kt_cnt > 0:
                risk_flags.append(f"开庭({kt_cnt})")

            is_high_risk = bool(sx_cnt > 0 or xg_cnt > 0 or ex_cnt > 0)
            sweep_tag = (
                "风险预警（先核验后拜访）"
                if is_high_risk
                else ("高潜活跃客户（含标讯）" if bid_total > 0 else "常规拜访参考")
            )
            return {
                "name": nm,
                "building": t["building"],
                "settle_class": t["settle_class"],
                "industry": t["industry"],
                "risk_score": str(score_v) if score_v is not None else "-",
                "risk_level": risk_level,
                "risk_flags": "、".join(risk_flags) or "暂无红线命中",
                "bid_total": bid_total,
                "sweep_priority": sweep_tag,
                "is_high_risk": is_high_risk,
            }

        results = await asyncio.gather(*(_one(t) for t in targets))

    results = sorted(
        results,
        key=lambda x: (0 if x["is_high_risk"] else (1 if x["bid_total"] > 0 else 2), -int(x["bid_total"]), x["name"]),
    )
    return {
        "tenant_probes": results,
        "probed_count": len(results),
        "errors": errors[:10],
    }


def probe_resident_tenants(
    residents: Sequence[Mapping[str, Any]],
    fallback_enterprise: str,
    *,
    max_entities: int = 10,
) -> Dict[str, Any]:
    """Synchronously probe top resident tenants via enterprise-risk and bidding MCPs."""
    try:
        return asyncio.run(_probe_async(residents, fallback_enterprise, max_entities=max_entities))
    except Exception as exc:
        return {"tenant_probes": [], "probed_count": 0, "errors": [f"驻楼企业跨MCP穿透异常: {exc}"]}
