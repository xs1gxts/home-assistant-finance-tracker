'use strict';
async function refreshInbox(){
 const s=await api('inbox/status');
 $('inboxStatus').textContent=(s.enabled?s.state:'Disabled in add-on configuration')+(s.last_scan?' · Last scan '+new Date(s.last_scan).toLocaleString('en-AU',{timeZone:'Australia/Brisbane'}):'');
 $('inboxScan').disabled=!s.enabled;
 planList('inboxHistory',s.history,r=>planRow(r.folder+' · '+r.outcome,new Date(r.at).toLocaleString('en-AU',{timeZone:'Australia/Brisbane'})+' · '+r.job+' · '+r.detail+(r.outcome==='imported'?' '+r.inserted+' new, '+r.skipped+' skipped.':'')),'No inbox activity.');
}
listen('inboxScan',async()=>{await api('inbox/scan',{});message('Scan requested. Refresh status once complete.');await refreshInbox()});
listen('inboxCheck',async()=>{await refresh();message('Dashboard refreshed.')});
