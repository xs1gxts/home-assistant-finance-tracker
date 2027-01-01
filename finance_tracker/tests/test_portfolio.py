import unittest, tempfile, sys
from pathlib import Path
from datetime import timedelta
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from ledger import Ledger
from planning import Planning,today
from portfolio import Portfolio
class PortfolioTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.l=Ledger(Path(self.tmp.name)/'finance.sqlite3'); self.plan=Planning(self.l); self.p=Portfolio(self.l)
        self.d=today().isoformat();self.old=(today()-timedelta(days=10)).isoformat()
    def get(self,id=4):return next(x for x in self.p.view()['accounts'] if x['id']==id)
    def h(self,csv='symbol,units\nVAS,2.125\nVGS,3'):
        return self.p.holdings({'account_id':4,'date':self.d,'cash':'100','csv':csv,'confirmed':True})
    def q(self,body):return self.p.quotes({'csv':'symbol,date,basis,price_aud,source\n'+body})
    def a(self,body,id=5):return self.p.activity({'account_id':id,'csv':'reference,date,type,amount_aud,symbol,units,fee_aud\n'+body})
    def test_missing_and_prices(self):
        self.h();self.assertIsNone(self.get()['estimate']['value_minor'])
        self.q(f'VAS,{self.old},market_close,100,Example\nVGS,{self.d},nav,50,Example')
        e=self.get()['estimate'];self.assertEqual(e['value_minor'],46250);self.assertTrue(e['stale_prices'])
        self.assertIsNone(self.get()['balance_change_minor'])
        self.assertIsNone(self.l.accounts()[3]['balance_minor'])
    def test_snapshot_replaces_positions(self):
        self.h();self.h('symbol,units\nVAS,1')
        self.assertEqual(len(self.get()['estimate']['positions']),1)
        self.h('symbol,units');self.assertEqual(self.get()['estimate']['value_minor'],10000)
    def test_history_integration(self):
        self.l.snapshot(5,self.old,'120');self.l.snapshot(5,self.d,'200');self.l.snapshot(5,self.d,'220')
        self.assertEqual(self.get(5)['balance_change_minor'],10000)
        self.assertEqual(self.plan.view()['net_worth']['known_net_worth_minor'],22000)
        self.assertEqual(len(self.get(5)['history']),2)
    def test_dedup_and_rollback(self):
        body=f'pay-1,{self.d},employer,100,,,0'
        self.assertEqual(self.a(body)['saved'],1);self.assertEqual(self.a(body)['skipped'],1)
        with self.assertRaises(ValueError):self.a(f'pay-2,{self.d},personal,30,,,0\npay-1,{self.d},employer,200,,,0')
        self.assertEqual(len(self.get(5)['activity']),1);self.assertEqual(self.get(5)['fy_totals'][0]['amount_minor'],10000)
        self.p.remove_activity({'account_id':5,'reference':'pay-1'});self.assertEqual(self.get(5)['activity'],[])
    def test_validate(self):
        with self.assertRaises(ValueError):self.h('symbol,units\nVAS,0')
        with self.assertRaises(ValueError):self.h('symbol,units\nVAS,1\nVAS,2')
        with self.assertRaises(ValueError):self.q(f'VAS,{self.d},bad,2,Example')
        with self.assertRaises(ValueError):self.q(f'VAS,{self.d},nav,NaN,Example')
        with self.assertRaises(ValueError):self.a(f'x,{self.d},buy,20,VAS,2,0')
        with self.assertRaises(ValueError):self.a(f'x,{self.d},employer,20,,,0',1)
        with self.assertRaises(ValueError):self.p.holdings({'account_id':4,'date':self.d,'cash':'1','csv':'symbol,units'})
        with self.assertRaises(ValueError):self.q(f'VAS,2999-01-01,nav,2,Example')
    def test_trade(self):
        self.a(f'trade-1,{self.d},buy,100,VAS,1.25,3',4)
        r=self.get()['activity'][0];self.assertEqual(r['units'],'1.25');self.assertEqual(r['fee_minor'],300)
        self.assertEqual(self.l.stats()['transactions'],0)
    def test_current_estimate_fills_missing_without_writing_snapshots(self):
        self.h('symbol,units\nVAS,2')
        self.q(f'VAS,{self.d},market_close,50,Example')
        result=self.plan.view()
        self.assertIsNone(result['net_worth']['known_net_worth_minor'])
        v=result['current_valuation']
        self.assertEqual(v['known_net_worth_minor'],20000)
        self.assertIsNone(v['net_worth_minor'])
        self.assertEqual(v['estimate_count'],1)
        self.assertEqual(v['balances'][3]['display_source'],'estimate')
        self.assertIn('UniSuper',v['missing_accounts'])
        self.assertEqual(result['net_worth_history'],[])
        self.assertIsNone(self.l.accounts()[3]['balance_minor'])
        self.l.snapshot(4,self.d,'195')
        v=self.plan.view()['current_valuation']
        self.assertEqual(v['known_net_worth_minor'],19500)
        self.assertEqual(v['estimate_count'],0)
    def test_newer_quote_and_later_activity(self):
        old=(today()-timedelta(days=2)).isoformat()
        self.p.holdings({'account_id':4,'date':old,'cash':'10','csv':'symbol,units\nVAS,2','confirmed':True})
        self.l.snapshot(4,old,'100')
        self.q(f'VAS,{self.d},market_close,60,Example')
        v=self.plan.view()['current_valuation']
        self.assertEqual(v['known_net_worth_minor'],13000)
        self.assertEqual(v['balances'][3]['display_source'],'estimate')
        self.assertEqual(self.plan.view()['net_worth']['known_net_worth_minor'],10000)
        self.a(f'new-trade,{self.d},buy,20,VAS,1,0',4)
        v=self.plan.view()['current_valuation']
        self.assertEqual(v['known_net_worth_minor'],10000)
        self.assertTrue(v['balances'][3]['estimate']['later_activity'])
    def test_incomplete_quote_stays_unknown(self):
        self.h()
        self.q(f'VAS,{self.d},market_close,50,Example')
        v=self.plan.view()['current_valuation']
        self.assertIsNone(v['balances'][3]['display_minor'])
        self.assertEqual(v['estimate_count'],0)
    def test_stale_and_asof_estimates(self):
        self.p.holdings({'account_id':4,'date':self.old,'cash':'5','csv':'symbol,units\nVAS,1','confirmed':True})
        self.q(f'VAS,{self.old},market_close,20,Example\nVAS,{self.d},market_close,30,Example')
        self.assertEqual(self.plan.view()['current_valuation']['stale_estimates'],1)
        v=self.plan.view(today()-timedelta(days=9))['current_valuation']
        self.assertEqual(v['known_net_worth_minor'],2500)
    def test_calculated_snapshots_are_dated_and_never_confirmed(self):
        day0=(today()-timedelta(days=3)).isoformat()
        day1=(today()-timedelta(days=2)).isoformat()
        day2=(today()-timedelta(days=1)).isoformat()
        self.p.holdings({'account_id':4,'date':day0,'cash':'10','csv':'symbol,units\nVHY,3','confirmed':True})
        self.q(f'VHY,{day0},market_close,90,Example\nVHY,{day1},market_close,95,Example')
        self.l.snapshot(4,day0,'200')
        self.p.holdings({'account_id':4,'date':day2,'cash':'20','csv':'symbol,units\nVHY,4','confirmed':True})
        self.q(f'VHY,{day2},market_close,100,Example\nVAS,{self.d},market_close,30,Unrelated')
        a=self.get(); history=a['estimated_history']
        self.assertEqual([(x['as_of'],x['amount_minor']) for x in history],[(day2,42000),(day1,29500),(day0,28000)])
        self.assertEqual(history[1]['holdings_date'],day0)
        self.assertEqual(history[0]['source'],'calculated_estimate')
        self.assertEqual(a['history'][0]['amount_minor'],20000)
        self.assertEqual(len(a['history']),1)
        self.assertEqual(self.get(5)['estimated_history'],[])
        self.q(f'VHY,{day1},market_close,96,Corrected')
        self.assertEqual(self.get()['estimated_history'][1]['amount_minor'],29800)
        self.p=Portfolio(Ledger(self.l.path))
        self.assertEqual(self.get()['estimated_history'][0]['amount_minor'],42000)
        self.assertEqual(len(self.plan.view()['net_worth_history']),1)
    def test_calculated_history_blocks_incomplete_and_activity(self):
        first=(today()-timedelta(days=3)).isoformat()
        nextday=(today()-timedelta(days=2)).isoformat()
        self.p.holdings({'account_id':4,'date':first,'cash':'10','csv':'symbol,units\nVHY,3\nVAS,1','confirmed':True})
        self.q(f'VHY,{first},market_close,90,Example\nVAS,{nextday},market_close,50,Example')
        h=self.get()['estimated_history']
        self.assertEqual(h[0]['amount_minor'],33000)
        self.assertIsNone(h[1]['amount_minor'])
        self.a(f'new-trade,{nextday},buy,20,VAS,1,0',4)
        self.assertIsNone(self.get()['estimated_history'][0]['amount_minor'])
        self.assertIn('activity',self.get()['estimated_history'][0]['reason'])
        self.assertEqual(self.get()['history'],[])
    def test_calculated_history_stale_price_gap(self):
        self.p.holdings({'account_id':4,'date':self.old,'cash':'10','csv':'symbol,units\nVHY,3\nVAS,1','confirmed':True})
        self.q(f'VHY,{self.old},market_close,90,Example\nVAS,{self.old},market_close,50,Example\nVHY,{self.d},market_close,100,Example')
        h=self.get()['estimated_history']
        self.assertIsNone(h[0]['amount_minor'])
        self.assertIn('older than seven days',h[0]['reason'])
        self.assertEqual(h[1]['amount_minor'],33000)
    def test_overview_separates_bank_vanguard_and_unisuper(self):
        self.l.snapshot(1,self.d,'100');self.l.snapshot(2,self.d,'200')
        self.l.snapshot(3,self.d,'25');self.l.snapshot(4,self.d,'190')
        self.l.snapshot(5,self.d,'1000');self.l.snapshot(6,self.d,'50')
        self.h('symbol,units\nVHY,2')
        self.q(f'VHY,{self.d},market_close,60,Example')
        v=self.plan.view()
        g=v['overview_partitions']
        self.assertEqual(g['bank']['amount_minor'],27500)
        self.assertEqual(g['bank']['accounts'],3)
        self.assertEqual(g['vanguard']['amount_minor'],22000)
        self.assertTrue(g['vanguard']['estimated'])
        self.assertEqual(g['unisuper']['amount_minor'],100000)
        self.assertFalse(g['unisuper']['estimated'])
        self.assertEqual(v['net_worth']['net_worth_minor'],151500)
        self.assertEqual(self.l.accounts()[3]['balance_minor'],19000)
    def test_overview_missing_and_stale_values(self):
        self.l.snapshot(1,self.d,'100')
        self.p.holdings({'account_id':4,'date':self.old,'cash':'0','csv':'symbol,units\nVHY,1','confirmed':True})
        self.q(f'VHY,{self.old},market_close,60,Example')
        g=self.plan.view()['overview_partitions']
        self.assertEqual(g['bank']['amount_minor'],10000)
        self.assertEqual(g['bank']['missing'],2)
        self.assertIsNone(g['vanguard']['amount_minor'])
        self.assertIsNone(g['unisuper']['amount_minor'])
        self.l.snapshot(4,self.d,'58')
        self.assertEqual(self.plan.view()['overview_partitions']['vanguard']['amount_minor'],5800)
    def test_reopen(self):
        self.h();self.a(f'pay1,{self.d},employer,100,,,0')
        self.p=Portfolio(Ledger(self.l.path));self.assertEqual(len(self.get(5)['activity']),1)
