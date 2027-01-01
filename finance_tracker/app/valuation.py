"""Read-only portfolio estimates shared by the investment and planning views."""
from decimal import Decimal, ROUND_HALF_UP
from datetime import date, timedelta
from super_valuation import estimate_super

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

def estimated_history(c,account_id,as_of):
    """Rebuild dated indicative snapshots from persisted inputs, not today's holdings.

    A snapshot date is a recorded holdings date or a quote date for a security
    held on that day. No daily filler; no using future holdings or quotes.
    An incomplete valuation or activity after the holdings date is an explicit
    gap. A later correction to a dated input recalculates its estimate.
    """
    end=as_of.isoformat()
    dates=c.execute("""SELECT as_of FROM portfolio_sets
        WHERE account_id=? AND as_of<=?
        UNION
        SELECT q.as_of FROM portfolio_quotes q
        JOIN portfolio_positions p ON p.symbol=q.symbol AND p.account_id=?
        WHERE q.as_of<=? AND p.as_of=(
          SELECT MAX(s.as_of) FROM portfolio_sets s
          WHERE s.account_id=p.account_id AND s.as_of<=q.as_of)
        ORDER BY as_of DESC LIMIT 100""",(account_id,end,account_id,end)).fetchall()
    snapshots=[]
    for row in dates:
        d=date.fromisoformat(row[0])
        e=estimate(c,account_id,d)
        if not e:continue
        # Never present a valuation as a complete snapshot after recorded activity
        # until the holdings are refreshed, or when a price is missing or stale.
        reason=('Holdings need updating after recorded activity' if e['later_activity'] else
                'Incomplete or out-of-range prices' if e['value_minor'] is None else
                'One or more prices older than seven days' if e['stale_prices'] else None)
        snapshots.append({'as_of':row[0],
                          'amount_minor':None if reason else e['value_minor'],
                          'holdings_date':e['holdings_date'],
                          'cash_minor':e['cash_minor'],
                          'oldest_price_date':e['oldest_price_date'],
                          'latest_price_date':e['latest_price_date'],
                          'stale_holdings':e['stale_holdings'],
                          'reason':reason,
                          'source':'calculated_estimate'})
    return snapshots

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
        if a['type']=='super' and a['provider'].strip().casefold()=='unisuper':a['super_estimate']=estimate_super(c,a['id'],as_of)
        balances.append(a)
    known=[a for a in balances if a['display_minor'] is not None]
    missing=[a['label'] for a in balances if a['display_minor'] is None]
    subtotal=sum((-1 if a['type']=='debt' else 1)*a['display_minor'] for a in known) if known else None
    return {'balances':balances,'estimate_count':estimate_count,'stale_estimates':stale_count,'missing_accounts':missing,
            'known_net_worth_minor':subtotal,'net_worth_minor':subtotal if not missing else None}

def overview_partitions(valuation):
    """Three independent cards; never treat missing balances as zero."""
    bank=[];vanguard=[];super_rows=[]
    for row in valuation['balances']:
        a=dict(row)
        provider=a['provider'].strip().casefold()
        if a['type'] in ('cash','savings','debt') and provider!='manual':
            bank.append(a)
        elif a['type']=='investment' and provider=='vanguard':
            # The requested Vanguard card uses the calculated estimate even
            # on the same date, but not older holdings than a confirmed balance.
            e=a.get('estimate')
            if e and e['value_minor'] is not None and not e['later_activity'] and not e['stale_prices'] and (
                a['as_of'] is None or (e['holdings_date']>=a['as_of'] and e['latest_input_date']>=a['as_of'])):
                a['display_minor']=e['value_minor'];a['display_source']='estimate'
            else:
                a['display_minor']=a['balance_minor'];a['display_source']='confirmed' if a['balance_minor'] is not None else 'unknown'
            vanguard.append(a)
        elif a['type']=='super' and provider=='unisuper':
            e=a.get('super_estimate')
            if e and e['value_minor'] is not None and not e['stale_prices'] and e['latest_input_date']>a['as_of']:
                a['display_minor']=e['value_minor'];a['display_source']='estimate';a['estimate']=e
            super_rows.append(a)
    def group(rows,field):
        known=[a for a in rows if a[field] is not None]
        estimated=[a for a in known if a['display_source']=='estimate'] if field=='display_minor' else []
        stale=any(a['estimate']['stale_holdings'] or a['estimate']['stale_prices'] for a in estimated)
        dates=[a['estimate']['latest_input_date'] if a in estimated else a['as_of'] for a in known]
        total=sum((-1 if a['type']=='debt' else 1)*a[field] for a in known) if known else None
        return {'amount_minor':total,'missing':len(rows)-len(known),'accounts':len(rows),
                'estimated':bool(estimated),'stale':stale,'cash_coverage_incomplete':any('cash_coverage_complete' in a['estimate'] and not a['estimate']['cash_coverage_complete'] for a in estimated),
                'oldest_date':min(dates,default=None),'latest_date':max(dates,default=None)}
    return {'bank':group(bank,'balance_minor'),'vanguard':group(vanguard,'display_minor'),'unisuper':group(super_rows,'display_minor')}
