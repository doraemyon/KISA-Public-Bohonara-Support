export interface NoticeVersion {
  version_id: string;
  replaced_at: string;
}

export async function noticeVersions(db: D1Database, id: string): Promise<NoticeVersion[]> {
  const result = await db.prepare(
    `SELECT version_id,replaced_at FROM notice_document_versions v WHERE notice_id=?1
      AND NOT EXISTS(SELECT 1 FROM notice_revision_events e WHERE e.notice_id=v.notice_id AND e.observed_at=v.replaced_at AND e.body_changed=0)
      ORDER BY julianday(replaced_at) DESC`,
  ).bind(id).all<NoticeVersion>();
  return result.results;
}

export async function findNoticeVersion(
  db: D1Database, id: string, version: string, language: "ko" | "en", plain: boolean,
): Promise<string | null> {
  const column = language === "ko" ? (plain ? "ko_text" : "ko_html") : (plain ? "en_text" : "en_html");
  const row = await db.prepare(
    `SELECT ${column} AS body FROM notice_document_versions WHERE notice_id=?1 AND version_id=?2`,
  ).bind(id, version).first<{body: string}>();
  return row?.body ?? null;
}

export function versionTime(value: string): string {
  const date = new Date(Date.parse(value) + 9 * 60 * 60 * 1000);
  return Number.isFinite(date.getTime()) ? date.toISOString().slice(0,16).replace("T", " ") : "";
}

export function renderNoticeVersions(id: string, versions: NoticeVersion[], language: "ko" | "en"): string {
  const english = language === "en";
  const rows = versions.filter(v => /^[0-9a-f]{64}$/.test(v.version_id) && versionTime(v.replaced_at)).map(v => {
    const path = `/notices/${id}/revisions/${v.version_id}`;
    return `<li><span>${versionTime(v.replaced_at)} KST · ${english ? "Before this change" : "변경 전 내용"}</span><span class="notice-versions__links"><a href="${path}/ko/">${english ? "Korean" : "국문"}</a><a href="${path}/en/">${english ? "English" : "영문"}</a></span></li>`;
  });
  if (!/^\d{1,20}$/.test(id) || !rows.length) return "";
  return `<section class="notice-attachments notice-versions" aria-labelledby="notice-versions-title"><h2 id="notice-versions-title">${english ? "Previous notice versions" : "이전 공지 내용"}</h2><p>${english ? "Saved copies before the changes detected at the times below. Times are in Korea Standard Time, not KISA's actual edit times." : "아래 시각에 변경을 확인하기 전의 저장본입니다. 표시 시각은 KISA의 실제 수정 시각과 다를 수 있습니다."}</p><ul>${rows.join("")}</ul></section>`;
}
