import sys,tempfile,unittest,json,time
from pathlib import Path
from datetime import timedelta
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from ledger import Ledger
from planning import Planning
from openfeed_setup import OpenfeedSetup
from openfeed_auth import OpenfeedPreview,ISSUER,RESOURCE,run,public,FeedError,ApiError
from openfeed_live import OpenfeedLive,parse_transactions,parse_balance,digest,today
try:import sqlcipher3
except ImportError:sqlcipher3=None
CLIENT='app-00000000-0000-4000-8000-000000000001'
GRANT='00000000-0000-4000-8000-000000000002'
class Provider:
    def __init__(self):
        self.calls=0;self.refreshes=0;self.changed=False;self.revoked=False;self.badbalance=False
        self.accounts=[('cash1','Smart Access','-12.34','100.00'),('cash2','Smart Access','-5.00','25.00'),('saving','NetBank Saver','8.50','350.00'),('debt','StepPay','-20.00','-90.00')]
    def request(self,url,body=None,headers=None):
        self.calls+=1
        if url.endswith('openid-configuration'):
            return {'issuer':ISSUER,'pushed_authorization_request_endpoint':ISSUER+'/par','authorization_endpoint':ISSUER+'/authorize','token_endpoint':ISSUER+'/token'},{}
        if url==ISSUER+'/token':
            assert body['grant_type']=='refresh_token'
            assert body['resource']==RESOURCE
            if self.revoked:raise ApiError(403,'disclosure_grant_required')
            self.refreshes+=1
            return {'access_token':'synthetic-access','refresh_token':'synthetic-rotated-'+str(self.refreshes),'token_type':'DPoP','expires_in':3600,'authorization_details':[{'grant_id':GRANT}]},{}
        def envelope(data):return {'version':'V1','data':data,'links':{}},{}
        if '/banking/accounts?' in url:return envelope([{'accountId':aid,'providerName':'Commonwealth Bank','productName':name} for aid,name,amount,balance in self.accounts])
        for aid,name,amount,balance in self.accounts:
            if '/'+aid+'/transactions?' in url:
                base={'accountId':aid,'description':'COLES synthetic','amount':amount,'currency':'AUD','postedDateTime':today().isoformat()+'T08:00:00+10:00','transactionType':'PAYMENT'}
                if self.changed and aid=='cash1':base['amount']='-99.00'
                return envelope([{**base,'transactionId':'posted','status':'POSTED'},{**base,'transactionId':'pending','status':'PENDING'}])
            if '/'+aid+'/balance' in url:return envelope({'accountId':aid,'currency':'AUD','currentBalance':'invalid' if self.badbalance and aid=='debt' else balance})
        raise AssertionError('Unexpected mock request')
class ParseTest(unittest.TestCase):
    def test_posted_pending_and_currency(self):
        d=today();t={'accountId':'id','transactionId':'a','status':'POSTED','amount':'-1.2300','description':'synthetic','postedDateTime':d.isoformat()+'T00:00:00+10:00'}
        self.assertEqual(parse_transactions([t,t,{**t,'status':'PENDING'}],'id',d,d)[0][3],-123)
        with self.assertRaises(FeedError):parse_transactions([{**t,'currency':'USD'}],'id',d,d)
        with self.assertRaises(FeedError):parse_transactions([t,{**t,'amount':'-2'}],'id',d,d)
        with self.assertRaises(FeedError):parse_transactions([{**t,'postedDateTime':None}],'id',d,d)
        self.assertEqual(parse_transactions([t],'id',d-timedelta(days=2),d-timedelta(days=1)),[])
    def test_balance_sign(self):
        self.assertEqual(parse_balance({'accountId':'id','currency':'AUD','currentBalance':'-90.00'},'id','debt'),9000)
        with self.assertRaises(FeedError):parse_balance({'accountId':'id','currency':'AUD','currentBalance':'90.00'},'id','debt')
@unittest.skipUnless(sqlcipher3,'SQLCipher dependency installed in add-on image')
class LiveTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.p=Path(self.tmp.name);self.ledger=Ledger(self.p/'finance.sqlite3');Planning(self.ledger)
        self.ledger.enable_encryption('synthetic database password for tests')
        self.second=self.ledger.create_account('Second cash','CommBank','cash')
        self.setup=OpenfeedSetup(self.p);self.provider=Provider()
        self.live=OpenfeedLive(self.ledger,self.setup,{},self.provider)
        self.preview=OpenfeedPreview(self.setup,self.provider)
        key=run(['genpkey','-algorithm','RSA','-pkeyopt','rsa_keygen_bits:2048'])
        dpop=run(['genpkey','-algorithm','RSA','-pkeyopt','rsa_keygen_bits:2048'])
        self.candidates={digest('openfeed:'+a):{'type':t} for a,t in [('cash1','cash'),('cash2','cash'),('saving','savings'),('debt','debt')]}
        self.mapping=dict(zip(self.candidates,[1,self.second,2,3]))
        self.ledger.openfeed_mappings(self.candidates,self.mapping)
        self.preview.current={'owner':'owner','stage':'connected','deadline':time.monotonic()+900,'client':CLIENT,'kid':'synthetic','app_key':key,'dpop_key':dpop,'grant':GRANT,'refresh':'synthetic-initial-refresh','mapping_candidates':self.candidates}
    def reset_attempt(self):
        with self.ledger.db() as c:c.execute('UPDATE openfeed_live SET last_attempt=0 WHERE id=1')
    def test_full_sync_restart_and_dedup(self):
        d=today().isoformat()
        self.assertTrue(self.live.enable(self.preview,'owner',d,True)['ok'])
        self.assertIsNone(self.preview.current)
        self.live.sync()
        self.assertEqual(self.ledger.stats()['transactions'],4,self.live.status())
        self.assertEqual(self.ledger.accounts()[2]['balance_minor'],9000)
        self.assertEqual(self.ledger.accounts()[0]['balance_minor'],10000)
        self.assertEqual(self.ledger.accounts()[0]['balance_source'],'openfeed')
        self.assertNotIn('synthetic-rotated',json.dumps(self.live.status()))
        with self.assertRaises(ValueError):self.ledger.manual(1,d,'3','Overlap','Other','income')
        with self.assertRaises(ValueError):self.ledger.openfeed_mappings(self.candidates,{**self.mapping,list(self.candidates)[0]:None})
        self.reset_attempt()
        self.ledger=Ledger(self.ledger.path,'synthetic database password for tests')
        self.live=OpenfeedLive(self.ledger,self.setup,{},self.provider)
        self.live.sync()
        self.assertEqual(self.provider.refreshes,2)
        self.assertEqual(self.ledger.stats()['transactions'],4)
        with self.ledger.db() as c:self.assertIn('synthetic-rotated-2',c.execute('SELECT credentials FROM openfeed_live').fetchone()[0])
        with self.ledger.db() as c:self.assertEqual(c.execute("SELECT count(*) FROM balance_snapshots WHERE source='openfeed'").fetchone()[0],4)
        self.reset_attempt();self.provider.changed=True;self.live.sync()
        self.assertIn('changed',self.live.status()['result']);self.assertEqual(self.ledger.stats()['transactions'],4)
        self.reset_attempt();self.provider.revoked=True;self.live.sync()
        self.assertFalse(self.live.status()['enabled'])
        with self.ledger.db() as c:self.assertIsNone(c.execute('SELECT credentials FROM openfeed_live').fetchone()[0])
        self.assertFalse(self.live.status()['running'])
    def test_overlap_and_atomic_failure(self):
        d=today().isoformat();self.ledger.manual(1,d,'3','Existing','Other','income')
        with self.assertRaises(FeedError):self.live.enable(self.preview,'owner',d,True)
        self.assertIsNotNone(self.preview.current)
    def test_balance_validation_no_partial_commit(self):
        self.live.enable(self.preview,'owner',today().isoformat(),True);self.provider.badbalance=True;self.live.sync()
        self.assertEqual(self.ledger.stats()['transactions'],0)
        self.assertIsNone(self.live.status()['last_success'])
        self.assertTrue(self.live.stop()['ok']);self.assertFalse(self.live.status()['enabled'])
if __name__=='__main__':unittest.main()
