'use strict';
let currentInsights=null;
async function refreshInsights(){
 const p=await api('insights');currentInsights=p;
 const i=p.indicators;
 $('insightIndicators').replaceChildren(metric('Reviewed pay weeks',i.confirmed_weeks+' / 8'),metric('Transactions to review',String(i.review_count),'Cash and savings · eight weeks'),metric('Overdue commitments',String(i.overdue_count)),metric('Safe-to-spend setup',i.safe_to_spend_ready?'Ready':'Review needed',i.missing_balances+' missing account balances overall'));
 $('insightWeeks').replaceChildren(...p.weeks.map(w=>{
   const label=el('label');label.className='checkline insight-week';const c=el('input');c.type='checkbox';c.name='week';c.value=w.week;c.checked=w.confirmed;c.disabled=w.review>0;
   const details=el('div');details.append(el('strong',w.week+' to '+w.end),el('small',w.records+' records · wages '+money(w.pay_minor)+' · net spending '+money(w.spend_minor)+(w.review?' · '+w.review+' need review':w.changed?' · changed since confirmation':w.confirmed?' · reviewed':' · not reviewed')));label.append(c,details);return label
 }));
 $('insightCoverageForm').elements.confirmed.checked=false;
 $('insightOrdinaryForm').elements.weekly.value=p.ordinary_weekly_minor===null?'':String(p.ordinary_weekly_minor/100);
 const f=p.forecast;
 $('insightPay').replaceChildren(metric('Low weekly pay',money(f.pay_minor?.[0]),f.sample_weeks+' consecutive reviewed weeks'),metric('Typical weekly pay',money(f.pay_minor?.[1]),'Median'),metric('High weekly pay',money(f.pay_minor?.[2])));
 planList('insightFlows',f.periods,r=>planRow(r.start+' to '+r.end,'Known due '+money(r.known_due_minor)+' · ordinary '+money(r.ordinary_minor)+' · '+(r.net_minor?'low '+money(r.net_minor[0])+' / typical '+money(r.net_minor[1])+' / high '+money(r.net_minor[2]):'Scenario unavailable')+(r.includes_projected_pay?'':' · no assumed future wage')),'No periods.');
 planList('insightTrends',p.trends,r=>planRow(r.category,'Prior four '+money(r.previous_minor)+' · recent four '+money(r.recent_minor)+' · '+(r.change_minor===null?'unconfirmed history':('change '+money(r.change_minor)))),'No classified expenses recorded.');
 planList('insightPacing',p.pacing,r=>planRow(r.category+' · '+r.period,'Spent '+money(r.spent_minor)+' / '+money(r.budget_minor)+' · allocated by today '+money(r.paced_minor)+' · '+r.days_remaining+' days left'+(r.review_count?' · '+r.review_count+' unreviewed':'')),'No configured budgets with a valid period.');
 planList('insightOutliers',p.outliers,r=>{
   const button=el('button','Open ledger');button.addEventListener('click',async()=>{try{go('accounts');ledgerFilters={search:r.description,category:r.category};offset=0;setupFilters();$('filterForm').elements.search.value=r.description;await ledger()}catch(e){message(e.message)}});
   return planRow(r.description,r.posted_date+' · '+r.account+' · '+r.category+' · '+money(r.amount_minor)+' vs '+money(r.median_minor)+' median ('+r.sample_count+' earlier charges)',button)
 },'No candidates with enough recorded history.');
 planList('insightSubscriptions',p.subscriptions,r=>planRow(r.merchant,'Net '+money(r.total_minor)+' · '+r.charges+' charges · latest '+money(r.last_charge_minor)+' · previous '+money(r.previous_charge_minor)+' · last record '+r.last_record),'No classified subscription records in this window.');
 planList('insightGoals',p.goals,g=>{
   const input=el('input');input.type='number';input.min='0';input.step='.01';input.value=g.weekly_minor===null?'':String(g.weekly_minor/100);input.placeholder='Weekly AUD';input.setAttribute('aria-label','Weekly contribution for '+g.label);
   return planRow(g.label,'Remaining '+money(g.remaining_minor)+' · '+(g.weeks_to_goal===null?'set weekly contribution':g.weeks_to_goal+' weeks'+(g.projected_date?' · '+g.projected_date:''))+(g.target_date?' · target '+g.target_date:''),input,planButton('Save scenario',()=>api('insights/goal',{id:g.id,weekly:input.value})))
 },'Create savings goals in Savings.');
}
form('insightCoverageForm',async(b,f)=>{
 const weeks=[...f.querySelectorAll('input[name=week]:checked')].map(c=>c.value);
 const fingerprints=Object.fromEntries(currentInsights.weeks.map(w=>[w.week,w.fingerprint]));
 await api('insights/confirm',{weeks,fingerprints,confirmed:f.elements.confirmed.checked});await refresh();message('Reviewed pay weeks saved.');
});
form('insightOrdinaryForm',async b=>{await api('insights/ordinary',{weekly:b.weekly});await refresh();message('Ordinary spending allowance saved.')});
