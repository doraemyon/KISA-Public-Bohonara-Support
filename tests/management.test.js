import { DatabaseSync } from "node:sqlite";
import { readFileSync, readdirSync } from "node:fs";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { handleManagement } from "../src/management";
import { managementIdentity } from "../src/management-access";
vi.mock("../src/management-access",()=>({managementIdentity:vi.fn()}));
vi.mock("../src/discord",()=>({removeStoredWebhook:vi.fn(async()=>true)}));
const origin="https://alerts.example.test", actor="test-actor", csrf="test-csrf";
let db,env;
function database(){
 const sql=new DatabaseSync(":memory:"),directory=new URL("../migrations/",import.meta.url);
 for(const name of readdirSync(directory).filter(name=>name.endsWith(".sql")).sort())sql.exec(readFileSync(new URL(name,directory),"utf8"));
 const db={sql,reads:0,prepare(query){db.reads++;let values=[];
  const params=()=>Object.fromEntries(values.map((value,i)=>[String(i+1),value]));
  return {bind(...args){values=args;return this;},async first(){return sql.prepare(query).get(params())??null;},
   async all(){return this.execute();},async run(){return this.execute();},
   execute(){const before=sql.prepare("SELECT total_changes() AS n").get().n;const results=sql.prepare(query).all(params());return {results,meta:{changes:sql.prepare("SELECT total_changes() AS n").get().n-before}};}};
 },async batch(statements){sql.exec("BEGIN");try{const result=statements.map(s=>s.execute());sql.exec("COMMIT");return result;}catch(error){sql.exec("ROLLBACK");throw error;}}};
 return db;
}
function request(path="query",body={},headers={}){return new Request(origin+"/dash/api/"+path,{method:"POST",headers:{"Content-Type":"application/json",Origin:origin,"X-Management-CSRF":csrf,...headers},body:JSON.stringify(body)});}
const send=(path,body,headers)=>handleManagement(request(path,body,headers),env,{});
function seed(){db.sql.exec(`INSERT INTO applications(chat_id,display_name,username,applicant_name,status,requested_at,next_notify_at) VALUES('111','Test Profile','test_profile','테스트','pending','2026-12-01','2026-12-01');
 INSERT INTO discord_webhook_subscriptions(id,discord_user_id,channel_id,sealed_webhook,applicant_name,requested_at,notify_after) VALUES(1,'123456789012345678','223456789012345678','fake','디스코드','2026-12-01','2026-12-01');`);}
beforeEach(()=>{db=database();env={DB:db,PUBLIC_BASE_URL:origin,MANAGEMENT_ENABLED:"true",MANAGEMENT_ADMIN_EMAIL:"owner@example.test",ADMIN_TELEGRAM_USER_ID:"999",TELEGRAM_BOT_TOKEN:"test-only",MAX_SUBSCRIBERS:"50"};
 vi.mocked(managementIdentity).mockResolvedValue({actor,csrf});vi.stubGlobal("fetch",async()=>Response.json({ok:true,result:{message_id:1}}));});
afterEach(()=>{db.sql.close();vi.unstubAllGlobals();});
describe("private subscription directory",()=>{
 it("does not query D1 before origin, configuration and identity checks",async()=>{
  env.MANAGEMENT_ENABLED=undefined;expect((await send("query",{})).status).toBe(404);env.MANAGEMENT_ENABLED="true";
  expect((await handleManagement(new Request("https://preview.example/dash"),env,{})).status).toBe(404);
  vi.mocked(managementIdentity).mockResolvedValue(null);expect((await send("query",{})).status).toBe(401);expect(db.reads).toBe(0);
 });
 it("blocks CSRF, cross-origin calls, GET mutations, malformed and oversized bodies",async()=>{
  expect((await send("query",{},{Origin:"https://evil.example"})).status).toBe(403);
  expect((await send("action",{},{"X-Management-CSRF":"wrong"})).status).toBe(403);
  expect((await handleManagement(new Request(origin+"/dash/api/action"),env,{})).status).toBe(404);
  expect((await send("query",{query:"x".repeat(5000)})).status).toBe(400);expect(db.reads).toBe(0);
 });
 it("keeps names and platform data private and binds search and filters",async()=>{
  seed();const response=await send("query",{});expect(response.headers.get("cache-control")).toBe("private, no-store");
  expect(response.headers.get("x-robots-tag")).toContain("noindex");expect((await response.json()).records).toHaveLength(2);
  expect((await (await send("query",{query:"' OR 1=1 --"})).json()).records).toHaveLength(0);
  expect((await (await send("query",{query:"%"})).json()).records).toHaveLength(0);
  expect((await (await send("query",{platform:"telegram",query:"테스트"})).json()).records).toHaveLength(1);
  expect((await send("query",{platform:"telegram' OR 1=1"})).status).toBe(400);
 });
 it("captures Telegram names before approval scrubs the processing table, then revokes",async()=>{
  seed();const row=db.sql.prepare("SELECT id FROM directory_records WHERE platform='telegram'").get();
  expect((await send("action",{id:row.id,action:"approve"})).status).toBe(200);
  expect(db.sql.prepare("SELECT applicant_name FROM applications WHERE chat_id='111'").get().applicant_name).toBeNull();
  expect(db.sql.prepare("SELECT applicant_name,status FROM directory_records WHERE id=?").get(row.id)).toMatchObject({applicant_name:"테스트",status:"approved"});
  expect((await send("action",{id:row.id,action:"revoke"})).status).toBe(200);
  expect(db.sql.prepare("SELECT * FROM subscribers").all()).toHaveLength(0);
  expect(db.sql.prepare("SELECT status,ended_at FROM directory_records WHERE id=?").get(row.id)).toMatchObject({status:"revoked",ended_at:expect.any(String)});
  expect(db.sql.prepare("SELECT action FROM management_audit").all().map(r=>r.action)).toEqual(["approve","revoke"]);
 });
 it("keeps corrected pending names when Discord approval scrubs names",async()=>{
  seed();const row=db.sql.prepare("SELECT id FROM directory_records WHERE platform='discord'").get();
  expect((await send("action",{id:row.id,action:"name",name:"성명수정"})).status).toBe(200);
  expect((await send("action",{id:row.id,action:"approve"})).status).toBe(200);
  expect(db.sql.prepare("SELECT applicant_name FROM discord_webhook_subscriptions").get().applicant_name).toBeNull();
  expect(db.sql.prepare("SELECT applicant_name,status FROM directory_records WHERE id=?").get(row.id)).toMatchObject({applicant_name:"성명수정",status:"approved"});
  expect((await send("action",{id:row.id,action:"revoke"})).status).toBe(200);
  expect(db.sql.prepare("SELECT * FROM discord_webhook_subscriptions").all()).toHaveLength(0);
  expect(db.sql.prepare("SELECT status FROM directory_records WHERE id=?").get(row.id).status).toBe("revoked");
 });
 it("retains rejected names temporarily and records both Telegram and Discord decisions",async()=>{
  seed();for(const row of db.sql.prepare("SELECT id FROM directory_records").all())expect((await send("action",{id:row.id,action:"reject"})).status).toBe(200);
  const records=db.sql.prepare("SELECT applicant_name,status,ended_at FROM directory_records").all();
  expect(records).toHaveLength(2);for(const row of records){expect(row.status).toBe("rejected");expect(row.applicant_name).toBeTruthy();expect(row.ended_at).toBeTruthy();}
  expect((await send("action",{id:1,action:"name",name:"다른이름"})).status).toBe(409);
 });
 it("limits concurrent mutations atomically without relying on successful audits",async()=>{
  const responses=await Promise.all(Array.from({length:15},()=>send("action",{id:999,action:"approve"})));
  expect(responses.filter(response=>response.status===429)).toHaveLength(3);
  expect(db.sql.prepare("SELECT hits FROM management_action_limits").get().hits).toBe(12);
 });
 it("captures names when normal Telegram /stop removes the canonical records",()=>{
  seed();db.sql.exec("INSERT INTO subscribers(chat_id,joined_at) VALUES('111','2026-12-01'); DELETE FROM subscribers WHERE chat_id='111'; DELETE FROM applications WHERE chat_id='111';");
  expect(db.sql.prepare("SELECT applicant_name,status FROM directory_records WHERE platform='telegram'").get()).toMatchObject({applicant_name:"테스트",status:"revoked"});
 });
 it("does not include subscriber data in static HTML or interpolate user strings into markup",async()=>{
  seed();const response=await handleManagement(new Request(origin+"/dash"),env,{});const html=await response.text();
  expect(html).not.toContain("Test Profile");expect(html).not.toContain("123456789012345678");
  const script=readFileSync(new URL("../public/assets/management.js",import.meta.url),"utf8");
  expect(script).not.toContain("innerHTML");expect(script).not.toMatch(/localStorage|sessionStorage/);
 });
});
