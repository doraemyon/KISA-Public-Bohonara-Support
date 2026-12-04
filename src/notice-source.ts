export interface SourceWithdrawal { id:string; at:string; replacementId:string|null; }
export function sourceWithdrawals(value:unknown):SourceWithdrawal[]|null {
 if(!Array.isArray(value)||value.length>10000)return null;
 const records:SourceWithdrawal[]=[];
 for(const item of value){
  if(!item||typeof item!=="object"||typeof item.id!=="string"||!/^\d{1,20}$/.test(item.id)||
     typeof item.at!=="string"||!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{3})?Z$/.test(item.at)||
     !Number.isFinite(Date.parse(item.at))||Date.parse(item.at)>Date.now()+60000||
     (item.replacementId!==null&&(typeof item.replacementId!=="string"||!/^\d{1,20}$/.test(item.replacementId)||item.replacementId===item.id)))return null;
  records.push({id:item.id,at:item.at,replacementId:item.replacementId});
 }
 return records;
}
export async function findNoticeRemoval(db:D1Database,id:string):Promise<{reason:string;replacement_id:string|null}|null>{
 return db.prepare("SELECT reason,replacement_id FROM notice_expirations WHERE notice_id=?1").bind(id).first();
}

export function sourceRefreshes(value:unknown):{id:string;at:string}[]|null {
 if(!Array.isArray(value))return null;
 const checked=sourceWithdrawals(value.map(item=>item&&typeof item==="object"?{...item,replacementId:null}:item));
 return checked?.map(({id,at})=>({id,at}))??null;
}
