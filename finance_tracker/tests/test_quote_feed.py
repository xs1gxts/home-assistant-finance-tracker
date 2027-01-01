import sys,tempfile,unittest
from pathlib import Path
from datetime import datetime,timedelta,timezone
from decimal import Decimal
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from ledger import Ledger
from portfolio import Portfolio
from planning import Planning
from insights import Insights
from quote_feed import QuoteFeed, QuoteError, latest, identify, SOURCE, BRISBANE
try:import sqlcipher3
except ImportError:sqlcipher3=None

class QuoteValidation(unittest.TestCase):
    def test_strict_dates_unadjusted_currency(self):
        end=datetime(2026,12,30,tzinfo=BRISBANE).date()
        rows=[{'date':'2026-12-29','close':Decimal('86.12'),'adjusted_close':Decimal('55.00')},{'date':'2026-12-30','close':88,'adjusted_close':66}]
        self.assertEqual(latest(rows,end,False),{'date':'2026-12-29','price':'86.12'})
        self.assertEqual(latest(rows,end,True)['price'],'88')
        for invalid in ([{'date':'2026-12-31','close':5}],[{'date':'2026-12-30','adjusted_close':55}],[{'date':'2026-12-30','close':-1}],[{'date':'2026-12-30','close':True}],[{'date':'2026-12-30','close':float('nan')}], [{'date':'2026-12-30','close':1},{'date':'2026-12-30','close':2}]):
            with self.assertRaises(QuoteError):latest(invalid,end)
        exact={'Code':'VHY','Name':'Synthetic ETF','Exchange':'AU','Currency':'AUD','Type':'ETF'}
        self.assertEqual(identify([exact],'VHY'),'Synthetic ETF')
        for variants in ([dict(exact,Currency='USD')],[dict(exact,Exchange='US')],[exact,exact],[dict(exact,Type='Fund')]):
            with self.assertRaises(QuoteError):identify(variants,'VHY')
    def test_plaintext_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            l=Ledger(Path(folder)/'finance.sqlite3');Portfolio(l)
            feed=QuoteFeed(l,lambda *args: self.fail('network should not be called'))
            self.assertFalse(feed.status()['enabled'])
            with self.assertRaises(QuoteError):feed.test('owner',{'api_key':'test-only-key','symbol':'VHY'})

@unittest.skipUnless(sqlcipher3,'SQLCipher dependency installed in add-on image')
class QuoteEncryptedTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.ledger=Ledger(Path(self.tmp.name)/'finance.sqlite3');Planning(self.ledger);self.port=Portfolio(self.ledger);Insights(self.ledger)
        self.port.holdings({'account_id':4,'date':'2026-12-30','cash':'10.00','csv':'symbol,units\nVHY,3','confirmed':True})
        self.ledger.snapshot(4,'2026-12-30','200.00')
        self.ledger.manual(1,'2026-12-30','5','Synthetic transaction','Other','income')
        self.password="synthetic encryption passphrase 123"
        self.ledger.enable_encryption(self.password)
        self.now=datetime(2026,12,30,19,tzinfo=BRISBANE);self.calls=[];self.fail=False
        self.close='2026-12-29';self.price=Decimal('86.32')
        def fake(path,params):
            self.calls.append((path,dict(params)))
            if self.fail:raise QuoteError('Provider test failure.')
            if path.startswith('search'):return [{'Code':'VHY','Exchange':'AU','Currency':'AUD','Type':'ETF','Name':'Synthetic VHY'}]
            return [{'date':self.close,'close':self.price,'adjusted_close':12}]
        self.feed=QuoteFeed(self.ledger,fake,lambda:self.now)
    def test_enable_and_daily_estimate_without_mutating_snapshots(self):
        with self.assertRaises(QuoteError):self.feed.enable('owner',{'acknowledge':True})
        preview=self.feed.test('owner',{'api_key':'synthetic-market-api-key','symbol':'VHY'})
        self.assertEqual(preview['ticker'],'VHY.AU');self.assertEqual(len(self.calls),2)
        self.assertNotIn('synthetic-market-api-key',str(preview))
        self.assertFalse(self.feed.status()['enabled'])
        with self.assertRaises(QuoteError):self.feed.enable('other',{'acknowledge':True})
        with self.assertRaises(QuoteError):self.feed.enable('owner',{'acknowledge':False})
        self.feed.enable('owner',{'acknowledge':True})
        self.assertTrue(self.feed.status()['enabled'])
        self.assertNotIn(b'synthetic-market-api-key',self.ledger.path.read_bytes())
        self.assertNotIn('synthetic-market-api-key',str(self.feed.status()))
        self.assertEqual(self.port.view()['accounts'][0]['estimate']['value_minor'],26896)
        self.feed.sync();self.assertEqual(len(self.calls),2) # before 20:00
        self.now=self.now.replace(hour=20);self.close='2026-12-30';self.price=Decimal('90')
        self.feed.sync();self.assertEqual(len(self.calls),3)
        self.feed.sync();self.assertEqual(len(self.calls),3)
        self.assertEqual(self.port.view()['accounts'][0]['estimate']['value_minor'],28000)
        h=self.port.view()['accounts'][0]['estimated_history']
        self.assertEqual(h[0]['amount_minor'],28000)
        self.assertEqual(h[0]['as_of'],'2026-12-30')
        self.assertEqual(len(h),1) # no duplicate or pre-holdings dates
        self.assertEqual(self.ledger.accounts()[3]['balance_minor'],20000)
        self.assertEqual(self.ledger.stats()['transactions'],1)
        self.assertEqual(self.port.view()['accounts'][0]['history'][0]['as_of'],'2026-12-30')
        self.feed.stop();self.assertFalse(self.feed.status()['enabled'])
        with self.ledger.db() as c:self.assertIsNone(c.execute('SELECT api_key FROM market_quote_feed').fetchone()[0])
    def test_manual_price_preserved_failure_and_reopen(self):
        self.port.quotes({'csv':'symbol,date,basis,price_aud,source\nVHY,2026-12-29,market_close,77,Manual source'})
        self.feed.test('owner',{'api_key':'synthetic-market-api-key','symbol':'VHY'})
        self.feed.enable('owner',{'acknowledge':True})
        self.assertEqual(self.port.view()['accounts'][0]['estimate']['positions'][0]['quote']['source'],'Manual source')
        self.now=self.now.replace(hour=20);self.fail=True;self.feed.sync()
        self.assertIn('Provider test failure',self.feed.status()['result'])
        self.assertEqual(self.feed.status()['last_success'],'2026-12-29')
        restored=Ledger(self.ledger.path,self.password);Portfolio(restored)
        same=QuoteFeed(restored,self.feed.transport,lambda:self.now)
        self.assertTrue(same.status()['enabled']);calls=len(self.calls);same.sync();self.assertEqual(len(self.calls),calls)
    def test_quota_and_missing_symbol(self):
        with self.assertRaises(QuoteError):self.feed.test('owner',{'api_key':'synthetic-market-api-key','symbol':'VAS'})
        self.assertEqual(len(self.calls),0)
        for i in range(5):self.feed.test('owner',{'api_key':'synthetic-market-api-key','symbol':'VHY'})
        with self.assertRaises(QuoteError):self.feed.test('owner',{'api_key':'synthetic-market-api-key','symbol':'VHY'})
        self.assertEqual(len(self.calls),10)
        self.assertEqual(self.feed.status()['calls_today'],10)
        with self.assertRaises(QuoteError):self.feed.enable('owner',{'acknowledge':True})
if __name__=='__main__':unittest.main()
