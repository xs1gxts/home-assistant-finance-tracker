import tempfile
import unittest
import sys
import subprocess
import json
import stat
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from openfeed_setup import OpenfeedSetup

class RegistrationTests(unittest.TestCase):
    def test_key_encrypted_and_stable(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);o=OpenfeedSetup(p)
            self.assertFalse(o.view()['registered_key'])
            self.assertEqual(list(p.iterdir()),[])
            password='test-only-passphrase-long'
            r=o.generate(password)
            self.assertTrue(r['registered_key'])
            self.assertEqual(set(r['jwks']['keys'][0]),{'kty','alg','use','kid','n','e'})
            key=o.root/'client.pem'
            self.assertTrue(key.read_text().startswith('-----BEGIN ENCRYPTED PRIVATE KEY-----'))
            self.assertEqual(stat.S_IMODE(key.stat().st_mode),0o600)
            self.assertEqual(stat.S_IMODE(o.root.stat().st_mode),0o700)
            self.assertEqual(o.generate('another-long-test-passphrase'),r)
            self.assertNotIn(password,key.read_text())
            result=subprocess.run(['openssl','pkey','-in',str(key),'-passin','stdin','-noout'],input=(password+'\n').encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            self.assertEqual(result.returncode,0)
            result=subprocess.run(['openssl','pkey','-in',str(key),'-passin','stdin','-noout'],input=b'wrong\n',stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            self.assertNotEqual(result.returncode,0)
    def test_invalid_does_not_generate(self):
        with tempfile.TemporaryDirectory() as d:
            o=OpenfeedSetup(d)
            for password in ('short',None,'x'*16+'\n'):
                with self.assertRaises(ValueError):o.generate(password)
            self.assertFalse(o.root.exists())
    def test_public_key_file_never_echoes_private_fields(self):
        with tempfile.TemporaryDirectory() as d:
            o=OpenfeedSetup(d);o.generate('test-only-passphrase-long')
            p=o.root/'public.jwks.json';j=json.loads(p.read_text());j['keys'][0]['d']='test';p.write_text(json.dumps(j))
            with self.assertRaises(ValueError):o.view()
