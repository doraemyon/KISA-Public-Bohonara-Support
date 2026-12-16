export const NOTICE_IMAGE_PATH = /^\/notices\/(\d{1,20})\/images\/([0-9a-f]{64})\.(png|jpg|gif|webp)$/;
const MIME: Record<string, string> = { png: "image/png", jpg: "image/jpeg", gif: "image/gif", webp: "image/webp" };

function decodeImage(base64: string): Uint8Array<ArrayBuffer> {
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let index=0; index<binary.length; index++) bytes[index]=binary.charCodeAt(index);
  return bytes;
}

export async function storeNoticeImage(db: D1Database, record: Record<string, unknown>): Promise<boolean> {
  const { id, sha256, contentType, base64 } = record;
  if (typeof id !== "string" || !/^\d{1,20}$/.test(id) || typeof sha256 !== "string" ||
      !/^[0-9a-f]{64}$/.test(sha256) || typeof contentType !== "string" ||
      !Object.values(MIME).includes(contentType) || typeof base64 !== "string" || base64.length > 1_600_000 ||
      !/^[A-Za-z0-9+/]+={0,2}$/.test(base64)) return false;
  let bytes: Uint8Array<ArrayBuffer>;
  try {
    bytes = decodeImage(base64);
  } catch { return false; }
  if (!bytes.length || bytes.length > 1_200_000) return false;
  const hex = (data: ArrayBuffer) => Array.from(new Uint8Array(data), b => b.toString(16).padStart(2, "0")).join("");
  if (hex(await crypto.subtle.digest("SHA-256", bytes)) !== sha256) return false;
  const prefix = Array.from(bytes.slice(0, 12), b => String.fromCharCode(b)).join("");
  const valid = contentType === "image/png" ? prefix.startsWith("\x89PNG\r\n\x1a\n") :
    contentType === "image/jpeg" ? prefix.startsWith("\xff\xd8\xff") :
    contentType === "image/gif" ? /^GIF8[79]a/.test(prefix) : prefix.startsWith("RIFF") && prefix.slice(8) === "WEBP";
  if (!valid) return false;
  await db.prepare(`INSERT INTO notice_images(notice_id,sha256,mime,data)
    SELECT ?1,?2,?3,?4 WHERE NOT EXISTS(SELECT 1 FROM notice_expirations WHERE notice_id=?1 AND reason<>'updating')
    ON CONFLICT DO NOTHING`).bind(id,sha256,contentType,base64).run();
  return true;
}

export async function serveNoticeImage(db: D1Database, path: string): Promise<Response | null> {
  const match = NOTICE_IMAGE_PATH.exec(path);
  if (!match) return null;
  const image = await db.prepare(`SELECT i.mime,i.data FROM notice_images i
    WHERE i.notice_id=?1 AND i.sha256=?2
    AND EXISTS(SELECT 1 FROM notice_documents WHERE notice_id=i.notice_id)
    AND NOT EXISTS(SELECT 1 FROM notice_expirations WHERE notice_id=i.notice_id)`)
    .bind(match[1],match[2]).first<{ mime: string; data: string }>();
  if (!image || image.mime !== MIME[match[3]]) return new Response("Not found", {status:404});
  return new Response(decodeImage(image.data), { headers: {
    "Content-Type":image.mime,"Cache-Control":"public, max-age=3600", "X-Content-Type-Options":"nosniff",
    "Content-Security-Policy":"default-src 'none'", "X-Robots-Tag":"noindex, noarchive",
  }});
}
