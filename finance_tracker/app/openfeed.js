'use strict';
function showOpenfeed(s){
 $('openfeedSetupStatus').textContent=s.stage;
 $('openfeedKeyForm').hidden=s.registered_key;
 $('openfeedPublicKey').hidden=!s.registered_key;
 $('openfeedJwks').value=s.registered_key?JSON.stringify(s.jwks,null,2):'';
}
async function refreshOpenfeed(){showOpenfeed(await api('openfeed/setup'))}
form('openfeedKeyForm',async(b,f)=>{
 try{showOpenfeed(await api('openfeed/key',b));message('Public registration key ready.')}
 finally{f.reset();b.passphrase=''}
});
listen('openfeedCheck',refreshOpenfeed);
