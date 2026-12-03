/** Calendar dates in Korea; an unknown date never authorizes deletion. */
export function retentionDay(now = new Date()): string {
  return new Date(now.getTime() + 9 * 60 * 60 * 1000).toISOString().slice(0, 10);
}

export function retentionCutoff(day = retentionDay()): string {
  const [year, month, date] = day.split("-").map(Number);
  const lastDay = new Date(Date.UTC(year - 1, month, 0)).getUTCDate();
  return `${year - 1}-${String(month).padStart(2, "0")}-${String(Math.min(date, lastDay)).padStart(2, "0")}`;
}

export function expiredPublishedDate(value: unknown, day = retentionDay()): value is string {
  if (typeof value !== "string" || !/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(value)) return false;
  const parsed = new Date(`${value}T00:00:00Z`);
  return !Number.isNaN(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value && value < retentionCutoff(day);
}

export function expiredNoticeBatch(value: unknown): { id: string; publishedDate: string }[] | null {
  if (!Array.isArray(value) || value.length > 10000) return null;
  const records: { id: string; publishedDate: string }[] = [];
  for (const item of value) {
    if (!item || typeof item !== "object" || typeof item.id !== "string" || !/^[0-9]{1,20}$/.test(item.id) || !expiredPublishedDate(item.publishedDate)) return null;
    records.push({ id: item.id, publishedDate: item.publishedDate });
  }
  return records;
}

export async function hasNoticeExpired(db: D1Database, noticeId: string): Promise<boolean> {
  return Boolean(await db.prepare("SELECT 1 FROM notice_expirations WHERE notice_id = ?1").bind(noticeId).first());
}
