"""Core is the only browser-facing client of the optional service controller."""
import json
import secrets

from fastapi import HTTPException, Request
from fastapi.responses import RedirectResponse

from watari_common.common import authorize


def install(app, ui, runtime, tokens):
    ui.optional = True
    ui.viewer_token = tokens.get("viewer")
    if ui.viewer_token and "viewer" in ui.users:
        raise ValueError("viewer username is reserved")

    @app.get("/system/services")
    def services(request: Request):
        if request.headers.get("authorization"):
            authorize(request,tokens,("admin","viewer"))
        else:
            ui.lookup(request)
        return runtime.call("GET","/system/services")

    @app.post("/system/services/plan")
    def plan(request: Request, body: dict):
        return runtime.call("POST","/system/services/plan",{**body, "actor":ui.admin(request)})

    @app.post("/system/services/apply")
    def apply(request: Request, body: dict):
        return runtime.call("POST","/system/services/apply",{**body, "actor":ui.admin(request)})

    @app.get("/ui/services")
    def page(request: Request):
        try:
            session = ui.lookup(request)
        except HTTPException:
            return RedirectResponse("/ui/login", status_code=303)
        nonce = secrets.token_urlsafe(20)
        return ui.response(PAGE.replace("$viewer",json.dumps(session.get("viewer",False))).replace("$nonce",nonce).replace("$csrf",json.dumps(session["csrf"])),nonce)


PAGE = """
<style>
main{max-width:1030px}header{margin:22px 0 28px}h1{margin:8px 0}h2{margin:0 0 12px}
a{text-decoration:none}article{display:grid;grid-template-columns:1fr auto;align-items:center;
gap:10px 16px;padding:18px 0;border-top:1px solid #354959}
article:last-child{padding-bottom:0}article span{display:block;color:#b6c9da;margin-top:5px;font-size:14px}
article strong{font-size:17px}article label{display:flex;align-items:center;gap:10px;margin:0}
input[type=checkbox]{accent-color:#5de1c5;width:19px;height:19px;margin:0;cursor:pointer}
button:disabled{opacity:.5;cursor:default}.save{background:#6ee0ce;color:#082823;font-weight:700}
small{line-height:1.6}.good{color:#78e2cb}.warn{color:#ffd082}
#preview{border-color:#c5a160}p{white-space:pre-wrap;line-height:1.65;margin:10px 0}
#notice:empty{display:none}.grid{grid-template-columns:minmax(0,1.65fr) minmax(0,1fr);gap:20px}
.grid .panel{margin-top:0}label.restore{display:flex;gap:9px;align-items:center}
@media(max-width:740px){.grid{grid-template-columns:1fr}main{padding:14px}article{gap:6px}header{flex-wrap:wrap}}
</style>
<header><div><a id="home" href="/ui">← Watari Core</a><h1>보안 서비스</h1>
<small>필수 서비스는 유지하고, 필요한 보안 서비스를 선택하세요.</small></div>
<button id="reload">상태 새로고침</button></header>
<p role="status" id="notice" class="warn"></p>
<div class="grid"><div><section class="panel">
<h2>실행 설정</h2><article><div><strong>Watari Core · Kira Task Force</strong>
<span>영상 서비스 관리 · 명령 검증 및 실행</span></div><b class="good">필수</b></article>
<div id="roles"></div></section>
<section class="panel"><label class="restore"><input type="checkbox" id="restore">Runtime 재시작 시 선택한 서비스 복원</label>
<p id="impact"></p><button class="save" id="plan" disabled>변경 내용 확인</button></section>
<section id="preview" class="panel" hidden><h2>적용 전 확인</h2><p id="changes"></p>
<button id="cancel">취소</button><button id="apply" class="save">확인하고 적용</button></section>
</div><aside>
<section class="panel"><h2>집행 권한</h2><p id="permissions"></p><small>서비스를 다시 켜도 기존 격리와 Light 권한 제한은 유지됩니다.</small></section>
<section class="panel"><h2>Ryuzaki 최근 보고</h2><p id="summary"></p></section>
<section class="panel"><h2>최근 변경</h2><p id="audit"></p><small id="revision"></small></section>
</aside></div>
<script nonce="$nonce">
const $=id=>document.getElementById(id);
const viewer=$viewer;
if(viewer){
 $('home').textContent='조회 전용 · 로그아웃';
 $('home').onclick=async e=>{e.preventDefault();await fetch('/ui/logout',{method:'POST',headers:{'X-CSRF-Token':$csrf}});location.href='/ui/login'};
 $('plan').hidden=true;
}
const titles={ryuzaki:'Ryuzaki',light:'Light',mikami:'Mikami',matsuda:'Matsuda'};
const descriptions={ryuzaki:'규칙 검사 · 조사 및 정기 보안 검토',light:'사건 분석 · 대응 제안',
mikami:'관리자 검토 · 승인 후 확인집행',matsuda:'Light 자율 관측 감독 · 권한 제한'};
const needs={ryuzaki:[],light:['ryuzaki'],mikami:['ryuzaki','light'],matsuda:['ryuzaki','light']};
const states={ready:'실행 중',unavailable:'준비 실패',absent:'미생성',stopped:'중지됨',unknown:'확인 필요'};
const keys=Object.keys(titles), names=a=>a.map(k=>titles[k]).join(', ')||'없음';
const date=t=>t?new Date(t*1000).toLocaleString('ko-KR'):'—';
let data,request,busy=false;
function put(id,v){$(id).textContent=v}
async function api(path,body){
 const r=await fetch('/system/services'+path,{method:body?'POST':'GET',cache:'no-store',
 headers:{'Content-Type':'application/json','X-CSRF-Token':$csrf},body:body?JSON.stringify(body):undefined});
 if(!r.ok) throw new Error(({403:'로그인과 관리자 권한을 확인하세요.',409:'설정 변경 또는 미결 명령이 있습니다. 상태를 새로고침하고 원장을 확인하세요.',
 422:'선택 항목과 실행 조건을 확인하세요.'})[r.status]||'응답을 확인하지 못했습니다. 상태와 최근 변경을 확인하세요.');
 return r.json()
}
for(const k of keys){
 const row=document.createElement('article');
 row.innerHTML='<div><strong>'+titles[k]+'</strong><span>'+descriptions[k]+'</span><span id="status-'+k+'"></span></div>'+
 '<label><input type="checkbox" id="'+k+'" aria-label="'+titles[k]+' 실행"><b id="value-'+k+'"></b></label>';
 $('roles').append(row);
 $(k).onchange=()=>{
  if($(k).checked) needs[k].forEach(p=>$(p).checked=true);
  else keys.filter(p=>needs[p].includes(k)).forEach(p=>$(p).checked=false);
  changed()
 }
}
const target=()=>keys.filter(k=>$(k).checked);
function changed(){
 $('preview').hidden=true;request=null;
 for(const k of keys)put('value-'+k,$(k).checked?'켬':'끔');
 const list=target();
 put('impact','선택 '+list.length+'개 · 전체 '+(list.length+2)+'개 실행 예정');
}
$('restore').onchange=changed;
function render(){
 for(const k of keys){
  $(k).checked=data.enabled.includes(k);
  put('status-'+k,states[data.actual[k]]+' · 설정 '+($(k).checked?'켬':'끔'));
  $('status-'+k).className=data.actual[k]==='ready'?'good':'';
 }
 $('restore').checked=data.restore;changed();
 const ready=k=>data.authorized.includes(k)&&data.actual[k]==='ready'&&needs[k].every(p=>data.actual[p]==='ready');
 const a=data.authority;
 put('permissions','확인집행   '+(ready('mikami')?'Mikami 승인 필요':'잠김 · Mikami 필요')+
 '\\n자율 관측   '+(ready('matsuda')&&a.state==='NORMAL'?'Matsuda 감독 중':'잠김')+'\\nLight   '+a.state+' · 권한 세대 '+a.epoch);
 const s=data.summary,r=s.review;
 put('summary',(ready('ryuzaki')?'현재 감시 중':'감시 중지 · 마지막 기록')+'\\n'+
 (r?date(r.checked_at)+' · '+r.status+'\\n'+(r.focus||'')+' '+(r.priority||''):'정기 검토 기록 없음')+
 '\\n전달 대기 '+(s.pending||0)+'건\\n'+(s.reports||[]).map(v=>date(v.at)+' · '+v.target+' · '+v.severity+' · '+v.delivery).join('\\n'));
 put('audit',data.recent.map(row=>date(row.created)+' · '+row.actor+'\\n'+
  (row.result?JSON.parse(row.result).result:'진행 중')).join('\\n')||'변경 이력이 없습니다.');
 if(s.saturated) put('notice','보고 대기열이 가득 찼습니다. Light와 전달 상태를 확인하세요.');
 put('revision','설정 세대 '+data.revision+' · '+date(data.changed));
 if(data.result==='RECOVERY_REQUIRED')put('notice','복구 대기 · 실제 상태와 최근 변경을 확인하고 다시 적용하세요.');
}
async function run(task){
 if(busy)return; busy=true;put('notice','요청을 처리하고 있습니다…');
 document.querySelectorAll('input,button').forEach(x=>x.disabled=true);
 try{await task();if($('notice').textContent==='요청을 처리하고 있습니다…')put('notice','')}
 catch(e){put('notice',e.message)}
 finally{busy=false;document.querySelectorAll('input,button').forEach(x=>x.disabled=viewer&&x.id!=='reload');$('plan').disabled=viewer||!data||data.busy}
}
async function load(){data=await api('');render()}
$('reload').onclick=()=>run(load);
$('cancel').onclick=changed;
$('plan').onclick=()=>run(async()=>{
 const selection={enabled:target(),revision:data.revision,restore:$('restore').checked};
 const p=await api('/plan',selection);
 request={...selection,request_id:crypto.randomUUID(),confirmation:p.confirmation};
 const warnings=['기동   '+names(p.start),'중지   '+names(p.stop),'재시작 시 복원   '+(p.restore?'켬':'끔'),
 '공개 보안 권고 조회   '+(p.scheduled?'켬 · 한국 시간 06시·18시':'끔'),'외부 모델 설정   '+names(p.external)];
 if(p.quarantines) warnings.push('격리 '+p.quarantines+'건 유지 · 해제하려면 Mikami 확인집행이 필요합니다.');
 if(p.stop.includes('mikami'))warnings.push('Mikami 검토 대기 '+(p.pending?.pending||0)+'건 · 승인 '+(p.pending?.approved||0)+'건');
 if(p.unknown_commands||p.pending?.dispatching||!p.pending)warnings.push('결과 미확인 명령 또는 조회 실패 · 원장 대조가 필요합니다.');
 put('changes',warnings.join('\\n'));$('preview').hidden=false;$('preview').scrollIntoView({block:'nearest'});
});
$('apply').onclick=()=>run(async()=>{
 if(!request)return;
 const r=await api('/apply',request);
 await load();put('notice',r.result==='APPLIED'?'설정을 적용했습니다.':'복구 대기 · '+(titles[r.failed]||'서비스')+' 준비 상태와 호스트 포트를 확인하세요.');
});
run(load);
</script>"""
