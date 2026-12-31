'use strict';
let currentPlan=null;
const sub=(t)=>el('small',t), planEmpty=t=>{const d=el('div',t);d.className='planning-empty';return d};
function metric(k,v,detail=''){const d=el('div');d.className='metric';d.append(el('span',k),el('strong',v));if(detail)d.append(sub(detail));return d}
function planRow(name,detail,...controls){const d=el('div');d.className='planrow';const a=el('div');a.append(el('strong',name),sub(detail));d.append(a,...controls);return d}
function planButton(text,fn){const b=el('button',text);b.addEventListener('click',async()=>{b.disabled=true;try{await fn();await refresh();message('Saved.')}catch(e){message(e.message)}finally{b.disabled=false}});return b}
function planList(id,rows,render,empty){$(id).replaceChildren(...(rows.length?rows.map(render):[planEmpty(empty)]))}
function useCandidate(r){const b=el('button','Use in form');b.addEventListener('click',()=>{const e=$('commitmentForm').elements;e.label.value=r.merchant;e.kind.value=r.category==='Subscriptions'?'subscription':'bill';e.due_date.value=r.estimated_due;e.amount.value=r.amount_minor/100;$('commitmentForm').scrollIntoView({behavior:'smooth'});message('Check the estimated date, then add the commitment.')});return b}
function planRemove(table,id){return planButton(table==='commitments'?'Cancel':'Remove',async()=>{if(confirm('Remove this item?'))await api('planning/remove',{table,id})})}
function dollarInput(cents){return cents===''?'':String(Number(cents)/100)}
async function refreshPlanning(){
 const p=await api('planning');currentPlan=p;const s=p.settings,n=p.net_worth,st=p.safe_to_spend,f=p.forecast,v=p.current_valuation;
 const worthMetric=v.estimate_count?metric(v.missing_accounts.length?'Estimated net worth subtotal':'Estimated net worth',money(v.known_net_worth_minor),(v.missing_accounts.length?v.missing_accounts.length+' missing · ':'')+v.estimate_count+' estimated account'+(v.estimate_count===1?'':'s')+(v.stale_estimates?' · stale inputs':'')+' · confirmed subtotal '+money(n.known_net_worth_minor)):metric('Net worth',money(n.net_worth_minor),n.missing_accounts.length?'Known subtotal: '+money(n.known_net_worth_minor)+' · '+n.missing_accounts.length+' missing':'Oldest balance: '+(n.oldest_as_of||'Unknown'));
 $('planDate').textContent='Brisbane · '+p.as_of;
 $('planningMetrics').replaceChildren(worthMetric,metric('Safe to spend',money(st.estimate_minor),st.estimate_minor!==null?'Estimate · next payday '+st.next_payday:'Complete setup to calculate'),metric('Next Wednesday',p.payday.today?'Payday today':p.payday.days+' days',p.payday.next+' · next cycle'),metric('Emergency fund target',money(p.emergency_target_minor),'Based on your essential expenses'));
 $('safeReasons').textContent=st.reasons.length?st.reasons.join(' '):'Eligible cash '+money(st.eligible_cash_minor)+' less commitments '+money(st.unpaid_commitments_minor)+', essentials '+money(st.essentials_minor)+', buffer '+money(st.buffer_minor)+', reserved '+money(st.reserved_cash_minor)+'. No future pay included.';
 $('planAlerts').replaceChildren(...p.alerts.map(a=>{const d=el('div',a.text);d.className='plan-alert';return d}));
 const form=$('planningSettings'), e=form.elements;
 e.fortnight_anchor.value=s.fortnight_anchor; e.budget_warn_pct.value=s.budget_warn_pct;e.emergency_months.value=s.emergency_months;
 for(const k of ['essentials','buffer','reserved_cash','essential_monthly'])e[k].value=dollarInput(s[k+'_minor']);
 e.commitments_reviewed.checked=s.commitments_review_date===p.as_of;e.coverage_reviewed.checked=s.coverage_review_date===p.as_of;
 $('spendableAccounts').replaceChildren(...p.cash_accounts.map(a=>{const l=el('label');l.className='checkline';const input=el('input');input.type='checkbox';input.value=a.id;input.name='spendable';input.checked=Boolean(a.spendable);l.append(input,document.createTextNode(a.label));return l}));
 planList('budgetList',p.budgets,b=>{let detail=b.status==='anchor_required'?'Set a fortnight anchor':money(b.spent_minor)+' of '+money(b.amount_minor)+' · '+money(b.remaining_minor)+' remaining · '+b.status+' · '+b.start+' to before '+b.end_exclusive+(b.review_count?' · '+b.review_count+' unreviewed in period':'');const r=planRow(b.category+' · '+b.period,detail,planRemove('budgets',b.id));if(b.spent_minor!==null){const bar=el('progress');bar.max=b.amount_minor;bar.value=Math.max(0,Math.min(b.spent_minor,b.amount_minor));bar.setAttribute('aria-label',b.category+' budget used');r.append(bar)}return r},'No budgets configured.');
 planList('goalList',p.goals,g=>{const bar=el('progress');bar.max=g.target_minor;bar.value=Math.min(g.saved_minor,g.target_minor);const r=planRow(g.label,money(g.saved_minor)+' / '+money(g.target_minor)+(g.target_date?' · target '+g.target_date:''),planRemove('goals',g.id));r.append(bar);return r},'No savings goals.');
 planList('commitmentList',p.commitments,c=>{let input=el('input');input.type='number';input.min=0;input.max=c.amount_minor/100;input.step='.01';input.value=c.paid_minor/100;input.setAttribute('aria-label','Total paid '+c.label);return planRow(c.label+' · '+c.kind,c.due_date+' · remaining '+money(c.remaining_minor)+' · '+(c.overdue?'overdue':c.status),...(c.status!=='cancelled'?[input,planButton('Update paid',()=>api('planning/pay',{id:c.id,paid_total:input.value})),planRemove('commitments',c.id)]:[]))},'No commitments entered.');
 planList('recurringList',p.recurring_candidates,r=>planRow(r.merchant,money(r.amount_minor)+' · '+r.frequency+' · estimated '+r.estimated_due,useCandidate(r)),'No recurring candidates yet.');
 planList('transferList',p.transfer_candidates,r=>planRow(r.negative.account+' → '+r.positive.account,money(-r.negative.amount_minor)+' · '+r.negative.posted_date+' / '+r.positive.posted_date+' · '+r.negative.description+' / '+r.positive.description,planButton('Confirm pair',()=>api('planning/pair',{negative_id:r.negative.id,positive_id:r.positive.id}))),'No suggested transfer pairs.');
 planList('pairedList',p.transfer_pairs,r=>planRow('Confirmed transfer '+money(-r.amount_minor),r.negative_description+' → '+r.positive_description,planButton('Unlink',()=>api('planning/unpair',{id:r.id}))),'No confirmed pairs.');
 $('forecastMetrics').replaceChildren(metric('Low',money(f.low_minor)),metric('Typical',money(f.typical_minor),f.sample_weeks+' of 8 paid weeks'),metric('High',money(f.high_minor)));
 planList('cashFlowScenarios',p.cash_flow_scenarios,r=>planRow(r.start,'Known due '+money(r.known_due_minor)+' · low '+money(r.low_net_minor)+' / typical '+money(r.typical_net_minor)+' / high '+money(r.high_net_minor)),'No scenarios.');
 planList('forecastHistory',f.history,r=>planRow(r.week,r.pay_minor===null?'No recorded wages':money(r.pay_minor)),'No pay records.');
 planList('reportList',[['This week',p.weekly],['This month',p.monthly],['Financial year to date',p.financial_year]],([name,r])=>{const d=planRow(name,'Income '+money(r.income_minor)+' · Net expenses '+money(r.net_expenses_minor)+' · '+r.transaction_count+' rows · '+r.review_count+' review');const details=el('details');details.append(el('summary','Spending by category'),...r.categories.map(c=>el('p',c.category+' · '+money(c.net_minor))));d.append(details);return d},'No data.');
 planList('worthHistory',p.net_worth_history,r=>planRow(r.date,(r.net_worth_minor===null?'Partial '+money(r.known_net_worth_minor)+' · '+r.missing+' missing':money(r.net_worth_minor))+' · oldest '+(r.oldest_as_of||'unknown')),'No balance snapshots yet.');
 if(typeof renderDashboard==='function')await renderDashboard(p);
 if(typeof refreshPortfolio==='function')await refreshPortfolio();
 if(typeof refreshInsights==='function')await refreshInsights();
 if(typeof refreshSystem==='function')await refreshSystem();
 if(typeof refreshBank==='function')await refreshBank();
 if(typeof refreshInbox==='function')await refreshInbox();
 if(typeof refreshOpenfeed==='function')await refreshOpenfeed();
}
form('planningSettings',async(b,f)=>{b.spendable_ids=[...f.querySelectorAll('input[name=spendable]:checked')].map(x=>Number(x.value));b.commitments_reviewed=f.elements.commitments_reviewed.checked;b.coverage_reviewed=f.elements.coverage_reviewed.checked;await api('planning/settings',b);await refresh();message('Planning settings saved.')});
for(const [id,endpoint] of [['budgetForm','budget'],['goalForm','goal'],['commitmentForm','commitment']])form(id,async(b,f)=>{await api('planning/'+endpoint,b);f.reset();await refresh();message('Saved.')});
