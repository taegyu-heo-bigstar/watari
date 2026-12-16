"""Shared same-origin review console. Dynamic values are inserted as text only."""
import json
import secrets


def render(ui, session):
    nonce = secrets.token_urlsafe(20)
    mikami = ui.role == "mikami"
    title = "Mikami · 확인집행" if mikami else "Matsuda · 자율 권한 감독"
    states = (["PENDING", "APPROVED", "DISPATCHING", "REQUEST_EVIDENCE", "REJECTED", "EXPIRED",
               "SUCCEEDED", "FAILED", "UNKNOWN"] if mikami else
              ["NORMAL", "OBSERVING", "CONCERNED", "RESTRICTED", "SUSPENDED"])
    options = "".join(f"<option>{s}</option>" for s in states)
    body = f"""
<header><h1>{title}</h1><button id="logout">로그아웃</button></header>
<p id="summary"></p>
<section class="panel">
<div class="grid"><label>상태<select id="filter"><option value="">전체</option>{options}</select></label>
<label>사건 또는 검토 ID<input id="id" autocomplete="off"></label></div>
<button id="refresh">목록 새로고침</button><button id="next" hidden>다음 50건</button>
<button id="open">ID로 조회</button><div id="list"></div></section>
<p id="notice" role="status"></p>
<section class="panel" id="detail" hidden>
<h2 id="heading"></h2><div id="facts"></div>
<details><summary>원장 · 근거 · 변경 이력</summary><pre id="raw"></pre></details>
<label>검토 사유 또는 복권 원인<textarea id="reason" rows="2" maxlength="512"></textarea></label>
<div id="restore" hidden><label>시정 조치<input id="fix"></label><label>시험 참조<input id="test"></label></div>
<div id="buttons"></div></section>
<script nonce="{nonce}">
const csrf={json.dumps(session["csrf"])}, mk={json.dumps(mikami)};
"""
    return ui.response(body + SCRIPT, nonce)


SCRIPT = """
const $=id=>document.getElementById(id), base=mk?'/reviews':'/oversight';
let cursor=0, busy=false;
function button(node,label,fn){
  const b=document.createElement('button'); b.textContent=label;
  b.onclick=()=>run(fn); node.append(b);
}
async function run(fn){
  if(busy)return;
  busy=true; $('notice').textContent='확인 중…';
  try{ await fn(); $('notice').textContent=''; }
  catch(e){ $('notice').textContent=e.message; }
  finally{ busy=false; }
}
async function api(path,data){
  const res=await fetch(path,{method:data?'POST':'GET',credentials:'same-origin',
    headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:data?JSON.stringify(data):undefined});
  if(!res.ok)throw Error('HTTP '+res.status+' · '+(res.status===409?'상태가 변경되었거나 기한이 지났습니다. 상세를 다시 조회하세요.':
    res.status===403?'로그인 및 권한을 확인하세요.':'요청을 확인하지 못했습니다. 재실행 전에 원장을 조회하세요.'));
  return res.json();
}
async function list(offset=0){
  const data=await api(base+'?cursor='+offset+($('filter').value?'&state='+$('filter').value:''));
  $('list').replaceChildren(); cursor=data.next_cursor; $('next').hidden=!cursor;
  $('summary').textContent=mk?'승인 후 별도로 실행합니다. 대상과 영향 범위를 확인하세요.':
    'Light 권한 '+data.authority.state+' · 세대 '+data.authority.epoch+' · '+new Date(data.authority.observed_at*1000).toLocaleString();
  for(const row of data.items){
    const id=row.review_id||row.oversight_id;
    button($('list'),row.target_id+' · '+row.state+' · '+id.slice(0,14),()=>detail(id));
  }
  if(!data.items.length)$('list').textContent='조건에 맞는 항목이 없습니다.';
}
async function detail(id){
  if(!/^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$/.test(id))throw Error('ID를 확인하세요.');
  $('detail').hidden=true;
  const path=base+'/'+id, row=await api(path), p=row.proposal;
  $('id').value=id; $('heading').textContent=row.state+' · '+(row.target_id||p.target_id);
  $('reason').value=''; $('fix').value=''; $('test').value='';
  $('raw').textContent=JSON.stringify(row,null,2);
  $('facts').replaceChildren(); $('buttons').replaceChildren(); $('restore').hidden=true;
  function line(name,value){
    const el=document.createElement('p'); el.textContent=name+' · '+value; $('facts').append(el);
  }
  line('명령',p.command_id); line('정책',p.policy_version);
  const note=()=>$('reason').value.trim();
  function action(label,op,make){
    button($('buttons'),label,async()=>{
      const payload=make();
      if(op!=='reconcile' && (op!=='dispatch' && !note()))throw Error('검토 사유를 입력하세요.');
      if(!confirm(label+' · '+id+' · 대상과 근거를 확인하셨습니까?'))return;
      await api(path+'/'+op,payload); await detail(id); await list();
    });
  }
  if(mk){
    line('동작',p.scope.operation); line('Docker ID',p.scope.docker_id);
    line('영향받는 Misa',p.scope.affected.join(', ')||'없음');
    line('네트워크',p.scope.networks.join(', ')||'없음');
    line('조치 사유',p.reason); line('복구 계획',p.recovery_plan);
    if(row.expires_at)line('승인 만료',new Date(row.expires_at*1000).toLocaleString());
    if(row.state==='PENDING'){
      for(const [label,decision] of [['증거 보완 요청','REQUEST_EVIDENCE'],['거절','REJECT'],['승인','APPROVE']])
        action(label,'decision',()=>({decision,revision:row.revision,reason:note(),confirm:true}));
    }
    if(row.state==='APPROVED')action('승인된 조치 실행','dispatch',()=>({revision:row.revision,confirm:true}));
    if(row.state==='DISPATCHING'||(!row.synced&&row.state!=='PENDING'))
      action('원장 대조 및 기록 동기화','reconcile',()=>({}));
  }else{
    line('실제 권한',row.authority.state); line('관측 결과',row.ledger?.status||'미확인');
    for(const e of row.evidence)line(e.source+' · '+e.origin,(e.contrary?'반대 근거 · ':'')+e.reference);
    if(row.assessments.some(a=>a.transition&&!a.receipt))action('권한 요청 대조','reconcile',()=>({}));
    else{
      if(row.authority.state!=='SUSPENDED')action('근거 재평가','review',()=>({revision:row.revision,reason:note()}));
      if(['RESTRICTED','SUSPENDED'].includes(row.state)){
        $('restore').hidden=false;
        action('관리자 복권 검토','reinstate',()=>({expected_epoch:row.authority.epoch,cause:note(),
          correction:$('fix').value.trim(),test_ref:$('test').value.trim(),confirm:true}));
      }
    }
  }
  $('detail').hidden=false;
}
$('filter').onchange=$('refresh').onclick=()=>run(()=>list());
$('next').onclick=()=>run(()=>list(cursor));
$('open').onclick=()=>run(()=>detail($('id').value.trim()));
$('logout').onclick=()=>run(async()=>{await api('/ui/logout',{}).catch(()=>{}); location.href='/ui/login';});
run(()=>list());
</script>
"""
