"""Small same-origin operator UI; bearer service credentials never reach browser JS."""
import hmac
import html
import json
import os
import re
import secrets
import threading
import time
from urllib.parse import parse_qs
from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from .common import authorize

STYLE="""*{box-sizing:border-box}body{margin:0;background:#101923;color:#e6edf4;font:15px system-ui,sans-serif}main{overflow-wrap:anywhere;max-width:1150px;margin:auto;padding:24px}
header{display:flex;align-items:center;justify-content:space-between;gap:12px}h1{font-size:26px}h2{font-size:17px}h3{font-size:15px}
.panel{border:1px solid #34485b;border-radius:12px;background:#172737;padding:18px;margin:16px 0}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:12px}
label{display:block;color:#c9d9e8;margin:8px 0}input,select,textarea{width:100%;background:#0c1520;color:#e6edf4;border:1px solid #557087;border-radius:6px;padding:10px}
button{border:1px solid #71a4b7;background:#254e60;color:white;padding:9px 12px;border-radius:7px;cursor:pointer;margin:4px}button:hover{background:#386c7d}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#0c1520;padding:14px;border-radius:8px;max-height:48vh;overflow:auto}small{color:#b3c5d6}a{color:#96d2ff}"""

# Fixed route definitions. IDs are escaped at use; no arbitrary proxy.
CORE = [
 ("Overview","GET","/readiness",None),("Service list","GET","/instances",None),
 ("Service detail","GET","/instances/{id}",None),("Software version","GET","/instances/{id}/version",None),
 ("Refresh version","POST","/instances/{id}/version/refresh",{}),
 ("Link Ringo backend (read only)","PUT","/instances/{id}/version/backend",{"docker_id":""}),
 ("Register","POST","/instances",{"service_id":"","docker_id":"","service_type":"ringo","command_id":""}),
 ("Start","POST","/instances/{id}/start",{"command_id":""}),("Stop","POST","/instances/{id}/stop",{"command_id":""}),
 ("Restart","POST","/instances/{id}/restart",{"command_id":""}),("Unregister","DELETE","/instances/{id}",{"command_id":""}),
 ("Recovery review","POST","/instances/{id}/reconcile",{"confirm":False}),
 ("Connections","GET","/connections",None),
 ("Set connection","PUT","/connections/{id}",{"command_id":"","ringo_id":None,"video_url":None,"eyes_id":""}),
 ("Disconnect","DELETE","/connections/{id}",{"command_id":""}),
 ("Eyes metrics","GET","/eyes/{id}/metrics",None),("Resource observation","GET","/instances/{id}/observations",None),
 ("Models","GET","/models",None),("Register model","POST","/models",{"id":"","version":"","path":""}),
 ("Audit","GET","/audit",None),("Quarantines","GET","/quarantines",None),
 ("Analysis metadata","GET","/events/analysis",None),("Preview analysis deletion","POST","/events/analysis/delete",{"camera_id":"","confirm":False}),
 ("Confirm analysis deletion","POST","/events/analysis/delete",{"camera_id":"","confirm":True,"expected_count":0}),
 ("Command result","GET","/commands/{id}",None)]
LIGHT = [
 ("Security reviews","GET","/security-reviews",None),("Case advice","GET","/cases/{id}/advice",None),
 ("LLM usage","GET","/llm/usage",None),
 ("Overview","GET","/readiness",None),("Cases","GET","/cases",None),("Case detail","GET","/cases/{id}",None),
 ("Policies","GET","/policies",None),("New policy","POST","/policies",{"allowed_operations":["quarantine","disconnect","release"],"approval_seconds":300,"reason":""}),
 ("Propose containment or release","POST","/cases/{id}/death-note",{"operation":"quarantine","networks":[],"reason":"","recovery_reason":None}),
 ("Death Note record","GET","/death-note/{id}",None),("Approve","POST","/death-note/{id}/approve",{"confirm":False}),
 ("Reject","POST","/death-note/{id}/reject",{}),("Execute approved action","POST","/death-note/{id}/execute",{}),
 ("Close reviewed case","POST","/cases/{id}/close",{"confirm":False,"reason":""})]

class WebSessions:
    def __init__(self,app,role,token):
        self.role=role
        self.token=token
        self.cookie="watari_"+role+"_session"
        self.secure=os.getenv("WATARI_UI_SECURE_COOKIE","false").lower()=="true"
        self.lock=threading.RLock()
        self.sessions={}
        self.attempts={}
        env="WATARI_"+role.upper()+"_WEB_ADMINS"
        raw=os.getenv(env,"")
        self.users=json.loads(raw) if raw else {"admin":token}
        if not isinstance(self.users,dict) or not self.users or len(self.users)>50 or any(
            not re.fullmatch(r"[A-Za-z0-9_.-]{1,48}",u) or not isinstance(v,str) or (raw and len(v)<32)
            for u,v in self.users.items()):
            raise RuntimeError("invalid web administrator configuration")
        self.custom=bool(raw)
        app.add_api_route("/ui/login",self.login_page,methods=["GET"],include_in_schema=False)
        app.add_api_route("/ui/login",self.login,methods=["POST"],include_in_schema=False)
        app.add_api_route("/ui/logout",self.logout,methods=["POST"],include_in_schema=False)
        app.add_api_route("/ui",self.dashboard,methods=["GET"],include_in_schema=False)

    def lookup(self,request):
        key=request.cookies.get(self.cookie,"")
        with self.lock:
            s=self.sessions.get(key)
            if s and s["expires"]>time.monotonic():
                return s
            self.sessions.pop(key,None)
        raise HTTPException(403,"administrator session required")

    def admin(self,request):
        if request.headers.get("authorization"):
            authorize(request,{"admin":self.token},("admin",))
            return self.role+"-admin"
        s=self.lookup(request)
        if s.get("viewer") and request.url.path != "/ui/logout":
            raise HTTPException(403,"administrator required")
        if request.method not in ("GET","HEAD","OPTIONS"):
            if not hmac.compare_digest(request.headers.get("x-csrf-token","").encode(),s["csrf"].encode()):
                raise HTTPException(403,"CSRF check failed")
        return s["actor"]

    def response(self,body,nonce=None):
        csp="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'; connect-src 'self'"
        if nonce: csp+="; script-src 'nonce-"+nonce+"'"
        return HTMLResponse("<!doctype html><html lang='en'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>"+html.escape(self.role)+" | Watari</title><style>"+STYLE+"</style><main>"+body+"</main></html>",
            headers={"Cache-Control":"no-store","Content-Security-Policy":csp,"X-Content-Type-Options":"nosniff","Referrer-Policy":"same-origin"})

    def login_page(self):
        return self.response("<h1>"+html.escape(self.role.upper())+"</h1><section class='panel'><h2>Administrator login</h2><form method='post' action='/ui/login'><label>Username<input name='username' value='admin' autocomplete='username' required></label><label>Password<input type='password' name='password' autocomplete='current-password' required></label><button>Sign in</button></form></section>")

    async def login(self,request:Request):
        # A browser may only submit the form from this origin; localhost remains default deployment.
        origin=request.headers.get("origin")
        if origin and origin!=str(request.base_url).rstrip("/"):
            raise HTTPException(403,"origin check failed")
        if request.headers.get("sec-fetch-site") in ("cross-site","same-site"):
            raise HTTPException(403,"origin check failed")
        if not request.headers.get("content-type","").startswith("application/x-www-form-urlencoded"):
            raise HTTPException(415,"form required")
        content=bytearray()
        async for chunk in request.stream():
            content.extend(chunk)
            if len(content)>4096:
                raise HTTPException(413,"form too large")
        form=parse_qs(content.decode(),max_num_fields=4)
        user=form.get("username",[""])[0]
        password=form.get("password",[""])[0]
        peer=request.client.host if request.client else "unknown"
        now=time.monotonic()
        with self.lock:
            self.attempts={k:v for k,v in self.attempts.items() if now-v[0]<60}
            start,count=self.attempts.get(peer,(now,0))
            if count>=8 or len(self.attempts)>=512:
                raise HTTPException(429,"too many login attempts")
            self.attempts[peer]=(start,count+1)
            viewer=user=="viewer" and bool(getattr(self, "viewer_token", None))
            expected=self.viewer_token if viewer else self.users.get(user)
            if expected is None or not hmac.compare_digest(password.encode(),expected.encode()):
                raise HTTPException(403,"login denied")
            self.sessions={k:v for k,v in self.sessions.items() if v["expires"]>now}
            if len(self.sessions)>=256:
                raise HTTPException(503,"session capacity reached")
            self.attempts.pop(peer,None)
            session=secrets.token_urlsafe(32)
            self.sessions[session]={"viewer":viewer,"actor":(self.role+"-"+user if self.custom else self.role+"-admin"),
                                    "csrf":secrets.token_urlsafe(32),"expires":now+1800}
        response=RedirectResponse("/ui/services" if viewer else "/ui",status_code=303)
        response.set_cookie(self.cookie,session,max_age=1800,httponly=True,samesite="strict",secure=self.secure,path="/")
        return response

    def logout(self,request:Request):
        self.admin(request)
        with self.lock:
            self.sessions.pop(request.cookies.get(self.cookie,""),None)
        response=RedirectResponse("/ui/login",status_code=303)
        response.delete_cookie(self.cookie,path="/")
        return response

    def dashboard(self,request:Request):
        try:
            session=self.lookup(request)
        except HTTPException:
            return RedirectResponse("/ui/login",status_code=303)
        if session.get("viewer"):
            return RedirectResponse("/ui/services", status_code=303)
        if self.role in ("mikami", "matsuda"):
            from .review_ui import render
            return render(self, session)
        operations=CORE if self.role=="core" else LIGHT
        if getattr(self, "governed", False):
            operations = [op for op in LIGHT if op[0] not in ("Approve", "Reject", "Execute approved action")]
            operations += [("Autonomous observations", "GET", "/autonomy", None),
                           ("Forward pending action to Mikami", "POST", "/death-note/{id}/forward", {})]
        options="".join(f"<option value='{i}'>{html.escape(op[0])}</option>" for i,op in enumerate(operations))
        nonce=secrets.token_urlsafe(20)
        # JSON contains only static route definitions and a per-session CSRF nonce. Use textContent for all data.
        ops=json.dumps(operations).replace("<","\\u003c")
        services = '<a href="/ui/services">시스템 설정 · 보안 서비스 →</a>' if getattr(self,"optional",False) else ""
        panel = script = ""
        if getattr(self, "optional", False):
            from core.discovery_ui import PANEL, SCRIPT
            panel, script = PANEL, SCRIPT
        csrf=json.dumps(session["csrf"])
        return self.response(f"""<header><div><h1>Watari / {html.escape(self.role.title())}</h1><small>{html.escape(session['actor'])} · local administration</small></div>{services}<button id="logout">Sign out</button></header>
{panel}<section class="panel"><h2>Operation and review</h2><div class="grid"><div><label>Operation<select id="op">{options}</select></label><label>Service / case / command ID<input id="target" placeholder="Exact registered ID"></label><button id="run">Run / refresh</button><small id="method"></small></div>
<div><label>Request details<textarea id="payload" rows="7" spellcheck="false"></textarea></label><small>Mutation requests require confirmation. Security execution also requires a separate approved Light action.</small></div></div></section>
<section class="panel"><h2>Result</h2><p id="status" aria-live="polite">Choose a read operation.</p><pre id="result"></pre></section>
<script nonce="{nonce}">
const ops={ops},csrf={csrf}; const by=id=>document.getElementById(id);
function selected(){{return ops[Number(by('op').value)];}}
function change(){{let [name,method,path,body]=selected();by('method').textContent=method+' '+path;by('payload').value=body===null?'':JSON.stringify(body,null,2);by('target').disabled=!path.includes('{{id}}');by('payload').disabled=body===null;}}
by('op').onchange=change;change();
{script}
by('run').onclick=async()=>{{let [name,method,path,body]=selected();let target=by('target').value.trim();
if(path.includes('{{id}}')){{if(!target){{by('status').textContent='ID required';return;}}path=path.replace('{{id}}',encodeURIComponent(target));}}
let data;
try{{if(body!==null){{data=JSON.parse(by('payload').value);if(data.command_id==='')data.command_id=crypto.randomUUID?crypto.randomUUID():String(Date.now())+'-'+Math.random().toString(16).slice(2);}}
if(method!=='GET'&&!confirm(name+'? Check target and exact scope before continuing.'))return;
by('run').disabled=true;by('status').textContent='Requesting…';
const response=await fetch(path,{{method,credentials:'same-origin',headers:{{'Content-Type':'application/json','X-CSRF-Token':csrf}},body:body===null?undefined:JSON.stringify(data)}});
const value=await response.json();by('status').textContent=(response.ok?'Response':'Request rejected')+' · HTTP '+response.status;by('result').textContent=JSON.stringify(value,null,2);
}}catch(e){{by('status').textContent='Invalid request or unavailable service';}}finally{{by('run').disabled=false;}}}};
by('logout').onclick=async()=>{{await fetch('/ui/logout',{{method:'POST',headers:{{'X-CSRF-Token':csrf}}}});location.href='/ui/login';}};
</script>""",nonce)
