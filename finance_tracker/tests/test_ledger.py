import sys,tempfile,unittest,sqlite3
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from ledger import Ledger,parse_csv,money
class LedgerTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.db=Ledger(Path(self.tmp.name)/'finance.sqlite3')
    def tearDown(self): self.tmp.cleanup()
    def test_defaults_and_unknown(self):
        a=self.db.accounts(); self.assertEqual(len(a),6); self.assertTrue(all(x['balance_minor'] is None for x in a))
        self.db.snapshot(3,'2026-12-31','45.50');self.assertEqual(self.db.accounts()[2]['balance_minor'],4550)
    def test_import_repeat_overlap(self):
        raw='30/12/2026,-10.00,COLES,100.00\n31/12/2026,400.00,PAYROLL,500.00\n'
        p=self.db.preview(1,raw);self.assertEqual(p['new'],2);self.assertEqual(p['rows'][0]['category'],'Groceries')
        self.assertEqual(self.db.commit(1,raw,expected=p['sha256'])['inserted'],2)
        self.assertEqual(self.db.commit(1,raw,expected=p['sha256'])['skipped'],2)
        raw2=raw+'31/12/2026,-5.50,TRANSFER,494.50\n';p=self.db.preview(1,raw2)
        self.assertEqual((p['new'],p['duplicates']),(1,2))
        self.db.commit(1,raw2,expected=p['sha256']);self.assertEqual(self.db.stats()['review'],1)
    def test_duplicate_occurrences(self):
        raw='30/12/2026,-10.00,COLES\n30/12/2026,-10.00,COLES\n'
        p=self.db.preview(1,raw);self.db.commit(1,raw,expected=p['sha256']);self.assertEqual(self.db.stats()['transactions'],2)
        raw2=raw+'31/12/2026,-5.00,COLES\n';p=self.db.preview(1,raw2);self.assertTrue(p['ambiguous'])
        with self.assertRaises(ValueError): self.db.commit(1,raw2,expected=p['sha256'])
        self.db.commit(1,raw2,True,p['sha256']);self.assertEqual(self.db.stats()['transactions'],3)
    def test_invalid_csv(self):
        for s in ('a,b,c\n','31/02/2026,1,X\n','30/12/2026,NaN,X\n','30/12/2026,1.234,X\n','30/12/2026,0,X\n'):
            with self.assertRaises(ValueError):parse_csv(s)
    def test_header_and_cents(self):
        r=parse_csv('Date,Amount,Description,Balance\n30/12/2026,-0.10,COLES,2.00\n')[0];self.assertEqual(r['amount_minor'],-10)
        self.assertEqual(money('0.30'),30)
    def test_manual_and_edit(self):
        id=self.db.manual(6,'2026-12-31','-4.50','Coffee','Dining','expense')
        self.db.edit(id,'Other','transfer');self.assertEqual(self.db.transactions()[0]['kind'],'transfer')
        with self.assertRaises(ValueError):self.db.edit(id,'Income','income')
    def test_backup_restore(self):
        self.db.snapshot(1,'2026-12-31','123.45');name=self.db.backup()
        backup=Path(self.tmp.name)/'backups'/name
        with sqlite3.connect(backup) as c:self.assertEqual(c.execute('SELECT amount_minor FROM balance_snapshots').fetchone()[0],12345)
        self.assertEqual(Ledger(self.db.path).accounts()[0]['balance_minor'],12345)
    def test_disabled_types(self):
        with self.assertRaises(ValueError):self.db.preview(3,'30/12/2026,-10,COLES\n')
    def test_preview_guard(self):
        with self.assertRaises(ValueError): self.db.commit(1,'30/12/2026,-10,COLES\n',expected='bad')
if __name__=='__main__':unittest.main()
