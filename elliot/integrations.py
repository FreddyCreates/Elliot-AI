"""Fixed-host, bounded third-party adapters: no arbitrary URL from model output."""
from __future__ import annotations
import os
import re
import httpx
from urllib.parse import quote

WELLKNOWN = "https://wellknown.network/api/v1"
HF_ROUTER = "https://router.huggingface.co/v1/chat/completions"
HF_HUB = "https://huggingface.co/api/models"


class IntegrationUnavailable(Exception):
    pass


async def _get(url, *, params=None, token=None):
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    try:
        async with httpx.AsyncClient(timeout=12, follow_redirects=False, trust_env=False) as client:
            response = await client.get(url, params=params, headers=headers)
            response.raise_for_status()
            return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise IntegrationUnavailable("Remote provider unavailable or returned invalid JSON") from exc


async def search_agents(query: str):
    if not 3 <= len(query) <= 180:
        raise ValueError("Query length must be 3-180 characters")
    return await _get(WELLKNOWN + "/search", params={"q": query, "limit": 6, "status": "live"}, token=os.getenv("WELLKNOWN_KEY"))


async def resolve_agent(need: str):
    if not 3 <= len(need) <= 180:
        raise ValueError("Need length must be 3-180 characters")
    headers = {"Content-Type": "application/json"}
    if os.getenv("WELLKNOWN_KEY"):
        headers["Authorization"] = "Bearer " + os.environ["WELLKNOWN_KEY"]
    try:
        async with httpx.AsyncClient(timeout=12, follow_redirects=False, trust_env=False) as client:
            r = await client.post(WELLKNOWN + "/resolve", json={"need":need,"protocols":["mcp","a2a"],"requireLive":True}, headers=headers)
            r.raise_for_status()
            return r.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise IntegrationUnavailable("Wellknown resolution unavailable") from exc


async def hf_models(query: str):
    if not 1 <= len(query) <= 100:
        raise ValueError("Search must be 1-100 characters")
    return await _get(HF_HUB, params={"search": query, "limit": 8, "full": "false"})


async def hf_model_info(model_id: str):
    if not isinstance(model_id,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}/[A-Za-z0-9][A-Za-z0-9_.-]{0,79}",model_id):
        raise ValueError("Invalid model identifier")
    return await _get(HF_HUB + "/" + quote(model_id, safe="/"))


async def infer(messages: list[dict]):
    token = os.getenv("HF_TOKEN", "").strip()
    model = os.getenv("ELLIOT_HF_MODEL", "").strip()
    if not token or not model:
        raise IntegrationUnavailable("Hugging Face inference is not configured: set HF_TOKEN and ELLIOT_HF_MODEL")
    if len(messages) > 16:
        messages = messages[-16:]
    payload = {"model": model, "messages": messages, "max_tokens": 1100, "temperature": 0.2, "stream": False}
    try:
        async with httpx.AsyncClient(timeout=55, follow_redirects=False, trust_env=False) as client:
            r = await client.post(HF_ROUTER, headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"}, json=payload)
            r.raise_for_status()
            data = r.json()
            message = data["choices"][0]["message"]["content"]
            if not isinstance(message, str) or not message.strip():
                raise ValueError("Provider returned no text")
            return {"text":message[:24000],"model":model,"usage":data.get("usage") or {}}
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
        raise IntegrationUnavailable("Hugging Face inference failed; no generated answer was fabricated") from exc



async def sandbox_python(code: str):
    """Run owner-approved Python only on a remote Sandcovery sandbox.

    This is intentionally not a local subprocess fallback. The controller
    never supplies its environment, tokens or host mounts to the sandbox.
    Billing/credits are consumed only after an operator authorizes execution.
    """
    import shlex
    import uuid
    token = os.getenv("SANDCOVERY_API_KEY", "").strip()
    if not token:
        raise IntegrationUnavailable("Sandcovery is not configured; no code was executed")
    if not isinstance(code, str) or not 1 <= len(code) <= 4000:
        raise ValueError("Python source must be 1–4000 characters")
    headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
    base = "https://www.sandcovery.com/api/v1/sandboxes"
    sandbox_id = None
    result = None
    cleanup = None
    try:
        async with httpx.AsyncClient(timeout=45, follow_redirects=False, trust_env=False) as client:
            r = await client.post(base, headers={**headers,"Idempotency-Key":str(uuid.uuid4())},
                                  json={"slug":"sandcovery/2x4:cheapest","ttl_seconds":180})
            r.raise_for_status()
            data = r.json()
            sandbox_id = data.get("id")
            if not isinstance(sandbox_id,str) or not re.fullmatch(r"sbx_[A-Za-z0-9_-]{1,96}",sandbox_id):
                raise IntegrationUnavailable("Provider returned invalid sandbox ID")
            command = "python3 -c " + shlex.quote(code)
            r = await client.post(base + "/" + sandbox_id + "/exec", headers=headers,
                                  json={"command":command,"timeout_seconds":75})
            r.raise_for_status()
            value = r.json()
            result = {"status":"completed" if value.get("exit_code")==0 else "failed",
                      "exit_code":value.get("exit_code"),"stdout":str(value.get("stdout", ""))[:12000],
                      "stderr":str(value.get("stderr", ""))[:4000],
                      "sandbox_id":sandbox_id,"execution":"sandcovery-remote"}
    except (httpx.HTTPError,ValueError) as exc:
        raise IntegrationUnavailable("Remote sandbox create or execution failed") from exc
    finally:
        if sandbox_id:
            try:
                async with httpx.AsyncClient(timeout=20, follow_redirects=False, trust_env=False) as client:
                    r=await client.delete(base + "/" + sandbox_id,headers=headers)
                    r.raise_for_status()
                    cleanup="destroyed"
            except httpx.HTTPError:
                cleanup="cleanup-unconfirmed; provider TTL 180s"
            if result is not None:
                result["cleanup"] = cleanup
    if result is None:
        raise IntegrationUnavailable("No remote execution result")
    return result

def status():
    return {
        "huggingface": {"configured":bool(os.getenv("HF_TOKEN") and os.getenv("ELLIOT_HF_MODEL")),"live_verified":False,"mode":"server-side routed inference"},
        "wellknown": {"configured":True,"live_verified":False,"mode":"public discovery API; runtime health checked on use"},
        "sandcovery": {"configured":bool(os.getenv("SANDCOVERY_API_KEY")),"live_verified":False,"mode":"requires operator-approved task and provider credits"},
        "mcp": {"configured":len(os.getenv("ELLIOT_MCP_KEY",""))>=24 and os.getenv("ELLIOT_MCP_KEY")!=os.getenv("ELLIOT_API_KEY"),"live_verified":False,"mode":"separate read-only computation credential; verify via client"}
    }
