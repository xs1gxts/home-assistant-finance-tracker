"""Read-only portfolio estimates shared by the investment and planning views."""
from decimal import Decimal, ROUND_HALF_UP
from datetime import timedelta

def estimate(c,account_id,as_of):
    if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='portfolio_sets'").fetchone():
        return None
    end=as_of.isoformat()
    h=c.execute('SELECT * FROM portfolio_sets WHERE account_id=? AND as_of<=? ORDER BY as_of DESC LIMIT 1',(account_id,end)).fetchone()
    if not h:return None
    positions=[];total=h['cash_minor'];missing=False;stale=False
    for p in c.execute('SELECT symbol,units FROM portfolio_positions WHERE account_id=? AND as_of=? ORDER BY symbol',(account_id,h['as_of'])):
        q=c.execute("SELECT * FROM portfolio_quotes WHERE symbol=? AND as_of<=? ORDER BY as_of DESC,CASE basis WHEN 'market_close' THEN 0 WHEN 'nav' THEN 1 ELSE 2 END LIMIT 1",(p['symbol'],end)).fetchone()
        v=None;old=False
        if q:
            v=int((Decimal(p['units'])*Decimal(q['price'])*100).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
            if v>100_000_000_000:v=None;missing=True
            else:total+=v
            old=q['as_of']<(as_of-timedelta(days=7)).isoformat();stale|=old
        else:missing=True
        positions.append({**dict(p),'quote':dict(q) if q else None,'value_minor':v,'stale':old})
    price_dates=[p['quote']['as_of'] for p in positions if p['quote']]
    # Holdings and prices may have different dates; show both, not a fictitious
    # single market observation. Never infer new units or cash from activity.
    later_activity=bool(c.execute('SELECT 1 FROM portfolio_activity WHERE account_id=? AND as_of>? AND as_of<=? LIMIT 1',(account_id,h['as_of'],end)).fetchone())
    return {'holdings_date':h['as_of'],'cash_minor':h['cash_minor'],'positions':positions,
            'value_minor':None if missing or total>100_000_000_000 else total,
            'stale_prices':stale,'missing_prices':missing,
            'stale_holdings':h['as_of']<(as_of-timedelta(days=7)).isoformat(),
            'oldest_price_date':min(price_dates,default=None),'latest_price_date':max(price_dates,default=None),
            'latest_input_date':max([h['as_of'],*price_dates]),
            'later_activity':later_activity}

def current_estimated_worth(c,as_of,confirmed):
    """Parallel current view only; confirmed history, HA sensors and cash stay unchanged."""
    balances=[];estimate_count=0;stale_count=0
    for row in confirmed['balances']:
        a=dict(row);a['display_minor']=a['balance_minor'];a['display_source']='confirmed' if a['balance_minor'] is not None else 'unknown';a['estimate']=None
        if a['type']=='investment':
            e=estimate(c,a['id'],as_of);a['estimate']=e
            if e and e['value_minor'] is not None and not e['later_activity'] and (a['balance_minor'] is None or (e['holdings_date']>=a['as_of'] and e['latest_input_date']>a['as_of'])):
                a['display_minor']=e['value_minor'];a['display_source']='estimate';estimate_count+=1
                stale_count+=int(e['stale_prices'] or e['stale_holdings'])
        balances.append(a)
    known=[a for a in balances if a['display_minor'] is not None]
    missing=[a['label'] for a in balances if a['display_minor'] is None]
    subtotal=sum((-1 if a['type']=='debt' else 1)*a['display_minor'] for a in known) if known else None
    return {'balances':balances,'estimate_count':estimate_count,'stale_estimates':stale_count,'missing_accounts':missing,
            'known_net_worth_minor':subtotal,'net_worth_minor':subtotal if not missing else None}
