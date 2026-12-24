"""FastAPI application, single-user local prototype. Start with python app.py."""
import datetime as dt
import hmac
import os
from pathlib import Path
import secrets
import threading
import statistics
import time
from fastapi import FastAPI, Request, HTTPException, Response
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, SecretStr, Field, StrictInt
from fastapi.exceptions import RequestValidationError
from connections import Connection
from contextlib import asynccontextmanager
import asyncio
import re
from data import DemoProvider, MetaProvider, DataError
from validation import warning_summary
from file_provider import MAX_BYTES, ImportErrorDetail, get_sheet_names, load_sheet, FileProvider
from starlette.concurrency import run_in_threadpool

ROOT = Path(__file__).parent
# Simple .env parser; existing environment takes precedence.
if (ROOT / ".env").exists():
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.lstrip().startswith("#") and "=" in line:
            key, val = line.split("=", 1)
            os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))

MODE = os.getenv("DATA_MODE","demo").lower()
if MODE not in ("demo","live"):
    raise RuntimeError("DATA_MODE must be demo or live.")
USERNAME = os.getenv("APP_USERNAME","demo")
PASSWORD = os.getenv("APP_PASSWORD","demo-dashboard")
if MODE == "live" and (not os.getenv("APP_PASSWORD") or PASSWORD == "demo-dashboard" or len(PASSWORD)<12):
    raise RuntimeError("Live mode requires a custom password of at least 12 characters.")
SECURE = os.getenv("COOKIE_SECURE","false").lower() == "true"
provider = DemoProvider() if MODE=="demo" else MetaProvider()
demo_provider = DemoProvider()
sessions = {}
connection_sets = {}
active_connections = {}
attempts = {}
file_staging = {}
file_providers = {}
lock = threading.RLock()
TTL = 8*60*60
MAX_CONNECTIONS = 10

def drop_session(token):
    sessions.pop(token,None)
    connection_sets.pop(token,None)
    active_connections.pop(token,None)
    file_staging.pop(token,None)
    file_providers.pop(token,None)

def cleanup():
    with lock:
        now=time.time()
        for token in list(sessions):
            if sessions[token]<=now: drop_session(token)

@asynccontextmanager
async def lifespan(app):
    async def janitor():
        while True:
            await asyncio.sleep(30)
            cleanup()
    task=asyncio.create_task(janitor())
    try: yield
    finally:
        task.cancel()
        with lock:
            sessions.clear();connection_sets.clear();active_connections.clear();file_staging.clear();file_providers.clear()

app = FastAPI(title="Campaign Observatory",docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)

def select_provider(mode, session_id, connection_id=""):
    if mode=="demo":
        return provider if MODE=="demo" else demo_provider
    if mode=="file":
        require_private_login()
        with lock:
            if session_id not in file_providers:raise HTTPException(400,"Import a daily campaign file first.")
            return file_providers[session_id]
    if mode!="live":
        raise HTTPException(400,"Unknown data source.")
    with lock:
        key=connection_id or active_connections.get(session_id)
        record=connection_sets.get(session_id,{}).get(key)
        if record is None:
            raise HTTPException(400,"Connect a Meta account in Connections first.")
        if record.public()["state"]=="expired":
            raise HTTPException(400,"Token expired. Replace it in Connections.")
        return record.provider

def record_for(session_id, connection_id):
    with lock:
        record=connection_sets.get(session_id,{}).get(connection_id)
        if record is None: raise HTTPException(404,"Connection not found.")
        return record

@app.middleware("http")
async def security(request: Request, call_next):
    if request.method not in ("GET","HEAD"):
        if request.headers.get("content-length","").isdigit() and int(request.headers["content-length"])>(MAX_BYTES if request.url.path=="/api/import/upload" else 32768):
            return JSONResponse({"detail":"Request too large."},status_code=413)
        origin = request.headers.get("origin")
        expected = f"{request.url.scheme}://{request.headers.get('host','')}"
        if origin and origin != expected:
            return JSONResponse({"detail":"Cross-origin request rejected."},status_code=403)
        if request.headers.get("sec-fetch-site") == "cross-site":
            return JSONResponse({"detail":"Cross-site request rejected."},status_code=403)
    result = await call_next(request)
    result.headers["Cache-Control"] = "no-store"
    result.headers["X-Content-Type-Options"] = "nosniff"
    result.headers["X-Frame-Options"] = "DENY"
    result.headers["Referrer-Policy"] = "no-referrer"
    result.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"
    return result

@app.exception_handler(RequestValidationError)
def validation_error(request, exc):
    return JSONResponse({"detail":"Invalid request. Check the form fields."},status_code=422)

@app.exception_handler(DataError)
def data_error(request, exc):
    session_id=request.cookies.get("session","")
    connection_id=request.query_params.get("connection_id","") or active_connections.get(session_id)
    with lock:
        record=connection_sets.get(session_id,{}).get(connection_id)
        if request.query_params.get("mode")=="live" and record:
            record.state="expired" if exc.kind=="invalid" else "error"
            record.error=str(exc)
    return JSONResponse({"detail":str(exc)},status_code=502)

def require(request):
    token = request.cookies.get("session","")
    with lock:
        if sessions.get(token,0) <= time.time():
            drop_session(token)
            raise HTTPException(401,"Please sign in.")
    return token

class Login(BaseModel):
    username: str
    password: str

@app.get("/")
def index():
    return FileResponse(ROOT/"static"/"index.html")
@app.get("/static/{filename}")
def static(filename: str):
    if filename not in ("app.js","style.css"):
        raise HTTPException(404)
    return FileResponse(ROOT/"static"/filename)

@app.post("/api/login")
def login(data: Login, request: Request, response: Response):
    ip = request.client.host if request.client else "unknown"
    now = time.time()
    with lock:
        # Simple local prototype rate limiter; no password/token logs.
        for key in list(attempts):
            if attempts[key][1] <= now:
                del attempts[key]
        for key in list(sessions):
            if sessions[key] <= now:
                drop_session(key)
        count, expiry = attempts.get(ip,(0,now+60))
        if count >= 8:
            raise HTTPException(429,"Too many attempts. Try again in one minute.")
        good_user = hmac.compare_digest(data.username.encode(),USERNAME.encode())
        good_pass = hmac.compare_digest(data.password.encode(),PASSWORD.encode())
        if not (good_user and good_pass):
            attempts[ip]=(count+1,expiry)
            raise HTTPException(401,"Incorrect username or password.")
        attempts.pop(ip,None)
        drop_session(request.cookies.get("session",""))
        token = secrets.token_urlsafe(32)
        sessions[token] = now+TTL
        connection_sets[token]={}
        if MODE=="live":
            initial=Connection("Configured Meta account",provider,configured=True)
            connection_sets[token][initial.id]=initial
            active_connections[token]=initial.id
    response.set_cookie("session",token,max_age=TTL,httponly=True,secure=SECURE,samesite="strict",path="/")
    return {"ok":True}

@app.post("/api/logout")
def logout(request: Request, response: Response):
    token = require(request)
    with lock:
        drop_session(token)
    response.delete_cookie("session",path="/",httponly=True,samesite="strict",secure=SECURE)
    return {"ok":True}

class ConnectionInput(BaseModel):
    name: str = Field(min_length=1,max_length=80)
    token: SecretStr
    version: str = Field(pattern=r"^v[0-9]{1,3}\.[0-9]{1,2}$")
    conversion: str = Field(default="purchase",pattern=r"^[a-zA-Z0-9_.-]{1,80}$")

def build_connection(data):
    if PASSWORD=="demo-dashboard" or len(PASSWORD)<12:
        raise HTTPException(403,"Set a unique APP_PASSWORD of at least 12 characters in your local .env, restart and sign in before adding a real token.")
    token=data.token.get_secret_value().strip()
    if not (10<=len(token)<=8192) or any(c.isspace() for c in token):
        raise HTTPException(400,"Invalid token format.")
    if not data.name.strip():
        raise HTTPException(400,"Connection name is required.")
    return Connection(data.name.strip(),MetaProvider(token,data.version,data.conversion))

def verify(record):
    try:
        record.info=record.provider.inspect()
        record.state="connected"
        record.error=""
    except DataError as exc:
        record.state="expired" if exc.kind=="invalid" else "error"
        record.error=str(exc)
        raise
    return record

@app.get("/api/session")
def session(request: Request):
    sid=require(request)
    with lock:
        active=active_connections.get(sid)
        return {"username":USERNAME,"mode":"live" if active else "demo","conversion":provider.conversion,
                "live_available":bool(connection_sets.get(sid)),"active_connection":active,
                "connection_enabled":PASSWORD!="demo-dashboard" and len(PASSWORD)>=12,"file_import_enabled":PASSWORD!="demo-dashboard" and len(PASSWORD)>=12,"file_available":sid in file_providers}

@app.get("/api/connections")
def list_connections(request: Request):
    sid=require(request)
    with lock:
        return {"active":active_connections.get(sid),"items":[r.public() for r in connection_sets.get(sid,{}).values()]}

@app.post("/api/connections/test")
def test_connection(request: Request,data: ConnectionInput):
    require(request)
    return verify(build_connection(data)).public()

@app.post("/api/connections")
def create_connection(request: Request,data: ConnectionInput):
    sid=require(request)
    record=verify(build_connection(data))
    with lock:
        if sessions.get(sid,0)<=time.time(): raise HTTPException(401,"Session expired.")
        records=connection_sets.setdefault(sid,{})
        if len(records)>=MAX_CONNECTIONS: raise HTTPException(400,"Maximum 10 connections per session.")
        records[record.id]=record
        active_connections[sid]=record.id
    return record.public()

@app.put("/api/connections/{connection_id}")
def replace_connection(request: Request,connection_id: str,data: ConnectionInput):
    sid=require(request)
    old=record_for(sid,connection_id)
    replacement=verify(build_connection(data))
    replacement.id=connection_id
    with lock:
        if connection_sets.get(sid,{}).get(connection_id) is not old: raise HTTPException(409,"Connection changed or removed.")
        connection_sets[sid][connection_id]=replacement
    return replacement.public()

@app.post("/api/connections/{connection_id}/check")
def check_connection(request: Request,connection_id: str):
    sid=require(request)
    record=record_for(sid,connection_id)
    return verify(record).public()

@app.post("/api/connections/{connection_id}/activate")
def activate_connection(request: Request,connection_id: str):
    sid=require(request)
    with lock:
        record=record_for(sid,connection_id)
        active_connections[sid]=connection_id
        return record.public()

@app.delete("/api/connections/{connection_id}")
def delete_connection(request: Request,connection_id: str):
    sid=require(request)
    with lock:
        record_for(sid,connection_id)
        del connection_sets[sid][connection_id]
        if active_connections.get(sid)==connection_id:
            active_connections[sid]=next(iter(connection_sets[sid]),None)
    return {"ok":True}

def require_private_login():
    if PASSWORD=="demo-dashboard" or len(PASSWORD)<12:
        raise HTTPException(403,"Set a unique APP_PASSWORD of at least 12 characters in your local .env before importing private data.")


def import_session(request):
    sid=require(request);require_private_login();return sid


@app.exception_handler(ImportErrorDetail)
def import_error(request,exc):
    return JSONResponse({"detail":str(exc)},status_code=400)


@app.get("/api/import")
def import_info(request:Request):
    sid=import_session(request)
    with lock:
        active=file_providers.get(sid)
        return {"dataset":active.info() if active else None}


@app.post("/api/import/upload")
async def upload_file(request:Request,kind:str):
    sid=import_session(request)
    if kind not in ("csv","xlsx"):raise HTTPException(400,"Only .csv and .xlsx are supported.")
    raw=bytearray()
    async for chunk in request.stream():
        if len(raw)+len(chunk)>MAX_BYTES:raise HTTPException(413,"Maximum file size is 5 MB.")
        raw.extend(chunk)
    if not raw:raise HTTPException(400,"Empty file.")
    raw=bytes(raw)
    names=await run_in_threadpool(get_sheet_names,raw,kind)
    try:
        sheet=await run_in_threadpool(load_sheet,raw,kind,names[0])
        preview=sheet.preview()
    except ImportErrorDetail as exc:
        if kind=="csv" or len(names)==1:raise
        sheet=None
        preview={"sheet":names[0],"error":str(exc)}
    with lock:
        if sessions.get(sid,0)<=time.time():raise HTTPException(401,"Session expired.")
        file_staging[sid]=(raw,kind,names,sheet)
    return {**preview,"sheets":names}


class SheetInput(BaseModel):
    sheet:str=Field(min_length=1,max_length=200)


@app.post("/api/import/sheet")
def change_sheet(request:Request,data:SheetInput):
    sid=import_session(request)
    with lock:stage=file_staging.get(sid)
    if not stage:raise HTTPException(400,"Upload a file first.")
    raw,kind,names,_=stage
    if data.sheet not in names:raise HTTPException(400,"Unknown sheet.")
    sheet=load_sheet(raw,kind,data.sheet)
    with lock:
        if file_staging.get(sid) is not stage:raise HTTPException(409,"Upload changed or removed.")
        file_staging[sid]=(raw,kind,names,sheet)
    return {**sheet.preview(),"sheets":names}


class ImportInput(BaseModel):
    mapping:dict[str,StrictInt]=Field(max_length=11)
    name:str=Field(min_length=1,max_length=80)
    currency:str=Field(pattern=r"^[A-Z]{3}$")
    conversion:str=Field(pattern=r"^[A-Za-z0-9_.-]{1,80}$")
    decimal:str=Field(pattern=r"^(dot|comma)$")
    daily:bool


@app.post("/api/import/commit")
def commit_file(request:Request,data:ImportInput):
    sid=import_session(request)
    if not data.daily:raise HTTPException(400,"Confirm that each row is one campaign/day for a single account and currency.")
    with lock:stage=file_staging.get(sid)
    if not stage or stage[3] is None:raise HTTPException(400,"Upload and map a valid sheet first.")
    name=data.name.strip()
    if not name:raise HTTPException(400,"Enter an account name.")
    new=FileProvider(stage[3],data.mapping,name,data.currency,data.conversion,data.decimal)
    with lock:
        if file_staging.get(sid) is not stage or sessions.get(sid,0)<=time.time():raise HTTPException(409,"Upload changed or session expired.")
        file_providers[sid]=new;file_staging.pop(sid,None)
    return new.info()


@app.delete("/api/import")
def remove_file(request:Request):
    sid=import_session(request)
    with lock:file_providers.pop(sid,None);file_staging.pop(sid,None)
    return {"ok":True}


@app.get("/api/businesses")
def businesses(request: Request, mode: str=MODE, connection_id: str=""):
    sid=require(request)
    return select_provider(mode,sid,connection_id).businesses()

def validated_accounts(business, source):
    if business not in {b["id"] for b in source.businesses()}:
        raise HTTPException(404,"Business not available.")
    return source.accounts(business)

@app.get("/api/accounts")
def accounts(request: Request, business: str, mode: str=MODE, connection_id: str=""):
    sid=require(request)
    return validated_accounts(business, select_provider(mode,sid,connection_id))

def aggregate(rows):
    if not rows:
        values = {k:None for k in ("spend","impressions","clicks","conversions")}
    else:
        values = {}
        for k in ("spend","impressions","clicks","conversions"):
            nums = [r.get(k) for r in rows]
            # A missing component makes the entire total unavailable.
            values[k] = round(sum(nums),2) if all(n is not None for n in nums) else None
    def ratio(a,b,m=1):
        return round(values[a]/values[b]*m,4) if values[a] is not None and values[b] else None
    return dict(values,ctr=ratio("clicks","impressions",100),cpc=ratio("spend","clicks"),cpa=ratio("spend","conversions"))

def analyze(table, daily):
    # Descriptive, deterministic signals. Not AI predictions or causal claims.
    items=[]
    candidates=[c for c in table if c["conversions"] is not None and c["conversions"]>0]
    if candidates:
        winner=max(candidates,key=lambda c:c["conversions"])
        items.append({"title":"Most observed conversions" if any(c["conversions"] is None for c in table) else "Most conversions","body":f'{winner["name"]} recorded {winner["conversions"]:g} conversions.'+(" Some campaigns have unavailable conversion data." if any(c["conversions"] is None for c in table) else ""),"kind":"positive"})
    efficient=[c for c in candidates if c["cpa"] is not None]
    if efficient:
        best=min(efficient,key=lambda c:c["cpa"])
        items.append({"title":"Lowest observed CPA","body":f'{best["name"]} has the lowest recorded CPA. Check conversion volume and attribution before changing budgets.'+(" Some campaigns have unavailable CPA." if any(c["cpa"] is None for c in table) else ""),"kind":"positive"})
    high=[c for c in table if c["spend"] is not None and c["spend"]>0 and c["conversions"]==0]
    if high:
        items.append({"title":"Review conversion tracking","body":f'{len(high)} campaign(s) spent money with zero recorded conversions. Review tracking and objectives before acting.',"kind":"review"})
    sample=[d for d in daily if d["spend"] is not None]
    if len(sample)>=7:
        vals=[d["spend"] for d in sample]
        mean=statistics.mean(vals)
        sd=statistics.pstdev(vals)
        outliers=[d for d in sample if sd>0 and abs(d["spend"]-mean)>2*sd]
        if outliers:
            items.append({"title":"Unusual daily spend","body":", ".join(d["date"] for d in outliers[:5])+" exceeded two standard deviations from the selected-period mean. Investigate context; this is a descriptive heuristic.","kind":"review"})
        else:
            items.append({"title":"Daily spend check","body":"No daily spend observations exceeded two standard deviations from the selected-period mean.","kind":"neutral"})
    if not items:
        items.append({"title":"More data needed","body":"Available observations are insufficient for performance signals. Missing data is not zero.","kind":"neutral"})
    return items

@app.get("/api/report")
def report(request: Request, business: str, account: str, start: dt.date, end: dt.date, campaign: str="", mode: str=MODE, compare: bool=False, connection_id: str=""):
    sid=require(request)
    if start>end or (end-start).days>90 or end>dt.date.today():
        raise HTTPException(400,"Select a valid date range of up to 91 days, ending today or earlier.")
    source = select_provider(mode,sid,connection_id)
    available = validated_accounts(business, source)
    selected = next((a for a in available if a["id"]==account),None)
    if selected is None:
        raise HTTPException(404,"Ad account not available in this business.")
    campaigns, rows = source.report(account,start,end)
    if campaign and campaign not in {c["id"] for c in campaigns}:
        raise HTTPException(404,"Campaign not available.")
    chosen = [c for c in campaigns if not campaign or c["id"]==campaign]
    filtered = [r for r in rows if not campaign or r["campaign_id"]==campaign]
    daily = []
    for i in range((end-start).days+1):
        day = str(start + dt.timedelta(days=i))
        daily.append(dict(date=day,**aggregate([r for r in filtered if r["date"]==day])))
    table = [dict(c,**aggregate([r for r in filtered if r["campaign_id"]==c["id"]])) for c in chosen]
    previous = None
    comparison_error = None
    if compare:
        if start.toordinal() <= (end-start).days+1:
            raise HTTPException(400,"Date range is too early to compare.")
        past_end = start-dt.timedelta(days=1)
        past_start = past_end-(end-start)
        try:
            _, prior_rows = source.report(account,past_start,past_end)
            prior_rows = [r for r in prior_rows if not campaign or r["campaign_id"]==campaign]
            previous = {"start":str(past_start),"end":str(past_end),"kpis":aggregate(prior_rows),
                "validation_warnings":warning_summary(prior_rows),
                "daily":[dict(date=str(past_start+dt.timedelta(days=i)),**aggregate([r for r in prior_rows if r["date"]==str(past_start+dt.timedelta(days=i))])) for i in range((end-start).days+1)]}
        except DataError as exc:
            comparison_error = str(exc)
    if mode=="live":
        with lock:
            key=connection_id or active_connections.get(sid)
            record=connection_sets.get(sid,{}).get(key)
            if record and record.provider is source:
                record.last_sync=time.time()
                if record.state in ("error","unchecked"):
                    record.state="connected"
                    record.error=""
    return {"mode":mode,"currency":selected.get("currency",""),"conversion":source.conversion,
            "account":selected["name"],"start":str(start),"end":str(end),"previous":previous,
            "comparison_error":comparison_error,"insights":analyze(table,daily),
            "validation_warnings":warning_summary(filtered),
            "updated_at":dt.datetime.now(dt.timezone.utc).isoformat(),"campaigns":campaigns,
            "kpis":aggregate(filtered),"daily":daily,
            "table":table,
            "has_data":bool(filtered)}

if __name__=="__main__":
    import uvicorn
    uvicorn.run(app,host="127.0.0.1",port=int(os.getenv("PORT","8000")))
