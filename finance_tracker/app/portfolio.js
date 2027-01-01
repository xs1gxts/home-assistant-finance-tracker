'use strict';
async function refreshPortfolio(){
 const data=await api('portfolio'), rows=data.accounts;
 try{await refreshQuoteFeed()}catch(e){$('quoteFeedStatus').textContent='Quote feed status unavailable.'}
 options($('investmentSelect'),rows.filter(a=>a.type==='investment').map(a=>[a.id,a.label]),$('investmentSelect').value);
 options($('activitySelect'),rows.map(a=>[a.id,a.label]),$('activitySelect').value);
 $('portfolioEstimates').replaceChildren(...rows.filter(a=>a.type==='investment').map(a=>{
   const area=el('div');area.append(el('h3',a.label));
   const e=a.estimate;
   if(!e){area.append(planEmpty('No holdings snapshot recorded.'));return area}
   const m=el('div');m.className='metrics';m.append(metric('Estimated value',money(e.value_minor),e.value_minor===null?'Incomplete or out-of-range valuation':e.later_activity?'Update holdings and cash after recorded activity':e.stale_prices||e.stale_holdings?'Inputs older than 7 days · not confirmed':'Not a confirmed account balance'),metric('Platform cash',money(e.cash_minor),'Holdings and cash recorded '+e.holdings_date));area.append(m);
   for(const p of e.positions){const q=p.quote;area.append(planRow(p.symbol+' · '+p.units+' units',q?money(p.value_minor)+' · AUD '+q.price+' per unit · '+q.basis+' · '+q.as_of+' · '+q.source+(p.stale?' · stale price':''):'No price recorded.'))}
   return area;
 }));
 $('portfolioHistory').replaceChildren(...rows.map(a=>{
   const area=el('div');area.append(el('h3',a.label));
   const m=el('div');m.className='metrics';m.append(metric('Confirmed balance',money(a.history[0]?.amount_minor),a.history[0]?.as_of||'No balance recorded'),metric('Change since previous snapshot',money(a.balance_change_minor),'Balance change, not investment return'));area.append(m);
   const d=el('details');d.append(el('summary','Balance history · '+a.history.length+' recorded dates'));
   d.append(...a.history.map(h=>planRow(h.as_of,money(h.amount_minor))));area.append(d);
   if(a.type==='investment'){
     const history=a.estimated_history||[],latest=history[0];
     const caption=h=>h.reason||('Holdings '+h.holdings_date+' · cash '+money(h.cash_minor)+(h.oldest_price_date?' · prices '+h.oldest_price_date+(h.latest_price_date!==h.oldest_price_date?' to '+h.latest_price_date:''):' · cash only')+(h.stale_holdings?' · holdings older than 7 days':'')+' · indicative');
     area.append(el('h4','Calculated investment snapshots'));
     if(latest)area.append(metric('Latest calculated snapshot',money(latest.amount_minor),latest.as_of+' · '+caption(latest)));
     const calc=el('details');calc.append(el('summary','Calculated history · '+history.length+' input dates'));
     calc.append(...(history.length?history.map(h=>planRow(h.as_of+' · '+money(h.amount_minor),caption(h))):[planEmpty('Record holdings and dated prices to calculate snapshots.')]));
     area.append(calc,el('p','Calculated automatically from holdings, cash and prices recorded on or before each date. Corrections to dated inputs recalculate history. These estimates never replace your confirmed statement balances.'));
   }
   return area;
 }));
 $('portfolioActivity').replaceChildren(...rows.map(a=>{
   const area=el('div');area.append(el('h3',a.label),el('p','Recorded financial year activity since '+data.financial_year_start+' · may be incomplete.'));
   const m=el('div');m.className='metrics';m.append(...a.fy_totals.map(t=>metric(t.kind.replaceAll('_',' '),money(t.amount_minor),t.fee_minor?'Trade fees '+money(t.fee_minor):'')));area.append(m);
   const d=el('details');d.append(el('summary','Latest activity · '+a.activity.length+' records'));
   d.append(...a.activity.map(r=>planRow(r.as_of+' · '+r.kind,money(r.amount_minor)+(r.symbol?' · '+r.symbol+' · '+r.units+' units · fee '+money(r.fee_minor):'')+' · '+r.reference,planButton('Remove',async()=>{if(confirm('Remove this activity record?'))await api('portfolio/remove',{account_id:a.id,reference:r.reference})}))));area.append(d);return area;
 }));
}
for(const [id,action] of [['holdingForm','holdings'],['quoteForm','quotes'],['activityForm','activity']]){
 form(id,async(b,f)=>{
   if(b.account_id)b.account_id=Number(b.account_id);
   if(action==='holdings')b.confirmed=f.elements.confirmed.checked;
   if(action!=='holdings'&&!confirm('Save these CSV records? Review the source and dates first.'))return;
   const r=await api('portfolio/'+action,b);await refresh();message(r.saved+' saved'+(r.skipped?' · '+r.skipped+' duplicates skipped':'')+'.');
 });
}

for(const f of document.querySelectorAll('[data-portfolio-file]')){
 f.addEventListener('change',async()=>{
   try{
     const file=f.files[0];if(!file)return;
     if(file.size>500000)throw Error('CSV limit: 500 KB.');
     $(f.dataset.portfolioFile).elements.csv.value=await file.text();
     message('CSV loaded locally. Review the rows before saving.');
   }catch(e){message(e.message)}finally{f.value=''}
 });
}


async function refreshQuoteFeed(){
 const s=await api('quote-feed/status');
 $('quoteFeedStatus').textContent=(s.enabled?'Enabled · ':'Disabled · ')+s.result+(s.ticker?' · '+s.ticker:'')+(s.last_success?' · latest provider quote '+s.last_success:'')+(s.last_attempt?' · last scheduled check '+s.last_attempt:'')+(s.encrypted?' · '+s.calls_today+'/'+s.request_cap+' app requests today (UTC)':'');
 const selected=$('quoteFeedSymbol').value;
 options($('quoteFeedSymbol'),s.symbols.map(x=>[x,x]),selected);
 $('quoteFeedTest').hidden=s.enabled||!s.encrypted||!s.symbols.length;
 $('quoteFeedStop').disabled=!s.enabled||s.running;
 if(s.enabled)$('quoteFeedPreview').hidden=true;
}
form('quoteFeedTest',async(b,f)=>{
 $('quoteFeedPreview').hidden=true;$('quoteFeedPreviewDetails').replaceChildren();
 try{
  const result=await api('quote-feed/test',b);
  $('quoteFeedPreviewDetails').textContent=result.instrument+' · '+result.ticker+' · '+result.currency+' '+result.price+' on '+result.date+' · '+result.source;
  $('quoteFeedEnable').elements.acknowledge.checked=false;
  $('quoteFeedPreview').hidden=false;
  message('Quote verified. Review the instrument before enabling scheduled updates.');
 }finally{f.elements.api_key.value='';await refreshQuoteFeed()}
});
form('quoteFeedEnable',async(b,f)=>{
 await api('quote-feed/enable',{acknowledge:f.elements.acknowledge.checked});
 $('quoteFeedPreview').hidden=true;$('quoteFeedPreviewDetails').replaceChildren();
 await refresh();message('Daily quote updates enabled. This is not a brokerage connection.');
});
$('quoteFeedDiscard').addEventListener('click',async()=>{
 try{await api('quote-feed/discard',{});$('quoteFeedPreview').hidden=true;$('quoteFeedPreviewDetails').replaceChildren()}catch(e){message(e.message)}
});
$('quoteFeedRefresh').addEventListener('click',async()=>{try{await refresh()}catch(e){message(e.message)}});
$('quoteFeedStop').addEventListener('click',async()=>{
 if(!confirm('Stop the quote feed and clear its stored key? Existing price history will remain.'))return;
 try{await api('quote-feed/stop',{});await refresh();message('Quote updates stopped.')}catch(e){message(e.message)}
});
