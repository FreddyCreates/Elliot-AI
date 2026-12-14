"""Narrow, user-authorized static preview deployment bridge (never production)."""
import hashlib
import json
import re

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router=APIRouter()
FILE_PATH=re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,119}$")
PROJECT=re.compile(r"^[A-Za-z][A-Za-z0-9-]{1,89}$")
DEPLOYMENT_ID=re.compile(r"^dpl_[A-Za-z0-9]{10,60}$")
VERCEL_URL=re.compile(r"^[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.vercel\.app$")

class PreviewRequest(BaseModel):
    project: str = Field(min_length=2,max_length=90)
    token: str = Field(min_length=12,max_length=400,repr=False)
    files: dict[str,str]
    approved_digest: str = Field(pattern="^[0-9a-f]{64}$")
    approved: bool = False
    team_id: str | None = Field(default=None,max_length=70)

class StatusRequest(BaseModel):
    token: str = Field(min_length=12,max_length=400,repr=False)
    deployment_id: str = Field(pattern=r"^dpl_[A-Za-z0-9]{10,60}$")
    team_id: str | None = Field(default=None,max_length=70)

def team_params(team_id: str | None):
    if team_id is None:
        return {}
    if not re.fullmatch(r"team_[A-Za-z0-9]{8,56}",team_id):
        raise HTTPException(422,"Invalid Vercel team")
    return {"teamId":team_id}

def check_files(files):
    if not 3<=len(files)<=30 or not {"index.html","styles.css","main.js"}.issubset(files):
        raise HTTPException(422,"At least index.html, main.js and styles.css are required")
    total=0
    for name,source in files.items():
        if not FILE_PATH.fullmatch(name) or any(x in ("",".","..") for x in name.split("/")):
            raise HTTPException(422,"Invalid project filename")
        if not isinstance(source,str):
            raise HTTPException(422,"Source must be UTF-8 text")
        total+=len(source.encode("utf-8"))
        if total>250_000:
            raise HTTPException(413,"Project source exceeds 250 KB")
    return [{"file":k,"data":files[k],"encoding":"utf-8"} for k in sorted(files)]

def digest(files):
    # Mirrors the JavaScript client UTF-8 hash of JSON.stringify(sorted entries).
    return hashlib.sha256(json.dumps(sorted(files.items()),ensure_ascii=False,separators=(",",":")).encode("utf-8")).hexdigest()

def safe_url(value):
    if not isinstance(value,str) or not VERCEL_URL.fullmatch(value):
        return None
    return "https://"+value

@router.post("/api/public/forge/preview")
async def preview(body:PreviewRequest):
    if not body.approved:raise HTTPException(403,"Explicit deployment approval required")
    if not PROJECT.fullmatch(body.project):raise HTTPException(422,"Invalid existing Vercel project name")
    files=check_files(body.files)
    if digest(body.files)!=body.approved_digest:
        raise HTTPException(409,"Project changed after approval")
    params=team_params(body.team_id)
    headers={"Authorization":"Bearer "+body.token,"Content-Type":"application/json"}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(40.0,connect=8.0),follow_redirects=False) as client:
            existing=await client.get("https://api.vercel.com/v9/projects/"+body.project,params=params,headers=headers)
            if existing.status_code!=200:
                raise HTTPException(422,"Vercel project not accessible with this token")
            result=await client.post("https://api.vercel.com/v13/deployments",params=params,headers=headers,
                  json={"name":body.project,"target":"preview","files":files,"projectSettings":{"framework":None}})
            if result.status_code not in (200,201,202):
                raise HTTPException(502,"Vercel declined preview, HTTP "+str(result.status_code))
            data=result.json()
    except (httpx.HTTPError,ValueError):
        raise HTTPException(502,"Vercel API request failed") from None
    identifier=data.get("id") if isinstance(data,dict) else None
    if not isinstance(identifier,str) or not DEPLOYMENT_ID.fullmatch(identifier):
        raise HTTPException(502,"Vercel returned an invalid deployment ID")
    return {"id":identifier,"readyState":str(data.get("readyState") or "QUEUED")[:40],
            "url":safe_url(data.get("url")),"source_sha256":body.approved_digest,
            "target":"preview","provider":"vercel","submitted":True}

@router.post("/api/public/forge/preview/status")
async def status(body:StatusRequest):
    params=team_params(body.team_id)
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0,connect=8.0),follow_redirects=False) as client:
            response=await client.get("https://api.vercel.com/v13/deployments/"+body.deployment_id,
                 params=params,headers={"Authorization":"Bearer "+body.token})
    except httpx.HTTPError:
        raise HTTPException(502,"Vercel status unavailable") from None
    if response.status_code!=200:raise HTTPException(502,"Vercel status HTTP "+str(response.status_code))
    try: data=response.json()
    except ValueError:raise HTTPException(502,"Invalid deployment response") from None
    state=str(data.get("readyState") or "UNKNOWN")[:40]
    return {"id":body.deployment_id,"state":state,"ready":state=="READY","url":safe_url(data.get("url"))}
