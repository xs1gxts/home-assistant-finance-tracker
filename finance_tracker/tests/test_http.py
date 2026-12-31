import os,subprocess,tempfile,sys,time,unittest,json,urllib.request,urllib.error,http.cookiejar,socket
from pathlib import Path
class HTTPTest(unittest.TestCase):
    def test_access_and_import(self):
        with tempfile.TemporaryDirectory() as folder:
            s=socket.socket();s.bind(('127.0.0.1',0));port=s.getsockname()[1];s.close()
            env=dict(os.environ,FINANCE_DEV='1',FINANCE_DATA=folder,FINANCE_PORT=str(port),FINANCE_PASSPHRASE='local-test-only-12345')
            proc=subprocess.Popen([sys.executable,str(Path(__file__).resolve().parents[1]/'app/server.py')],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            try:
                jar=http.cookiejar.CookieJar();opener=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
                base=f'http://127.0.0.1:{port}/'
                def request(path,data=None,csrf=None):
                    headers={}
                    if data is not None:headers['Content-Type']='application/json'
                    if csrf:headers['X-Finance-CSRF']=csrf
                    req=urllib.request.Request(base+path,data=json.dumps(data).encode() if data is not None else None,headers=headers)
                    try:
                        with opener.open(req,timeout=3) as r:return r.status,r.read()
                    except urllib.error.HTTPError as e:return e.code,e.read()
                for _ in range(50):
                    try:
                        if request('')[0]==200:break
                    except OSError:time.sleep(.1)
                self.assertEqual(request('api/accounts')[0],401)
                self.assertEqual(request('api/openfeed/setup')[0],401)
                self.assertEqual(request('api/openfeed/live')[0],401)
                self.assertEqual(request('api/ha/status')[0],401)
                self.assertEqual(request('api/portfolio')[0],401)
                self.assertEqual(request('api/insights')[0],401)
                self.assertEqual(request('api/system')[0],401)
                self.assertEqual(request('api/backup/download?name=2026-12-31.sqlite3')[0],401)
                self.assertEqual(request('api/login',{'passphrase':'wrong'})[0],401)
                status,body=request('api/login',{'passphrase':'local-test-only-12345'});self.assertEqual(status,200);csrf=json.loads(body)['csrf']
                self.assertEqual(request('api/accounts')[0],200)
                self.assertFalse(json.loads(request('api/ha/status')[1])['enabled'])
                self.assertEqual(request('api/ha/sync',{})[0],403)
                self.assertEqual(request('api/ha/sync',{},csrf)[0],202)
                data={'account_id':1,'csv':'30/12/2026,-10.00,COLES,100.00\n'}
                self.assertEqual(request('api/imports/preview',data)[0],403)
                status,body=request('api/imports/preview',data,csrf);self.assertEqual(status,200)
                data['sha256']=json.loads(body)['sha256']
                self.assertEqual(request('api/imports/commit',data,csrf)[0],200)
                self.assertIn(b'COLES',request('api/export.csv')[1])
                status,body=request('api/planning');self.assertEqual(status,200);self.assertIsNone(json.loads(body)['safe_to_spend']['estimate_minor'])
                self.assertEqual(request('api/planning/budget',{'category':'Groceries','period':'weekly','amount':'80'})[0],403)
                self.assertEqual(request('api/planning/budget',{'category':'Groceries','period':'weekly','amount':'80'},csrf)[0],200)
                self.assertEqual(json.loads(request('api/planning')[1])['budgets'][0]['amount_minor'],8000)
                self.assertEqual(request('planning.js')[0],200)
                self.assertEqual(request('dashboard.js')[0],200)
                self.assertEqual(request('portfolio.js')[0],200)
                self.assertEqual(request('insights.js')[0],200)
                self.assertEqual(request('system.js')[0],200)
                self.assertEqual(request('bank.js')[0],200)
                self.assertEqual(request('inbox.js')[0],200)
                self.assertEqual(request('openfeed.js')[0],200)
                self.assertFalse(json.loads(request('api/openfeed/setup')[1])['registered_key'])
                self.assertEqual(request('api/openfeed/key',{'passphrase':'local-test-only-12345'})[0],403)
                self.assertEqual(request('api/openfeed/key',{'passphrase':'local-test-only-12345'},csrf)[0],400)
                status,body=request('api/openfeed/key',{'passphrase':'synthetic-key-only-passphrase'},csrf);self.assertEqual(status,200)
                self.assertTrue(json.loads(body)['registered_key']);self.assertNotIn(b'PRIVATE KEY',body)
                self.assertEqual(request('api/openfeed/start',{},csrf)[0],400)
                self.assertEqual(request('api/openfeed/preview',{},csrf)[0],400)
                self.assertEqual(request('api/openfeed/preview',{},None)[0],403)
                self.assertEqual(request('api/openfeed/disconnect',{},csrf)[0],200)
                self.assertEqual(request('api/openfeed/live')[0],200)
                self.assertEqual(request('api/openfeed/enable',{},csrf)[0],400)
                self.assertEqual(request('api/openfeed/sync',{},csrf)[0],400)
                self.assertEqual(request('api/openfeed/stop',{})[0],403)
                self.assertFalse(json.loads(request('api/inbox/status')[1])['enabled'])
                self.assertEqual(request('api/inbox/scan',{},csrf)[0],400)
                self.assertFalse(json.loads(request('api/bank/status')[1])['enabled'])
                self.assertEqual(request('api/bank/accounts',{},csrf)[0],400)
                self.assertEqual(request('api/bank/sync',{},csrf)[0],400)
                self.assertEqual(request('api/system/check',{})[0],403)
                self.assertTrue(json.loads(request('api/system/check',{},csrf)[1])['ok'])
                status,body=request('api/backup',{},csrf);self.assertEqual(status,200)
                name=json.loads(body)['file'];self.assertEqual(request('api/backup/download?name=../finance.sqlite3')[0],400)
                status,body=request('api/backup/download?name='+name);self.assertEqual(status,200);self.assertTrue(body.startswith(b'SQLite format 3'))
                self.assertEqual(json.loads(request('api/system')[1])['version'],'1.3.2')
                self.assertEqual(request('api/manual',{'account_id':1,'date':'2026-12-30','amount':'2','description':'=1+1','category':'Other','kind':'income'},csrf)[0],200)
                self.assertIn(b"'=1+1",request('api/export.csv')[1])
                self.assertEqual(request('api/insights/ordinary',{'weekly':'70'})[0],403)
                self.assertEqual(request('api/insights/ordinary',{'weekly':'70'},csrf)[0],200)
                self.assertEqual(json.loads(request('api/insights')[1])['ordinary_weekly_minor'],7000)
                status,body=request('api/insights');self.assertEqual(status,200)
                week=json.loads(body)['weeks'][-1]
                self.assertEqual(request('api/insights/confirm',{'weeks':[week['week']],'fingerprints':{week['week']:week['fingerprint']},'confirmed':True},csrf)[0],200)
                self.assertTrue(json.loads(request('api/insights')[1])['weeks'][-1]['confirmed'])
                self.assertEqual(request('api/portfolio')[0],200)
                self.assertEqual(request('api/portfolio/holdings',{})[0],403)
                self.assertEqual(request('api/portfolio/holdings',{'account_id':4,'date':'2020-01-01','cash':'12','csv':'symbol,units','confirmed':True},csrf)[0],200)
                self.assertEqual(json.loads(request('api/portfolio')[1])['accounts'][0]['estimate']['value_minor'],1200)
                self.assertEqual(len(json.loads(request('api/transactions?category=Groceries&limit=5')[1])),1)
                self.assertEqual(len(json.loads(request('api/transactions?category=Fuel')[1])),0)

                self.assertEqual(request('api/logout',{},csrf)[0],200)
                self.assertEqual(request('api/accounts')[0],401)
                self.assertEqual(request('api/openfeed/setup')[0],401)
                self.assertEqual(request('api/openfeed/live')[0],401)
            finally:proc.terminate();proc.wait(timeout=5)
