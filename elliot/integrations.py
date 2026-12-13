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

_BROWSER_REPO = re.compile(r"onnx-community/[A-Za-z0-9][A-Za-z0-9_.-]{0,100}")
_BROWSER_FORMATS = {"q8":"onnx/model_quantized.onnx","q4":"onnx/model_q4.onnx","q4f16":"onnx/model_q4f16.onnx","fp16":"onnx/model_fp16.onnx","fp32":"onnx/model.onnx"}

async def hf_browser_search(query):
    rows=await _get(HF_HUB,params={"search":query,"author":"onnx-community","pipeline_tag":"text-generation","limit":24})
    if not isinstance(rows,list):raise IntegrationUnavailable("Invalid Hub response")
    out=[]
    for row in rows[:24]:
        if not isinstance(row,dict):continue
        ident=row.get("id") or row.get("modelId")
        if not isinstance(ident,str) or not _BROWSER_REPO.fullmatch(ident) or row.get("pipeline_tag")!="text-generation" or row.get("private") or row.get("gated"):continue
        out.append({"id":ident,"downloads":row.get("downloads") if type(row.get("downloads")) is int else 0})
    return out

async def hf_browser_descriptor(model):
    if not isinstance(model,str) or not _BROWSER_REPO.fullmatch(model):raise ValueError("Only public ONNX Community models can be imported")
    info=await _get(HF_HUB+"/"+quote(model,safe="/"))
    if not isinstance(info,dict):raise IntegrationUnavailable("Invalid Hub response")
    revision=info.get("sha")
    if info.get("private") or info.get("gated") or info.get("pipeline_tag")!="text-generation" or not isinstance(revision,str) or not re.fullmatch(r"[a-f0-9]{40}",revision):raise ValueError("Public text-generation model with immutable revision required")
    siblings=info.get("siblings")
    if not isinstance(siblings,list):raise ValueError("Missing file manifest")
    names={s.get("rfilename") for s in siblings if isinstance(s,dict) and isinstance(s.get("rfilename"),str)}
    if not {"config.json","tokenizer.json"}<=names:raise ValueError("Missing tokenizer or configuration")
    formats=[k for k,v in _BROWSER_FORMATS.items() if v in names]
    if not formats:raise ValueError("No recognized ONNX precision file")
    return {"repo":model,"revision":revision,"formats":formats,"status":"candidate; test by loading"}
