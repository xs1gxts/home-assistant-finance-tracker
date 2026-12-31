"""Local Openfeed registration, no bank or Openfeed network calls.
Only the public JWKS is returned. The encrypted signing key is kept in private
add-on storage, and its separate unlock passphrase is not persisted.
"""
import base64
import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

def b64(data):
    return base64.urlsafe_b64encode(data).decode().rstrip('=')

class OpenfeedSetup:
    def __init__(self, data):
        self.root=Path(data)/'openfeed-registration'
        self.lock=threading.Lock()

    def view(self):
        if not self.root.exists():
            return {'registered_key':False,'stage':'Generate the public registration key.'}
        if not self.root.is_dir() or not (self.root/'client.pem').is_file():
            raise ValueError('Registration files are incomplete. Restore your private key backup.')
        try:
            jwks=json.loads((self.root/'public.jwks.json').read_text())
            k=jwks['keys'][0]
            if set(k)!={'kty','alg','use','kid','n','e'} or k['kty']!='RSA' or k['alg']!='PS256' or k['use']!='sig' or k['e']!='AQAB' or not re.fullmatch(r'[A-Za-z0-9_-]{342}',k['n']) or not re.fullmatch(r'[A-Za-z0-9_-]{16,64}',k['kid']) or len(jwks['keys'])!=1:
                raise ValueError
        except (OSError,ValueError,TypeError,KeyError,IndexError):
            raise ValueError('Public registration file is invalid. Restore your private key backup.') from None
        return {'registered_key':True,'jwks':{'keys':[k]},'stage':'Public key ready. Register your private application in Openfeed.'}

    def generate(self, password):
        if not isinstance(password,str) or not 16<=len(password)<=128 or any(ord(c)<32 or ord(c)==127 for c in password):
            raise ValueError('Use a separate key unlock passphrase of 16–128 characters, without control characters.')
        with self.lock:
            if self.root.exists():
                return self.view()
            temp=Path(tempfile.mkdtemp(prefix='.openfeed-',dir=self.root.parent))
            try:
                key=temp/'client.pem'
                # Passphrase via pipe, never command-line arguments, environment or logs.
                secret=password.encode('utf-8')+b'\n'
                def run(args):
                    return subprocess.run(['openssl',*args],input=secret,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=30,check=True).stdout
                run(['genpkey','-algorithm','RSA','-pkeyopt','rsa_keygen_bits:2048','-pkeyopt','rsa_keygen_pubexp:65537','-aes-256-cbc','-pass','stdin','-out',str(key)])
                key.chmod(0o600)
                output=run(['rsa','-in',str(key),'-passin','stdin','-noout','-modulus']).decode().strip()
                if not re.fullmatch(r'Modulus=[0-9A-Fa-f]{512}',output):
                    raise ValueError('Unexpected OpenSSL public key output.')
                n=b64(bytes.fromhex(output.split('=',1)[1]))
                jwks={'keys':[{'kty':'RSA','alg':'PS256','use':'sig','kid':secrets.token_urlsafe(18),'n':n,'e':'AQAB'}]}
                public=temp/'public.jwks.json'
                public.write_text(json.dumps(jwks,indent=2)+'\n')
                public.chmod(0o600)
                os.rename(temp,self.root)
                return self.view()
            except (OSError,subprocess.SubprocessError,UnicodeError):
                raise ValueError('Local key generation failed. Check the add-on logs and retry.') from None
            finally:
                if temp.exists():shutil.rmtree(temp)
