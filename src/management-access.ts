import { createRemoteJWKSet, jwtVerify } from "jose";
import { sha256 } from "./access";
import type { Env } from "./types";

let verifier: { issuer: string; keys: ReturnType<typeof createRemoteJWKSet> } | undefined;
export interface ManagementIdentity { actor: string; csrf: string; }

// Static Assets do not propagate ctx.access to this Worker. Validate the signed
// application token ourselves; neither an email header nor a decoded JWT is identity.
export async function managementIdentity(request: Request, env: Env, _context: ExecutionContext): Promise<ManagementIdentity | null> {
  const email = env.MANAGEMENT_ADMIN_EMAIL?.trim().toLowerCase();
  const issuer = env.MANAGEMENT_ACCESS_ISSUER;
  const audience = env.MANAGEMENT_ACCESS_AUD;
  const assertion = request.headers.get("Cf-Access-Jwt-Assertion");
  if (env.MANAGEMENT_ENABLED !== "true" || !email?.includes("@") || !audience ||
      !issuer || !/^https:\/\/[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.cloudflareaccess\.com$/.test(issuer) ||
      !assertion || assertion.length > 16000) return null;
  try {
    if (verifier?.issuer !== issuer) verifier = {
      issuer,
      keys: createRemoteJWKSet(new URL(issuer + "/cdn-cgi/access/certs"), {
        timeoutDuration: 5000, cooldownDuration: 30000, cacheMaxAge: 300000,
      }),
    };
    const { payload } = await jwtVerify(assertion, verifier.keys, {
      issuer, audience, algorithms: ["RS256"], requiredClaims: ["exp", "nbf", "email", "type"],
    });
    if (payload.type !== "app" || typeof payload.email !== "string" ||
        payload.email.trim().toLowerCase() !== email) return null;
    return { actor: await sha256(email), csrf: await sha256("management-csrf:" + assertion) };
  } catch { return null; }
}
