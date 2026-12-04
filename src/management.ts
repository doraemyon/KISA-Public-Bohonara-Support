import { parseApplicantName, decideApplication, applicationDecisionLabel } from "./applications";
import { publicSiteUrl, maxSubscribers } from "./config";
import { removeStoredWebhook } from "./discord";
import { managementIdentity } from "./management-access";
import { applicationReceipt, editTelegramMessage } from "./telegram";
import { renderSiteHeader, SITE_SHELL_STYLESHEET } from "./site-header";
import type { Env } from "./types";

type RecordRow = {
 id:number; platform:"telegram"|"discord"; source_id:string; user_id:string; channel_id:string|null;
 applicant_name:string|null; display_name:string|null; username:string|null;
 status:string; requested_at:string; decided_at:string|null; ended_at:string|null;
};
const COLUMNS = "id,platform,source_id,user_id,channel_id,applicant_name,display_name,username,status,requested_at,decided_at,ended_at";
function headers(type:string) {
 return {"Content-Type":type+"; charset=utf-8","Cache-Control":"private, no-store","Vary":"Cf-Access-Jwt-Assertion, Cookie",
 "Content-Security-Policy":"default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
 "Referrer-Policy":"no-referrer","X-Content-Type-Options":"nosniff","X-Frame-Options":"DENY","X-Robots-Tag":"noindex, nofollow, noarchive","Strict-Transport-Security":"max-age=31536000"};
}
function json(value:unknown,status=200) { return new Response(JSON.stringify(value),{status,headers:headers("application/json")}); }
async function payload(request:Request):Promise<Record<string,unknown>|null> {
 if(request.headers.get("Content-Type")?.split(";")[0].trim()!=="application/json") return null;
 const reader=request.body?.getReader(); if(!reader) return null;
 let size=0,body=""; const decoder=new TextDecoder();
 while(true){const part=await reader.read();if(part.done)break;size+=part.value.byteLength;
 if(size>4096){await reader.cancel();return null;}body+=decoder.decode(part.value,{stream:true});}
 try{const value=JSON.parse(body+decoder.decode());return value&&typeof value==="object"&&!Array.isArray(value)?value:null;}catch{return null;}
}
function page():string {
 return `<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
 <title>구독 관리 · 보호나라 보안공지 알리미</title><link rel="icon" href="/assets/notice-icon.png">${SITE_SHELL_STYLESHEET}
 <link rel="stylesheet" href="/assets/management.css"><script src="/assets/management.js" defer></script></head><body>
 ${renderSiteHeader("구독 관리", "/dash", {link:"archive"})}
 <main class="management-shell"><header class="management-heading"><div><p class="management-eyebrow">관리자 전용</p><h1>신청 및 구독 관리</h1><p>신청을 검토하고 플랫폼별 알림 구독을 관리합니다.</p></div>
 <a class="management-link" href="/cdn-cgi/access/logout">로그아웃</a></header>
 <section class="management-stats" aria-label="구독 현황"><div><span>Telegram 구독</span><strong id="telegram-total">—</strong></div><div><span>Discord 구독</span><strong id="discord-total">—</strong></div><div><span>승인 대기</span><strong id="pending-total">—</strong></div></section>
 <form id="management-filters" class="management-filters"><label>플랫폼<select name="platform"><option value="all">전체 플랫폼</option><option value="telegram">Telegram</option><option value="discord">Discord</option></select></label>
 <label>상태<select name="status"><option value="all">전체 상태</option><option value="pending">승인 대기</option><option value="approved">구독 중</option><option value="rejected">거절</option><option value="revoked">구독 종료</option></select></label>
 <label class="management-search">검색<input name="query" type="search" maxlength="100" placeholder="이름 또는 플랫폼 ID" autocomplete="off"></label><button type="submit">검색</button><button id="refresh-directory" type="button">새로고침</button></form>
 <p class="management-note">구독 연결별로 표시합니다. 예전에 삭제된 이름은 ‘이름 미보관’으로 표시되며, 관리자가 보완할 수 있습니다. 종료된 신청의 성명·프로필은 30일 후 삭제됩니다.</p>
 <p id="management-status" role="status" aria-live="polite">목록을 불러오고 있습니다.</p>
 <div class="management-table-wrap"><table><thead><tr><th>신청자</th><th>플랫폼</th><th>상태</th><th>신청·처리일</th><th>관리</th></tr></thead><tbody id="directory-rows"></tbody></table></div>
 <button class="management-more" id="directory-more" type="button" hidden>이전 신청 더 보기</button>
 <dialog id="management-dialog"><form method="dialog" id="management-dialog-form"><h2 id="management-dialog-title"></h2><p id="management-dialog-description"></p>
 <label id="management-name-field" hidden>성명<input id="management-name" maxlength="48" autocomplete="off"></label><p id="management-dialog-error" role="alert"></p>
 <div class="management-dialog-actions"><button value="cancel">취소</button><button value="confirm" id="management-confirm">확인</button></div></form></dialog>
 </main></body></html>`;
}
async function list(env:Env,body:Record<string,unknown>) {
 const platform=body.platform??"all",status=body.status??"all",query=body.query??"",cursor=body.cursor??0;
 if(!["all","telegram","discord"].includes(String(platform))||!["all","pending","approved","rejected","revoked"].includes(String(status))||typeof query!=="string"||query.length>100||!Number.isSafeInteger(cursor)||Number(cursor)<0)return json({error:"검색 조건을 확인해 주세요."},400);
 const terms=["1=1"],values:(string|number)[]=[];
 const bind=(value:string|number)=>{values.push(value);return "?"+values.length;};
 if(platform!=="all")terms.push("platform="+bind(String(platform)));
 if(status!=="all")terms.push("status="+bind(String(status)));
 if(Number(cursor)>0)terms.push("id<"+bind(Number(cursor)));
 if(query.trim()){const marker=bind("%"+query.trim().replace(/[\\%_]/g,"\\$&")+"%");terms.push(`(COALESCE(applicant_name,'') LIKE ${marker} ESCAPE '\\' OR user_id LIKE ${marker} ESCAPE '\\' OR COALESCE(display_name,'') LIKE ${marker} ESCAPE '\\')`);}
 const rows=await env.DB.prepare(`SELECT ${COLUMNS} FROM directory_records WHERE ${terms.join(" AND ")} ORDER BY id DESC LIMIT 101`).bind(...values).all<RecordRow>();
 const visible=rows.results.slice(0,100);return json({records:visible,next:rows.results.length>100?visible.at(-1)!.id:0});
}
async function receipt(env:Env,row:RecordRow,result:string,messageId:number|null) {
 if(!messageId) return;
 const details=row.platform==="telegram"
 ? `[KISA 알림 봇 가입 신청]\n성명: ${row.applicant_name??"이름 미보관"}\n표시 이름: ${row.display_name??"없음"}\nTelegram 사용자명: ${row.username??"없음"}\nChat ID: ${row.user_id}\n신청 시각: ${row.requested_at}`
 : `[Discord 알림 구독 신청]\n신청 번호: ${row.source_id}\n성명: ${row.applicant_name??"이름 미보관"}\nDiscord 사용자 ID: ${row.user_id}\n접수: ${row.requested_at}`;
 await editTelegramMessage(env,env.ADMIN_TELEGRAM_USER_ID,messageId,applicationReceipt(details,details,result));
}
async function action(env:Env,body:Record<string,unknown>,actor:string) {
 if(!Number.isSafeInteger(body.id)||Number(body.id)<1||!["approve","reject","revoke","name"].includes(String(body.action)))return json({error:"요청을 확인해 주세요."},400);
 const row=await env.DB.prepare(`SELECT ${COLUMNS} FROM directory_records WHERE id=?1`).bind(body.id).first<RecordRow>();
 if(!row)return json({error:"신청 기록을 찾을 수 없습니다."},404);
 const now=new Date().toISOString();let label="처리했습니다.",warning="";
 if(body.action==="name") {
  const name=typeof body.name==="string"?parseApplicantName(body.name.trim().split(/\s+/)):null;
  if(!name)return json({error:"성명을 2~48자로 입력해 주세요."},400);
  if(row.ended_at)return json({error:"종료된 신청의 이름은 추가 보관하지 않습니다."},409);
  if (row.status === "pending") {
   if (row.platform === "telegram") await env.DB.prepare("UPDATE applications SET applicant_name=?1 WHERE chat_id=?2 AND status='pending'").bind(name,row.source_id).run();
   else await env.DB.prepare("UPDATE discord_webhook_subscriptions SET applicant_name=?1 WHERE id=?2 AND approved_at IS NULL").bind(name,Number(row.source_id)).run();
  }
  const saved=await env.DB.prepare("UPDATE directory_records SET applicant_name=?1 WHERE id=?2 AND ended_at IS NULL").bind(name,row.id).run();
  if(saved.meta.changes!==1)return json({error:"신청 상태가 변경됐습니다. 목록을 새로고침해 주세요."},409);
  label="이름을 저장했습니다.";
 } else if(body.action==="revoke") {
  if(row.status!=="approved")return json({error:"현재 구독 중인 연결이 아닙니다."},409);
  if(row.platform==="telegram") {
   await env.DB.batch([env.DB.prepare("DELETE FROM subscribers WHERE chat_id=?1").bind(row.source_id),
    env.DB.prepare("UPDATE applications SET status='rejected',decided_at=?1,display_name='',username=NULL,applicant_name=NULL,solution_account=NULL WHERE chat_id=?2").bind(now,row.source_id),
    env.DB.prepare("UPDATE directory_records SET status='revoked',ended_at=?1 WHERE id=?2").bind(now,row.id)]);
   // Keep canonical removal and the final revoked state in the same transaction.
  } else {
   const removed=await env.DB.prepare("DELETE FROM discord_webhook_subscriptions WHERE id=?1 RETURNING sealed_webhook").bind(Number(row.source_id)).first<{sealed_webhook:string}>();
   if(removed&&!await removeStoredWebhook(env,removed.sealed_webhook))warning="알림 구독은 해지했습니다. Discord 웹후크 정리는 완료되지 않았습니다.";
  } label="구독을 해지했습니다.";
 } else {
  if(row.status!=="pending")return json({error:"이미 처리된 신청입니다. 목록을 새로고침해 주세요."},409);
  const table=row.platform==="telegram"?"applications":"discord_webhook_subscriptions";
  const column=row.platform==="telegram"?"chat_id":"id";
  const message=await env.DB.prepare(`SELECT admin_message_id FROM ${table} WHERE ${column}=?1`).bind(row.platform==="telegram"?row.source_id:Number(row.source_id)).first<{admin_message_id:number|null}>();
  if(row.platform==="telegram") {
   const result=await decideApplication(env,row.source_id,body.action==="approve"?"approve":"reject");
   if(!["approved","rejected","unavailable"].includes(result))return json({error:applicationDecisionLabel(result)},409);
   label=applicationDecisionLabel(result);
  } else if(body.action==="approve") {
   const result=await env.DB.prepare("UPDATE discord_webhook_subscriptions SET approved_at=?1,name=NULL,applicant_name=NULL WHERE id=?2 AND approved_at IS NULL AND applicant_name IS NOT NULL AND (SELECT COUNT(*) FROM discord_webhook_subscriptions WHERE approved_at IS NOT NULL)<?3")
    .bind(now,Number(row.source_id),maxSubscribers(env)).run();
   if((result.meta.changes??0)<1)return json({error:"이미 처리됐거나 구독 한도에 도달했습니다."},409);label="승인 완료";
  } else {
   const removed=await env.DB.prepare("DELETE FROM discord_webhook_subscriptions WHERE id=?1 AND approved_at IS NULL RETURNING sealed_webhook").bind(Number(row.source_id)).first<{sealed_webhook:string}>();
   if(!removed)return json({error:"이미 처리된 신청입니다."},409);
   if(!await removeStoredWebhook(env,removed.sealed_webhook))warning="신청은 거절했습니다. Discord 웹후크 정리는 완료되지 않았습니다.";label="거절 완료";
  }
  try{await receipt(env,row,label,message?.admin_message_id??null);}catch{warning="신청 처리는 완료했습니다. 관리자 Telegram 메시지 갱신은 완료되지 않았습니다.";}
 }
 await env.DB.prepare("INSERT INTO management_audit(record_id,action,actor,created_at) VALUES(?1,?2,?3,?4)").bind(row.id,String(body.action),actor,now).run();
 return json({ok:true,message:label,warning});
}
async function managementRequest(request:Request,env:Env,ctx:ExecutionContext):Promise<Response> {
 const url=new URL(request.url),site=publicSiteUrl(env);
 if(!site||url.origin!==site.origin||env.MANAGEMENT_ENABLED!=="true"||!env.MANAGEMENT_ADMIN_EMAIL)return new Response("Not found",{status:404,headers:headers("text/plain")});
 const identity=await managementIdentity(request,env,ctx);
 if(!identity)return new Response("관리자 인증이 필요합니다.",{status:401,headers:headers("text/plain")});
 if(request.method==="GET"&&(url.pathname==="/dash"||url.pathname==="/dash/"))return new Response(page(),{headers:headers("text/html")});
 if(request.method==="GET"&&url.pathname==="/dash/api/bootstrap"){
  const counts=await env.DB.prepare("SELECT platform,status,COUNT(*) AS count FROM directory_records GROUP BY platform,status").all();
  return json({csrf:identity.csrf,counts:counts.results});
 }
 if(request.method!=="POST"||!["/dash/api/query","/dash/api/action"].includes(url.pathname))return json({error:"Not found"},404);
 if(request.headers.get("Origin")!==site.origin||request.headers.get("X-Management-CSRF")!==identity.csrf)return json({error:"요청을 확인할 수 없습니다. 페이지를 새로고침해 주세요."},403);
 const body=await payload(request);if(!body)return json({error:"요청 내용을 확인해 주세요."},400);
 if(url.pathname.endsWith("/query"))return list(env,body);
 // Authenticated mutations are bounded independently from public sign-up limits.
 const window=Math.floor(Date.now()/60000);
 const limit=await env.DB.prepare(`INSERT INTO management_action_limits(actor,window_start,hits) VALUES(?1,?2,1)
  ON CONFLICT(actor) DO UPDATE SET window_start=excluded.window_start,
   hits=CASE WHEN management_action_limits.window_start<>excluded.window_start THEN 1 ELSE management_action_limits.hits+1 END
  WHERE management_action_limits.window_start<>excluded.window_start OR management_action_limits.hits<12 RETURNING hits`)
  .bind(identity.actor,window).first();
 if(!limit)return json({error:"요청이 많습니다. 잠시 후 다시 시도해 주세요."},429);
 try{return await action(env,body,identity.actor);}catch{console.error("Management action failed");return json({error:"처리 상태를 확인할 수 없습니다. 목록을 새로고침해 주세요."},503);}
}

export async function handleManagement(request:Request,env:Env,ctx:ExecutionContext):Promise<Response> {
 try { return await managementRequest(request,env,ctx); }
 catch { console.error("Management request failed"); return json({error:"관리 정보를 확인하지 못했습니다. 잠시 후 새로고침해 주세요."},503); }
}
