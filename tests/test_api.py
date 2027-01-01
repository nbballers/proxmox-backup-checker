import json,ssl,subprocess,tempfile,threading,unittest,shutil,os
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from proxmox_backup_checker.api import Client,collect,ApiError
from test_core import CFG
class Handler(BaseHTTPRequestHandler):
    mode='ok'; calls=[]
    def do_GET(self):
        type(self).calls.append((self.path,self.headers.get('Authorization')))
        code={'rate':429,'forbidden':403,'redirect':302}.get(type(self).mode,200)
        self.send_response(code)
        if code==302:self.send_header('Location','https://pve.example.invalid/')
        if type(self).mode in {'truncated','exact_length'}:
            self.send_header('Content-Length',str(len(b'{"data":[]}')+(10 if type(self).mode=='truncated' else 0)))
        self.end_headers()
        if type(self).mode in {'truncated','exact_length'}:self.wfile.write(b'{"data":[]}');return
        if type(self).mode=='malformed':self.wfile.write(b'{');return
        if type(self).mode in {'repeat_page','full_pages','missing_upid','valid_pages','malformed_upid'}:
            from urllib.parse import parse_qs,urlsplit
            offset=int(parse_qs(urlsplit(self.path).query).get('start',['0'])[0])
            count=100 if offset==0 or type(self).mode=='full_pages' else 1
            rows=[{'upid':f'UPID:node-a:{i+offset+1:08X}:00000001:70000000:vzdump:501:viewer@pve:'} for i in range(count)]
            if type(self).mode=='repeat_page' and offset:rows=[{'upid':'UPID:node-a:00000001:00000001:70000000:vzdump:501:viewer@pve:'}]
            if type(self).mode=='missing_upid':rows=[{}]
            if type(self).mode=='malformed_upid':rows=[{'upid':'not-a-task-id'}]
            self.wfile.write(json.dumps({'data':rows}).encode());return
        self.wfile.write(json.dumps({'data':[]}).encode())
    def log_message(self,*args):pass
class TransportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        exe=shutil.which('openssl') or (r'C:\Program Files\Git\mingw64\bin\openssl.exe' if os.name=='nt' and Path(r'C:\Program Files\Git\mingw64\bin\openssl.exe').exists() else None)
        if not exe:raise unittest.SkipTest('OpenSSL CLI unavailable for ephemeral loopback certificate')
        cls.tmp=tempfile.TemporaryDirectory(); p=Path(cls.tmp.name)
        cls.cert=str(p/'cert.pem'); key=str(p/'key.pem')
        subprocess.run([exe,'req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=localhost','-addext','subjectAltName=DNS:localhost,IP:127.0.0.1','-keyout',key,'-out',cls.cert],check=True,capture_output=True)
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(cls.cert,key);cls.server.socket=ctx.wrap_socket(cls.server.socket,server_side=True)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.base=f'https://127.0.0.1:{cls.server.server_address[1]}'
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join();cls.tmp.cleanup()
    def setUp(self):Handler.mode='ok';Handler.calls=[]
    def client(self,ca=True):return Client(self.base,'viewer@pve!checker=synthetic-secret',ca_file=self.cert if ca else None)
    def test_exact_gets(self):
        d=collect(dict(CFG,base_url=self.base),self.client()); self.assertIsInstance(d['inventory'],list)
        self.assertEqual(len(Handler.calls),5)
        self.assertEqual(Handler.calls[0][0],'/api2/json/cluster/resources?type=vm')
        self.assertTrue(all(x[1]=='PVEAPIToken=viewer@pve!checker=synthetic-secret' for x in Handler.calls))
    def test_forbidden(self):
        Handler.mode='forbidden';self.assertIsNone(collect(CFG,self.client())['inventory'])
    def test_rate(self):
        Handler.mode='rate'
        with self.assertRaisesRegex(ApiError,'HTTP_429'):self.client().inventory()
        self.assertEqual(len(Handler.calls),1)
    def test_redirect(self):
        Handler.mode='redirect'
        with self.assertRaisesRegex(ApiError,'REDIRECT_DENIED'):self.client().inventory()
        self.assertEqual(len(Handler.calls),1)
    def test_invalid_cert(self):
        with self.assertRaisesRegex(ApiError,'TLS_ERROR'):self.client(False).inventory()
        self.assertEqual(Handler.calls,[])
    def test_malformed(self):
        Handler.mode='malformed'
        with self.assertRaisesRegex(ApiError,'INVALID_JSON'):self.client().inventory()
    def test_truncated_content_length_rejected_even_with_valid_json(self):
        Handler.mode='truncated'
        with self.assertRaisesRegex(ApiError,'TRANSPORT_ERROR'):self.client().inventory()
    def test_complete_content_length_accepted(self):
        Handler.mode='exact_length'
        self.assertEqual(self.client().inventory(),[])
    def test_invalid_input(self):
        with self.assertRaises(ValueError):self.client().storage('../evil','vault')
        with self.assertRaises(ValueError):Client(self.base,'bad\r\nsecret')


    def test_inherited_sslkeylogfile_is_ignored(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            target=Path(d)/'must-not-exist.log'
            with patch.dict(os.environ,{'SSLKEYLOGFILE':str(target)}):
                c=self.client();self.assertEqual(c.inventory(),[])
                self.assertIsNone(c.context.keylog_filename)
            self.assertFalse(target.exists())
    def test_repeated_upid_across_pages(self):
        Handler.mode='repeat_page'
        with self.assertRaisesRegex(ApiError,'INVALID_PAGINATION'):self.client().tasks('node-a')
        self.assertEqual(len(Handler.calls),2)
    def test_missing_upid(self):
        Handler.mode='missing_upid'
        with self.assertRaisesRegex(ApiError,'INVALID_PAGINATION'):self.client().tasks('node-a')
    def test_full_page_bound(self):
        Handler.mode='full_pages'
        with self.assertRaisesRegex(ApiError,'TASK_HISTORY_TRUNCATED'):self.client().tasks('node-a')
        self.assertEqual(len(Handler.calls),10)


    def test_valid_distinct_second_page(self):
        Handler.mode='valid_pages'
        self.assertEqual(len(self.client().tasks('node-a')),101)
        self.assertEqual(len(Handler.calls),2)
    def test_malformed_upid(self):
        Handler.mode='malformed_upid'
        with self.assertRaisesRegex(ApiError,'INVALID_PAGINATION'):self.client().tasks('node-a')
