import sys,tempfile,unittest,re
from pathlib import Path
from collections import Counter
from html.parser import HTMLParser
ROOT=Path(__file__).resolve().parents[1]/'app'
sys.path.insert(0,str(ROOT))
from ledger import Ledger
class Audit(HTMLParser):
    def __init__(self):super().__init__();self.ids=[];self.pages=[];self.tabs=[];self.stack=[];self.errors=[]
    def handle_starttag(self,t,attrs):
        a=dict(attrs)
        if 'id' in a:self.ids.append(a['id'])
        if 'data-page' in a:self.pages.append(a['data-page'])
        if 'data-tab' in a:self.tabs.append(a['data-tab'])
        if t not in ('area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'):self.stack.append(t)
    def handle_endtag(self,t):
        if not self.stack or self.stack[-1]!=t:self.errors.append(t)
        else:self.stack.pop()
class DashboardTest(unittest.TestCase):
    def test_navigation_and_dom_contract(self):
        audit=Audit();audit.feed((ROOT/'index.html').read_text())
        expected=['overview','accounts','budget','savings','bills','debts','vehicle','groceries','investments','insights','reports']
        self.assertEqual(audit.pages,expected);self.assertEqual(audit.tabs,expected)
        self.assertEqual(audit.errors,[]);self.assertEqual(audit.stack,[])
        self.assertTrue(all(n==1 for n in Counter(audit.ids).values()))
        for f in ('app.js','planning.js','dashboard.js','portfolio.js','insights.js','system.js','bank.js','inbox.js','openfeed.js'):
            self.assertTrue(set(re.findall(r"\$\('([^']+)'\)",(ROOT/f).read_text()))<=set(audit.ids))
    def test_transaction_filters(self):
        with tempfile.TemporaryDirectory() as d:
            l=Ledger(Path(d)/'finance.sqlite3')
            l.manual(1,'2026-12-30','-20','COLES','Groceries','expense')
            l.manual(2,'2026-12-29','-40','Ampol','Fuel','expense')
            self.assertEqual(len(l.transactions(search='coles')),1)
            self.assertEqual(len(l.transactions(category='Fuel',account=2)),1)
            self.assertEqual(len(l.transactions(kind='income')),0)
            self.assertEqual(len(l.transactions(search="' OR 1=1 --")),0)
            self.assertEqual(len(l.transactions(1,1)),1)
            with self.assertRaises(ValueError):l.transactions(kind='bogus')
if __name__=='__main__':unittest.main()
