import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { exportJWK, generateKeyPair, SignJWT } from "jose";
import type { Env } from "../src/types";

const issuer="https://test-team.cloudflareaccess.com",aud="test-app",email="owner@example.test";
let privateKey: CryptoKey, jwk: Record<string,unknown>;
beforeAll(async()=>{const keys=await generateKeyPair("RS256");privateKey=keys.privateKey; jwk={...await exportJWK(keys.publicKey),kid:"test-key",alg:"RS256",use:"sig"};});
beforeEach(()=>vi.resetModules());
afterEach(()=>vi.unstubAllGlobals());
const env={MANAGEMENT_ENABLED:"true",MANAGEMENT_ADMIN_EMAIL:email,MANAGEMENT_ACCESS_ISSUER:issuer,MANAGEMENT_ACCESS_AUD:aud} as Env;
async function token(extra:Record<string,unknown>={}) {
 const now=Math.floor(Date.now()/1000);
 return new SignJWT({email,type:"app",iss:issuer,aud:[aud],nbf:now-1,exp:now+300,...extra}).setProtectedHeader({alg:"RS256",kid:"test-key"}).sign(privateKey);
}
async function verify(jwt:string,values:Env=env) {
 const {managementIdentity}=await import("../src/management-access");
 return managementIdentity(new Request("https://example.test/dash",{headers:{"Cf-Access-Jwt-Assertion":jwt,"Cf-Access-Authenticated-User-Email":email}}),values,{} as ExecutionContext);
}
describe("Access application token verification",()=>{
 it("validates real RSA signatures and creates a session-bound CSRF token",async()=>{
  const network=vi.fn(async(_url: string | URL | Request)=>Response.json({keys:[jwk]}));vi.stubGlobal("fetch",network);
  const jwt=await token(),identity=await verify(jwt);expect(identity?.actor).toMatch(/^[a-f0-9]{64}$/);expect(identity?.csrf).toMatch(/^[a-f0-9]{64}$/);
  expect(network.mock.calls[0][0].toString()).toBe(issuer+"/cdn-cgi/access/certs");
  expect((await verify(await token({exp:Math.floor(Date.now()/1000)+400})))?.csrf).not.toBe(identity?.csrf);
 });
 it("rejects forged email headers and forged signatures",async()=>{
  vi.stubGlobal("fetch",async()=>Response.json({keys:[jwk]}));expect(await verify("not-a-token")).toBeNull();
  const jwt=await token();const parts=jwt.split(".");parts[1]=btoa(JSON.stringify({email,type:"app",iss:issuer,aud:[aud],exp:9999999999,nbf:0}));
  expect(await verify(parts.join("."))).toBeNull();
 });
 it.each([{aud:["other-app"]},{iss:"https://other-team.cloudflareaccess.com"},{email:"other@example.test"},{type:"org"},{exp:1},{nbf:9999999999},{email:null}])("rejects wrong claims %j",async claims=>{
  vi.stubGlobal("fetch",async()=>Response.json({keys:[jwk]}));expect(await verify(await token(claims))).toBeNull();
 });
 it("fails closed without configuration or when signing keys cannot be fetched",async()=>{
  const network=vi.fn(async()=>new Response("unavailable",{status:503}));vi.stubGlobal("fetch",network);
  expect(await verify(await token(),{...env,MANAGEMENT_ENABLED:undefined})).toBeNull();
  expect(await verify(await token(),{...env,MANAGEMENT_ACCESS_ISSUER:"https://evil.example"})).toBeNull();expect(network).not.toHaveBeenCalled();
  expect(await verify(await token())).toBeNull();
 });
});
