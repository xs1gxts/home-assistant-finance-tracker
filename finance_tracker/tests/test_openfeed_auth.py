import sys,tempfile,unittest,base64,json,hashlib
from pathlib import Path
from urllib.parse import urlsplit,parse_qs,urlencode
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from openfeed_setup import OpenfeedSetup,b64
from openfeed_auth import OpenfeedPreview,FeedError,ApiError,ISSUER,RESOURCE
CLIENT='app-00000000-0000-4000-8000-000000000001'
GRANT='00000000-0000-4000-8000-000000000002'
def parts(token):
    return [json.loads(base64.urlsafe_b64decode(s+'='*(-len(s)%4))) for s in token.split('.')[:2]]
class Mock:
    def __init__(self):self.calls=[];self.par=None;self.nonce=False;self.refresh_grant=GRANT;self.revoked=False
    def request(self,url,body=None,headers=None):
        self.calls.append((url,body,headers))
        if url.endswith('openid-configuration'):
            return {'issuer':ISSUER,'pushed_authorization_request_endpoint':ISSUER+'/par','authorization_endpoint':ISSUER+'/authorize','token_endpoint':ISSUER+'/token'},{}
        if url==ISSUER+'/par':
            self.par=body
            return {'request_uri':'urn:ietf:params:oauth:request_uri:synthetic'},{}
        if url==ISSUER+'/token':
            if not self.nonce:
                self.nonce=True;e=ApiError(400,'use_dpop_nonce');e.nonce='synthetic-nonce';raise e
            d={'access_token':'synthetic-access','refresh_token':'synthetic-refresh','token_type':'DPoP','expires_in':3600}
            if body['grant_type']=='refresh_token':d['authorization_details']=[{'grant_id':self.refresh_grant}]
            return d,{}
        if self.revoked:raise ApiError(403,'disclosure_grant_required')
        if '/transactions' in url:return {'version':'V1','data':[{'transactionId':'test','accountId':'example='}],'links':{}},{}
        if '/banking/accounts' in url:return {'version':'V1','data':[{'accountId':'example=','providerName':'Commonwealth Bank','displayName':'Example','maskedNumber':'xxxx1234'}],'links':{}},{}
        raise AssertionError(url)
class TestOpenfeed(unittest.TestCase):
    def setUp(self):
        self.d=tempfile.TemporaryDirectory();self.addCleanup(self.d.cleanup)
        self.setup=OpenfeedSetup(Path(self.d.name));self.password='test-signing-key-passphrase';self.setup.generate(self.password)
        self.mock=Mock();self.p=OpenfeedPreview(self.setup,self.mock);self.addCleanup(self.p.clear)
    def auth(self):
        r=self.p.start('owner',CLIENT,self.password)
        self.assertEqual(r['stage'],'authorize');self.assertEqual(urlsplit(r['url']).hostname,'auth.openfeed.au')
        self.assertEqual(self.mock.par['client_id'],CLIENT)
        self.assertEqual(self.mock.par['resource'],RESOURCE)
        self.assertEqual(self.mock.par['scope'],'openid offline_access openfeed-au:data:banking:read')
        header,claim=parts(self.mock.par['client_assertion'])
        self.assertEqual(header['alg'],'PS256');self.assertEqual(claim['aud'],ISSUER)
        callback=self.mock.par['redirect_uri']+'?'+urlencode({'iss':ISSUER,'state':self.mock.par['state'],'code':'synthetic-code'})
        self.assertNotIn('access_token',r)
        return self.p.authorize('owner',callback)
    def connect(self):
        r=self.auth();self.assertEqual(r['stage'],'consent')
        redirect=parse_qs(urlsplit(r['url']).query)['redirectUri'][0]
        return self.p.consent('owner',redirect+'?'+urlencode({'consented':'true','grantId':GRANT}))
    def test_complete_flow(self):
        self.assertEqual(self.connect(),{'stage':'connected'})
        tokens=[x for x in self.mock.calls if x[0].endswith('/token')]
        self.assertEqual(parts(tokens[1][2]['DPoP'])[1]['nonce'],'synthetic-nonce')
        self.assertEqual(tokens[1][1]['code_challenge'] if 'code_challenge' in tokens[1][1] else b64(hashlib.sha256(tokens[1][1]['code_verifier'].encode()).digest()),self.mock.par['code_challenge'])
        self.assertNotEqual(parts(tokens[0][2]['DPoP'])[1]['jti'],parts(tokens[1][2]['DPoP'])[1]['jti'])
        r=self.p.preview('owner');self.assertEqual(r['accounts'][0]['recent_count'],1)
        self.assertNotIn('example=',json.dumps(r))
        proof=parts(self.mock.calls[-1][2]['DPoP'])[1]
        self.assertEqual(proof['htu'],RESOURCE+'/v1/banking/accounts/example=/transactions')
        self.assertEqual(proof['ath'],b64(hashlib.sha256(b'synthetic-access').digest()))
        self.assertEqual(self.p.state('other'),{'stage':'idle'})
        self.mock.revoked=True
        with self.assertRaises(ApiError):self.p.preview('owner')
        self.assertEqual(self.p.state('owner'),{'stage':'idle'})
    def test_state_mismatch_no_exchange(self):
        self.p.start('owner',CLIENT,self.password)
        cb=self.mock.par['redirect_uri']+'?iss='+ISSUER+'&state=wrong&code=synthetic'
        with self.assertRaises(FeedError):self.p.authorize('owner',cb)
        self.assertFalse(any(x[0].endswith('/token') for x in self.mock.calls))
    def test_grant_mismatch(self):
        self.mock.refresh_grant='00000000-0000-4000-8000-000000000003'
        with self.assertRaises(FeedError):self.connect()
        self.assertEqual(self.p.state('owner'),{'stage':'idle'})
        self.assertFalse(any(x[0].startswith(RESOURCE) for x in self.mock.calls))
    def test_wrong_passphrase(self):
        with self.assertRaises(FeedError):self.p.start('owner',CLIENT,'wrong-passphrase-1234')
        self.assertEqual(self.mock.calls,[])
