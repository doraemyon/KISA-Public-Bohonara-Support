"use strict";
(() => {
  const rows=document.getElementById("directory-rows");
  const status=document.getElementById("management-status");
  const filters=document.getElementById("management-filters");
  const more=document.getElementById("directory-more");
  const dialog=document.getElementById("management-dialog");
  const form=document.getElementById("management-dialog-form");
  const confirm=document.getElementById("management-confirm");
  const nameField=document.getElementById("management-name-field");
  const nameInput=document.getElementById("management-name");
  const dialogError=document.getElementById("management-dialog-error");
  const states={pending:"승인 대기",approved:"구독 중",rejected:"거절",revoked:"구독 종료"};
  let csrf="",cursor=0,busy=false,pendingAction=null;
  function message(text,error=false){status.textContent=text;status.dataset.error=String(error);}
  function node(tag,text,className){const element=document.createElement(tag);if(text!==undefined)element.textContent=text;if(className)element.className=className;return element;}
  function date(value){if(!value)return "—";const parsed=new Date(value);return Number.isNaN(parsed.getTime())?"—":new Intl.DateTimeFormat("ko-KR",{timeZone:"Asia/Seoul",dateStyle:"short",timeStyle:"short"}).format(parsed);}
  async function api(path,body){
    const response=await fetch("/dash/api/"+path,{method:body===undefined?"GET":"POST",cache:"no-store",redirect:"error",headers:body===undefined?{}:{"Content-Type":"application/json","X-Management-CSRF":csrf},body:body===undefined?undefined:JSON.stringify(body)});
    if(!response.ok){if([401,403].includes(response.status)){rows.replaceChildren();more.hidden=true;throw new Error("관리자 인증을 다시 확인해 주세요. 페이지를 새로고침하면 로그인할 수 있습니다.");}const result=await response.json().catch(()=>null);throw new Error(result?.error||"요청을 처리하지 못했습니다.");}
    return response.json();
  }
  async function bootstrap(){const data=await api("bootstrap");csrf=data.csrf;let pending=0;
    for(const platform of ["telegram","discord"]){const total=data.counts.find(row=>row.platform===platform&&row.status==="approved")?.count??0;document.getElementById(platform+"-total").textContent=String(total);}
    for(const item of data.counts)if(item.status==="pending")pending+=item.count;document.getElementById("pending-total").textContent=String(pending);
  }
  function showAction(record,action){
    pendingAction={id:record.id,action};dialogError.textContent="";nameField.hidden=action!=="name";nameInput.value=record.applicant_name||"";
    const titles={approve:"가입 신청 승인",reject:"가입 신청 거절",revoke:"알림 구독 해지",name:"성명 보완"};
    document.getElementById("management-dialog-title").textContent=titles[action];
    const person=record.applicant_name||"이름 미보관";const platform=record.platform==="telegram"?"Telegram":"Discord";
    document.getElementById("management-dialog-description").textContent=action==="name"?platform+" 연결에 표시할 성명을 입력해 주세요.":person+" · "+platform+" 연결을 "+({approve:"승인",reject:"거절",revoke:"해지"}[action])+"하시겠습니까?";
    confirm.textContent=action==="name"?"저장":({approve:"승인",reject:"거절",revoke:"구독 해지"}[action]);dialog.showModal();if(action==="name")nameInput.focus();
  }
  function render(records){
    for(const record of records){
      const tr=node("tr");const person=node("td");person.append(node("span",record.applicant_name||"이름 미보관","directory-name"));
      if(record.display_name)person.append(node("span",record.display_name,"directory-detail"));
      if(record.username)person.append(node("span","@"+record.username,"directory-detail"));
      const platform=node("td",record.platform==="telegram"?"Telegram":"Discord");platform.dataset.label="플랫폼";
      platform.append(node("span","사용자 ID: "+record.user_id,"directory-detail"));if(record.channel_id)platform.append(node("span","채널 ID: "+record.channel_id,"directory-detail"));
      const state=node("td");state.dataset.label="상태";const badge=node("span",states[record.status]||record.status,"directory-state");badge.dataset.state=record.status;state.append(badge);
      const dates=node("td",date(record.requested_at));dates.dataset.label="신청·처리일";if(record.decided_at)dates.append(node("span","처리 "+date(record.decided_at),"directory-detail"));if(record.ended_at)dates.append(node("span","종료 "+date(record.ended_at),"directory-detail"));
      const controls=node("td");const actions=node("div",undefined,"directory-actions");
      const add=(action,label)=>{const button=node("button",label,action);button.type="button";button.addEventListener("click",()=>showAction(record,action));actions.append(button);};
      if(record.status==="pending"){add("approve","승인");add("reject","거절");}
      if(record.status==="approved")add("revoke","구독 해지");
      if(!record.ended_at)add("name",record.applicant_name?"성명 수정":"성명 보완");
      controls.append(actions);tr.append(person,platform,state,dates,controls);rows.append(tr);
    }
  }
  async function load(append=false){
    if(busy)return;busy=true;more.disabled=true;message("목록을 불러오고 있습니다.");
    try{const fields=new FormData(filters);const data=await api("query",{platform:fields.get("platform"),status:fields.get("status"),query:fields.get("query"),cursor:append?cursor:0});if(!append)rows.replaceChildren();render(data.records);cursor=data.next;more.hidden=!cursor;message(rows.children.length?String(rows.children.length)+"개 연결을 표시합니다.":"조건에 맞는 신청이나 구독이 없습니다.");}
    catch(error){message(error.message||"목록을 불러오지 못했습니다.",true);}finally{busy=false;more.disabled=false;}
  }
  filters.addEventListener("submit",event=>{event.preventDefault();load();});
  more.addEventListener("click",()=>load(true));
  document.getElementById("refresh-directory").addEventListener("click",async()=>{try{await bootstrap();await load();}catch(error){message(error.message,true);}});
  form.addEventListener("submit",async event=>{
    if(event.submitter?.value==="cancel")return;
    event.preventDefault();if(!pendingAction)return;
    confirm.disabled=true;dialogError.textContent="";
    try{const result=await api("action",{...pendingAction,...(pendingAction.action==="name"?{name:nameInput.value}:{})});dialog.close();pendingAction=null;await bootstrap();await load();message(result.warning||result.message,Boolean(result.warning));}
    catch(error){dialogError.textContent=error.message||"처리하지 못했습니다.";}finally{confirm.disabled=false;}
  });
  window.addEventListener("pageshow",event=>{if(event.persisted)window.location.reload();});
  bootstrap().then(()=>load()).catch(error=>message(error.message||"관리자 인증을 확인해 주세요.",true));
})();
