'use strict';
async function refreshBank(){
 const s=await api('bank/status');
 $('bankStatus').textContent=(s.enabled?'Enabled · ':'Disabled · ')+ (s.enabled?s.state:'CSV/manual imports remain available.')+(s.enabled&&s.last_attempt?' · Checked '+new Date(s.last_attempt).toLocaleString('en-AU',{timeZone:'Australia/Brisbane'}):'')+(s.enabled&&s.inserted!==undefined?' · '+s.inserted+' new transactions':'');
 $('bankAccounts').disabled=!s.enabled;$('bankSync').disabled=!s.enabled;
 planList('bankBindings',s.bindings,b=>planRow(b.label,'Cutover '+b.cutover+' · last provider read through '+(b.last_read||'none')+' · coverage not confirmed'),'No live account bindings.');
}
listen('bankAccounts',async()=>{
 const rows=await api('bank/accounts',{});
 planList('bankAvailable',rows,a=>planRow(a.nickname||a.name,a.institution+' · '+a.type+' · '+a.id),'No available AUD CommBank accounts. Review consent at provider.');
});
listen('bankSync',async()=>{await api('bank/sync',{});message('Bank read requested. Refresh status after the read completes.');await refreshBank()});
listen('bankCheck',refreshBank);
