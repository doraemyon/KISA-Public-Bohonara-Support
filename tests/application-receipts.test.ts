import { afterEach, describe, expect, it, vi } from "vitest";
import { handleApplicationCallback } from "../src/applications";
import { handleDiscordCallback } from "../src/discord";
import type { Env, TelegramCallbackQuery } from "../src/types";

afterEach(() => vi.unstubAllGlobals());
describe("administrator application receipts", () => {
  it("keeps Telegram applicant details and removes the processed buttons", async () => {
    const requests: { method:string; payload:Record<string,unknown> }[]=[];
    vi.stubGlobal("fetch", async (url:string, options:RequestInit) => {
      requests.push({ method:url.split("/").at(-1)!, payload:JSON.parse(String(options.body)) });
      return Response.json({ ok:true, result:{ message_id:10 } });
    });
    const db={ prepare:()=>({bind:()=>({})}), batch:async()=>[{meta:{changes:1}}, {meta:{changes:1}}] } as unknown as D1Database;
    const original="[KISA 알림 봇 가입 신청]\n표시 이름: Test Person\n성명: 테스트\nChat ID: 123";
    await handleApplicationCallback({DB:db,ADMIN_TELEGRAM_USER_ID:"999",TELEGRAM_BOT_TOKEN:"test",MAX_SUBSCRIBERS:"50"} as Env,
      {id:"callback",from:{id:999},data:"application:account:approve:123",message:{message_id:10,chat:{id:999,type:"private"},text:original}} as TelegramCallbackQuery);
    const edit=requests.find(row=>row.method==="editMessageText")!.payload;
    expect(edit.text).toBe(original+"\n\n처리 결과: 승인 완료");
    expect(edit.reply_markup).toEqual({inline_keyboard:[]});
  });
  it("keeps Discord applicant details after approval", async () => {
    const messages:Record<string,unknown>[]=[];
    vi.stubGlobal("fetch", async (url:string, options:RequestInit) => {
      if(url.endsWith("/editMessageText")) messages.push(JSON.parse(String(options.body)));
      return Response.json({ok:true,result:true});
    });
    const db={prepare:()=>({bind:()=>({run:async()=>({meta:{changes:1}})})})} as unknown as D1Database;
    const original="[Discord 알림 구독 신청]\n신청 번호: 1\n성명: 테스트\nDiscord 사용자 ID: 123";
    await handleDiscordCallback({DB:db,ADMIN_TELEGRAM_USER_ID:"999",TELEGRAM_BOT_TOKEN:"test",MAX_SUBSCRIBERS:"50"} as Env,
      {id:"callback",from:{id:999},data:"discord-name:approve:1",message:{message_id:10,chat:{id:999,type:"private"},text:original}} as TelegramCallbackQuery);
    expect(messages[0].text).toBe(original+"\n\n처리 결과: 승인됨");
    expect(messages[0].reply_markup).toEqual({inline_keyboard:[]});
  });
});
