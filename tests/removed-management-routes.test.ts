import { describe, expect, it, vi } from "vitest";
import worker from "../src/index";
import type { Env } from "../src/types";

describe("removed administrator routes", () => {
  it.each(["/dash", "/dash/", "/dash/api/bootstrap", "/dash/api/query", "/dash/api/action", "/desk", "/desk/", "/management"])("returns the ordinary 404 without querying subscribers: %s", async path => {
    const database = vi.fn(() => { throw new Error("Private database must not be queried"); });
    const env = { PUBLIC_BASE_URL:"https://alerts.example.test", DB:{prepare:database,batch:database} } as unknown as Env;
    for (const method of ["GET","POST"]) {
      const response = await worker.fetch(new Request("https://alerts.example.test"+path,{
        method,headers:{"Cf-Access-Jwt-Assertion":"test-only", "Cf-Access-Authenticated-User-Email":"test@example.test"},
      }),env,{} as ExecutionContext);
      expect(response.status).toBe(404);
      expect(await response.json()).toEqual({ok:false,error:"not found"});
    }
    expect(database).not.toHaveBeenCalled();
  });
});
