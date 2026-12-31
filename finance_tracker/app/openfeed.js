'use strict';
let openfeedStep='idle';
function showOpenfeed(s){
 $('openfeedSetupStatus').textContent=s.stage;
 $('openfeedKeyForm').hidden=s.registered_key;
 $('openfeedPublicKey').hidden=!s.registered_key;
 $('openfeedJwks').value=s.registered_key?JSON.stringify(s.jwks,null,2):'';
 $('openfeedConnection').hidden=!s.registered_key;
 if(s.connection)renderOpenfeed(s.connection);
}
function renderOpenfeed(s){
 openfeedStep=s.stage;
 $('openfeedConnectionStatus').textContent=({idle:'Not connected.',authorize:'Waiting for Openfeed sign-in.',consent:'Waiting for banking consent.',connected:'Connected for this local test only.',exchanging:'Exchanging code.'})[s.stage]||'Restart the test.';
 $('openfeedCallbackBox').hidden=!(s.stage==='authorize'||s.stage==='consent');
 $('openfeedTestResults').hidden=s.stage!=='connected';
 if(s.stage!=='connected'){$('openfeedPreviewRows').replaceChildren();$('openfeedMapping').hidden=true}
 if(s.url){
  const url=new URL(s.url);
  if(url.protocol!=='https:'||!['auth.openfeed.au','app.openfeed.au'].includes(url.hostname))throw Error('Unexpected Openfeed link.');
  $('openfeedExternal').href=url.href;
 }
 if(s.stage==='authorize'||s.stage==='consent'){
  $('openfeedCallbackInstructions').textContent=s.stage==='authorize'?'Open the link, sign in to Openfeed, then immediately copy the full URL from the resulting 127.0.0.1 browser tab. Return here and paste it below.':'Open the link, review and approve only the CommBank accounts you want to share, then copy the full 127.0.0.1 return URL and paste it here.';
  // A page reload cannot reconstruct the one-use authorization link.
  if(!s.url&&!$('openfeedExternal').hasAttribute('href'))$('openfeedCallbackInstructions').textContent+=' If you lost the link, start a new connection test.';
 }
}
async function refreshOpenfeed(){showOpenfeed(await api('openfeed/setup'))}
form('openfeedKeyForm',async(b,f)=>{
 try{showOpenfeed(await api('openfeed/key',b));message('Public registration key ready.')}
 finally{f.reset();b.passphrase=''}
});
form('openfeedConnectForm',async(b,f)=>{
 $('openfeedExternal').removeAttribute('href');
 try{renderOpenfeed(await api('openfeed/start',b));message('Open the authorization link now.')}
 finally{f.elements.passphrase.value='';b.passphrase=''}
});
form('openfeedCallbackForm',async(b,f)=>{
 if(!['authorize','consent'].includes(openfeedStep))throw Error('Start a connection test first.');
 try{renderOpenfeed(await api('openfeed/'+openfeedStep,b));message(openfeedStep==='connected'?'Connection established. Check accounts.':'Open the consent link now.')}
 finally{f.reset();b.callback=''}
});
listen('openfeedPreview',async()=>{
 $('openfeedPreviewRows').replaceChildren();$('openfeedMapping').hidden=true;
 try{
  const s=await api('openfeed/preview',{});renderOpenfeed(s);
  planList('openfeedPreviewRows',s.accounts,a=>{
   const row=planRow(a.name,a.masked+' · '+a.provider+' · '+a.recent_count+' transactions in the last 7 days (provider batch data)');
   if(a.mapping_key){
    const field=el('label','Local ledger account');const select=el('select');
    select.dataset.mappingKey=a.mapping_key;
    options(select,[['','Leave unmapped'],...accounts.filter(x=>x.provider.toLowerCase()==='commbank'&&x.type===a.type).map(x=>[x.id,x.label])],a.local_id??'');
    field.append(select);row.append(field);$('openfeedMapping').hidden=false;
   }
   return row;
  },'No CommBank accounts returned. Review your consent.');
 }
 catch(e){await refreshOpenfeed();throw e}
});
listen('openfeedDisconnect',async()=>{await api('openfeed/disconnect',{});$('openfeedExternal').removeAttribute('href');renderOpenfeed({stage:'idle'});message('Local connection ended. Revoke consent in Openfeed if desired.')});
listen('openfeedCheck',refreshOpenfeed);

listen('openfeedSaveMappings',async()=>{
 const mappings=Object.fromEntries([...$('openfeedPreviewRows').querySelectorAll('[data-mapping-key]')].map(s=>[s.dataset.mappingKey,s.value?Number(s.value):null]));
 await api('openfeed/map',{mappings});message('Account mappings saved locally. Automatic imports are not enabled yet.');
});
