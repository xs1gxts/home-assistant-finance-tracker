'use strict';
const navButtons=[...document.querySelectorAll('[data-tab]')],pages=[...document.querySelectorAll('[data-page]')];
function go(key){const target=navButtons.find(b=>b.dataset.tab===key);if(!target)return;for(const b of navButtons)b.setAttribute('aria-current',b===target?'page':'false');for(const p of pages)p.hidden=p.dataset.page!==key;$('currentPage').textContent=target.textContent.trim();window.scrollTo({top:0,behavior:'instant'});if(window.innerWidth<=780)target.scrollIntoView({block:'nearest',inline:'nearest'});if(key==='reports'&&typeof refreshSystem==='function')refreshSystem().catch(e=>message(e.message));if(key==='investments'&&currentPlan)requestAnimationFrame(()=>drawWorth(currentPlan));}
for(const b of navButtons)b.addEventListener('click',()=>go(b.dataset.tab));
for(const b of document.querySelectorAll('[data-go]'))b.addEventListener('click',()=>{go(b.dataset.go);if(b.dataset.manualCategory){const f=$('manualForm');f.elements.category.value=b.dataset.manualCategory;f.elements.kind.value='expense';f.scrollIntoView({block:'start'});f.elements.amount.focus()}});
let theme='system';try{theme=localStorage.getItem('finance-theme')||'system'}catch(e){}
function applyTheme(){if(theme==='system')delete document.documentElement.dataset.theme;else document.documentElement.dataset.theme=theme;$('themeToggle').textContent='Theme: '+theme;if(currentPlan)requestAnimationFrame(()=>drawWorth(currentPlan));}
if(!['system','light','dark'].includes(theme))theme='system';applyTheme();
$('themeToggle').addEventListener('click',()=>{theme={system:'light',light:'dark',dark:'system'}[theme];try{localStorage.setItem('finance-theme',theme)}catch(e){}applyTheme()});
function setupFilters(){options($('filterAccount'),[['','All accounts'],...accounts.map(a=>[a.id,a.label])],ledgerFilters.account||'');options($('filterCategory'),[['','All categories'],...cats.map(x=>[x,x])],ledgerFilters.category||'')}
form('filterForm',async b=>{ledgerFilters=b;offset=0;await ledger()});
listen('clearFilter',async()=>{$('filterForm').reset();ledgerFilters={};offset=0;setupFilters();await ledger()});
for(const b of document.querySelectorAll('[data-ledger-category]'))b.addEventListener('click',async()=>{go('accounts');$('filterForm').reset();ledgerFilters={category:b.dataset.ledgerCategory};offset=0;setupFilters();try{await ledger();$('filterForm').scrollIntoView({block:'start'})}catch(e){message(e.message)}});
listen('reportsBackup',async()=>{await api('backup',{});message('Local backup created and checked.');if(typeof refreshSystem==='function')await refreshSystem()});
function barRow(labelText,value,max,cls=''){const d=el('div');d.className='bar-row '+cls;const valueEl=el('strong',money(value));const bar=el('progress');bar.max=Math.max(1,max);bar.value=Math.min(bar.max,Math.abs(value));bar.setAttribute('aria-label',labelText+' '+money(value));d.append(el('span',labelText),valueEl,bar);return d}
function listRow(title,caption,value,cls=''){const d=el('div');d.className='list-row';const text=el('div');text.append(el('strong',title),el('small',caption));const val=el('span',value);val.className='value '+cls;d.append(text,val);return d}
function accountCard(a){const d=el('div');d.className='account';d.dataset.provider=a.provider;
 if(a.display_source==='estimate'){
  const e=a.estimate;d.append(el('span',a.label),el('strong',money(a.display_minor)),
  el('small','Estimated · holdings '+e.holdings_date+(e.oldest_price_date?' · prices '+e.oldest_price_date+(e.latest_price_date!==e.oldest_price_date?' to '+e.latest_price_date:''):'')+(e.stale_prices||e.stale_holdings?' · inputs older than 7 days':'')),
  el('small',a.as_of?'Confirmed '+money(a.balance_minor)+' on '+a.as_of:'No confirmed balance yet'));
 }else{
  d.append(el('span',a.label),el('strong',money(a.balance_minor)),el('small',a.as_of?'Confirmed '+a.as_of:'Balance not confirmed'));
  const e=a.estimate;
  if(e?.later_activity)d.append(el('small','Update holdings and cash after recorded investment activity.'));
  else if(e&&e.value_minor!==null)d.append(el('small','Calculated estimate '+money(e.value_minor)+' · inputs through '+e.latest_input_date+(e.stale_prices||e.stale_holdings?' · inputs older than 7 days':'')));

 }
 return d}
function categoryAmount(r,names){const matching=r.categories.filter(c=>names.includes(c.category));return matching.length?matching.reduce((s,c)=>s+c.net_minor,0):null}
function flowChart(p){const report=p[$('overviewPeriod').value];const flow=$('overviewFlow'),breakdown=$('overviewBreakdown');
 if(!report.transaction_count){flow.replaceChildren(planEmpty('No recorded transactions in this period.'));breakdown.replaceChildren(planEmpty('No classified spending yet.'))}
 else{const max=Math.max(report.income_minor,Math.abs(report.net_expenses_minor),1);const net=el('div');net.className='netline';net.append(el('span','Recorded income less expenses'),el('strong',money(report.net_income_minor)));flow.replaceChildren(barRow('Recorded income',report.income_minor,max),barRow('Net expenses',report.net_expenses_minor,max,'outflow'),net);const categories=report.categories.slice(0,8);const m=Math.max(1,...categories.map(c=>Math.abs(c.net_minor)));breakdown.replaceChildren(...(categories.length?categories.map(c=>barRow(c.category,c.net_minor,m,c.net_minor<0?'outflow':'')):[planEmpty('No classified spending yet.')]))}
 $('overviewCoverage').textContent=report.start+' to before '+report.end_exclusive+' · '+report.transaction_count+' records · '+report.review_count+' need review. Not proof of complete history.';}
$('overviewPeriod').addEventListener('change',()=>{if(currentPlan)flowChart(currentPlan)});
function renderRecent(id,rows,empty){$(id).replaceChildren(...(rows.length?rows.slice(0,5).map(t=>listRow(t.description,t.posted_date+' · '+t.account+' · '+t.category,money(t.amount_minor),t.amount_minor<0?'negative':'positive')):[planEmpty(empty)]))}
async function renderDashboard(p){flowChart(p);
 const open=p.commitments.filter(c=>c.status==='open').sort((a,b)=>a.due_date.localeCompare(b.due_date));$('upcomingCommitments').replaceChildren(...(open.length?open.slice(0,5).map(c=>listRow(c.label,c.due_date+(c.overdue?' · overdue':''),money(c.remaining_minor),c.overdue?'negative':'')):[planEmpty('No unpaid commitments entered.')]));
 const saved=p.goals.reduce((s,g)=>s+g.saved_minor,0);$('savingsMetrics').replaceChildren(metric('Allocated savings',p.goals.length?money(saved):'No goals','Manual goal allocations'),metric('Emergency target',money(p.emergency_target_minor),'Configured essential expenses'),metric('Savings accounts',String(accounts.filter(a=>a.type==='savings').length),'Confirmed balances in Accounts'));
 const debts=p.net_worth.balances.filter(a=>a.type==='debt'), known=debts.filter(a=>a.balance_minor!==null), debtSum=known.reduce((s,a)=>s+a.balance_minor,0), steps=open.filter(c=>c.kind==='steppay');
 $('debtMetrics').replaceChildren(metric('Debt outstanding',debts.length&&known.length===debts.length?money(debtSum):'Unknown',known.length+' of '+debts.length+' confirmed'),metric('StepPay entered instalments',steps.length?money(steps.reduce((s,c)=>s+c.remaining_minor,0)):'None entered','Open commitments only'),metric('Next StepPay payment',steps.length?steps[0].due_date:'None entered'));
 $('debtAccounts').replaceChildren(...(debts.length?debts.map(a=>listRow(a.label,a.as_of?'Confirmed '+a.as_of:'No confirmed balance',money(a.balance_minor))):[planEmpty('No debt accounts.')]));
 $('debtCommitments').replaceChildren(...(steps.length?steps.map(c=>listRow(c.label,c.due_date+(c.overdue?' · overdue':''),money(c.remaining_minor),c.overdue?'negative':'')):[planEmpty('No unpaid StepPay instalments entered.')]));
 $('vehicleMetrics').replaceChildren(metric('Fuel this month',money(categoryAmount(p.monthly,['Fuel'])),'Classified transactions'),metric('Other vehicle this month',money(categoryAmount(p.monthly,['Vehicle']))),metric('Vehicle this financial year',money(categoryAmount(p.financial_year,['Fuel','Vehicle']))));
 $('vehicleBreakdown').replaceChildren(...[['This pay week',p.weekly],['This month',p.monthly],['Financial year',p.financial_year]].map(([name,r])=>listRow(name,'Fuel '+money(categoryAmount(r,['Fuel']))+' · vehicle '+money(categoryAmount(r,['Vehicle'])),money(categoryAmount(r,['Fuel','Vehicle'])))));
 $('groceryMetrics').replaceChildren(metric('Groceries this pay week',money(categoryAmount(p.weekly,['Groceries'])),'Recorded net expenses'),metric('This month',money(categoryAmount(p.monthly,['Groceries']))),metric('Financial year',money(categoryAmount(p.financial_year,['Groceries']))));
 const gb=p.budgets.filter(b=>b.category==='Groceries');$('groceryBudgets').replaceChildren(...(gb.length?gb.map(b=>{const r=planRow(b.period,b.spent_minor===null?'Choose a fortnight anchor':money(b.spent_minor)+' spent · '+money(b.remaining_minor)+' remaining');if(b.spent_minor!==null){const bar=el('progress');bar.max=b.amount_minor;bar.value=Math.min(bar.max,Math.max(0,b.spent_minor));bar.setAttribute('aria-label','Grocery '+b.period+' budget used');r.append(bar)}return r}):[planEmpty('Create a grocery budget in Budget.')]));
 const investments=p.current_valuation.balances.filter(a=>['investment','super'].includes(a.type));$('investmentAccounts').replaceChildren(...(investments.length?investments.map(accountCard):[planEmpty('No investment or super accounts.')]));
 const [recent,grocery]=await Promise.all([api('transactions?offset=0&limit=5'),api('transactions?category=Groceries&offset=0&limit=5')]);renderRecent('recentTransactions',recent,'Import or record transactions to get started.');renderRecent('groceryRecent',grocery,'No grocery transactions recorded.');drawWorth(p);await refreshBridge();
}

function drawWorth(p){
 const canvas=$('worthCanvas'),status=$('worthChartStatus'),all=p.net_worth_history||[],known=all.filter(r=>r.net_worth_minor!==null);
 if(known.length<2){canvas.hidden=true;status.textContent='At least two complete net worth snapshots are required for a trend.';return}
 canvas.hidden=false;
 const box=canvas.getBoundingClientRect();if(!box.width||!box.height)return;
 const ratio=Math.min(2,window.devicePixelRatio||1),w=box.width,h=box.height;canvas.width=Math.round(w*ratio);canvas.height=Math.round(h*ratio);
 const ctx=canvas.getContext('2d');if(!ctx)return;ctx.scale(ratio,ratio);
 const style=getComputedStyle(document.documentElement),muted=style.getPropertyValue('--muted'),accent=style.getPropertyValue('--accent'),stroke=style.getPropertyValue('--stroke');
 const x0=68,x1=w-12,y0=17,y1=h-31;
 const values=known.map(r=>r.net_worth_minor),lo=Math.min(...values),hi=Math.max(...values),pad=Math.max((hi-lo)*.1,100);
 const min=lo-pad,max=hi+pad,first=Date.parse(all[0].date),last=Date.parse(all[all.length-1].date),range=Math.max(86400000,last-first);
 const x=r=>x0+(Date.parse(r.date)-first)/range*(x1-x0),y=r=>y1-(r.net_worth_minor-min)/(max-min)*(y1-y0);
 ctx.font='11px system-ui';ctx.lineWidth=1;ctx.strokeStyle=stroke;ctx.fillStyle=muted;ctx.textAlign='right';
 for(let i=0;i<=3;i++){const yy=y0+(y1-y0)*i/3;ctx.beginPath();ctx.moveTo(x0,yy);ctx.lineTo(x1,yy);ctx.stroke();const value=max-(max-min)*i/3;const label=new Intl.NumberFormat('en-AU',{notation:'compact',style:'currency',currency:'AUD',maximumFractionDigits:1}).format(value/100);ctx.fillText(label,x0-8,yy+4)}
 ctx.strokeStyle=accent;ctx.lineWidth=2;ctx.beginPath();let started=false;
 for(const r of all){if(r.net_worth_minor===null){started=false;continue}if(started)ctx.lineTo(x(r),y(r));else{ctx.moveTo(x(r),y(r));started=true}}ctx.stroke();
 ctx.fillStyle=accent;for(const r of known){ctx.beginPath();ctx.arc(x(r),y(r),3,0,Math.PI*2);ctx.fill()}
 ctx.fillStyle=muted;ctx.textAlign='left';ctx.fillText(all[0].date,x0,h-8);ctx.textAlign='right';ctx.fillText(all[all.length-1].date,x1,h-8);
 status.textContent='Complete recorded estimates only; gaps indicate missing account balances. Snapshot dates may differ across accounts.';
}
window.addEventListener('resize',()=>{if(currentPlan)drawWorth(currentPlan)});

let bridgeStatus=null;
function drawGroceryBridge(){
 if(!bridgeStatus)return;
 const g=bridgeStatus.grocery;
 $('groceryBridgeStatus').textContent=g.status+(g.checked_at?' · Calculated '+new Date(g.checked_at).toLocaleString('en-AU',{timeZone:'Australia/Brisbane'}):'');
 const weekly=currentPlan?.budgets.find(b=>b.category==='Groceries'&&b.period==='weekly');
 const after=weekly&&weekly.remaining_minor!==null&&g.amount_minor!==null?weekly.remaining_minor-g.amount_minor:null;
 $('groceryBridgeMetrics').replaceChildren(metric('Estimated remaining basket',money(g.amount_minor),'Not actual spending'),metric('Weekly budget after estimate',money(after),'Scenario only; excludes other future spending'));
}
async function refreshBridge(){
 if(!csrf)return;
 try{
  const h=await api('ha/status');bridgeStatus=h;
  $('haStatus').textContent=h.state+(h.last_success?' · Last successful check '+new Date(h.last_success).toLocaleString('en-AU',{timeZone:'Australia/Brisbane'}):'');
  $('haConfigSummary').replaceChildren(metric('Sensors',h.enabled?'On':'Off'),metric('Amount sharing',h.amounts?'On':'Off'),metric('Daily reminders',h.reminders?'On':'Off',h.reminders?'After '+h.reminder_hour+':00 Brisbane':''),metric('Grocery bridge',h.grocery_enabled?'On':'Off'));
  if(h.last_event_success||h.last_notification_success){const p=el('p','Last reminder delivered to Core: '+(h.last_event_success||h.last_notification_success));$('haConfigSummary').append(p)}
  drawGroceryBridge();
 }catch(e){$('haStatus').textContent='Could not load integration status.';}
}
listen('haSync',async()=>{await api('ha/sync',{});message('Integration check requested. Status updates shortly.');setTimeout(refreshBridge,2500)});
setInterval(refreshBridge,30000);
