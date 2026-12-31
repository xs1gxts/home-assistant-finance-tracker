'use strict';
function bytes(n){return new Intl.NumberFormat('en-AU',{maximumFractionDigits:1}).format(n/1048576)+' MB'}
async function refreshSystem(){
 const s=await api('system');
 $('systemStatus').replaceChildren(metric('Version',s.version),metric('Database size',bytes(s.database_bytes)),metric('Storage free',bytes(s.free_bytes)),metric('Local backup days',String(s.backups.length),'Up to seven daily copies'));
 planList('systemBackups',s.backups,r=>{
   const a=el('a','Download');a.className='button';a.href='api/backup/download?name='+encodeURIComponent(r.name);a.setAttribute('download','finance-'+r.name);
   return planRow(r.name,bytes(r.bytes)+' · '+new Date(r.modified).toLocaleString('en-AU',{timeZone:'Australia/Brisbane'}),a)
 },'No daily backups yet. Use Backup now.');
}
listen('systemCheck',async()=>{
 const b=$('systemCheck');b.disabled=true;
 try{const result=await api('system/check',{});message(result.ok?'Database quick check and foreign key check passed.':'Database check failed. Stop making changes and preserve your backups.')}
 finally{b.disabled=false}
});
