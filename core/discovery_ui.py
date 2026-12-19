PANEL = """
<section class="panel">
<header><h2>로컬 서비스 탐색</h2><button id="discover">Ringo · Misa · Eyes 찾기</button></header>
<p id="discovery-state" role="status">탐색 결과는 등록 후보입니다. Docker ID를 확인한 뒤 직접 등록하세요.</p>
<div id="discovery-items"></div></section>"""

SCRIPT = """
by("discover").onclick=async()=>{
 const scan=by("discover"), list=by("discovery-items"), note=by("discovery-state");
 scan.disabled=true;
 list.replaceChildren();
 note.textContent="전용 네트워크 탐색 중…";
 try {
  const r=await fetch("/system/discovery",{method:"POST",headers:{"X-CSRF-Token":csrf}});
  if(!r.ok)throw new Error();
  const {state,items}=await r.json();
  note.textContent=({disabled:"탐색 구성으로 실행하세요.",busy:"이미 탐색 중입니다.",
    unavailable:"전용 네트워크를 확인하세요."})[state] || ("발견 "+items.length+"개 · 등록 전 Docker ID와 대상을 확인하세요.");
  for(const item of items) {
    const row=document.createElement("p"), info=document.createElement("span");
    const label={duplicate:"ID 중복",unmanaged:"관리 대상 아님",mismatch:"Docker 정보 불일치",
     known:"등록 이력 있음",incompatible:"규격 불일치",candidate:"등록 가능"};
    const description=item.status==="created" ? item.id+" · Misa · Docker에서 생성됨 · 시작 전" :
       item.name+" ("+item.id+") · "+item.role+" v"+item.version+" · "+item.address;
    info.textContent=description+" · "+label[item.reason]+" ";
    row.append(info);
    if(item.registration){
      const button=document.createElement("button");
      button.textContent="등록 내용 확인";
      button.onclick=()=>{
        by("op").value=String(ops.findIndex(op=>op[1]==="POST"&&op[2]==="/instances"));
        change();
        by("payload").value=JSON.stringify({...item.registration,command_id:""},null,2);
        by("payload").focus();
      };
      row.append(button);
    }
    list.append(row);
  }
 } catch(e) {note.textContent="탐색 실패 · 로그인과 Docker 전용 네트워크를 확인하세요.";}
 finally {scan.disabled=false;}
};
"""
