"""Local integration tests: python -m unittest -v test_app.py"""
import http.cookiejar
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, Request, build_opener
import server

class Client:
    def __init__(self, base):
        self.base=base
        self.cookies=http.cookiejar.CookieJar()
        self.opener=build_opener(HTTPCookieProcessor(self.cookies))
        self.csrf=''
    def req(self,path,data=None,method='GET',csrf=True,origin=None):
        headers={'Accept':'application/json'}
        if data is not None:headers['Content-Type']='application/json'
        if csrf and self.csrf and method!='GET':headers['X-CSRF-Token']=self.csrf
        if origin:headers['Origin']=origin
        request=Request(self.base+path, data=json.dumps(data).encode() if data is not None else None,headers=headers,method=method)
        try:
            with self.opener.open(request) as r:
                raw=r.read();return r.status, json.loads(raw) if r.headers.get('Content-Type','').startswith('application/json') else raw
        except HTTPError as e:
            return e.code,json.loads(e.read())
    def register(self,email,pharmacy,demo=False):
        status,data=self.req('/api/register',{'email':email,'full_name':'Kiểm thử Nhà thuốc','pharmacy_name':pharmacy,'password':'securepass-2026','password_confirm':'securepass-2026','accept':True,'demo':demo},'POST')
        if status!=201:raise AssertionError((status,data))
        self.get_me()
    def login(self,email,password='securepass-2026'):
        status,data=self.req('/api/login',{'email':email,'password':password},'POST')
        if status!=200:raise AssertionError((status,data))
        self.get_me()
    def get_me(self):
        status,data=self.req('/api/me');self.csrf=data.get('csrf','');return status,data

class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();server.DB_FILE=Path(cls.tmp.name)/'test.sqlite3'
        server.init_database();cls.http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
        cls.thread=threading.Thread(target=cls.http.serve_forever,daemon=True);cls.thread.start()
        cls.base='http://127.0.0.1:'+str(cls.http.server_port)
    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown();cls.http.server_close();cls.thread.join(timeout=4);cls.tmp.cleanup()
    def setUp(self):
        server.RATE.clear()

    def test_01_registration_and_login(self):
        a=Client(self.base)
        self.assertEqual(a.req('/api/products')[0],401)
        self.assertEqual(a.req('/api/register',{'email':'a@demo.vn','pharmacy_name':'Nhà thuốc A','full_name':'A Admin','password':'securepass-2026','password_confirm':'securepass-2026','accept':False},'POST')[0],400)
        a.register('first@demo.vn','Nhà thuốc A',demo=True)
        status,me=a.get_me();self.assertEqual(status,200);self.assertEqual(me['user']['pharmacy_name'],'Nhà thuốc A');self.assertTrue(me['user']['demo'])
        self.assertEqual(len(a.req('/api/products')[1]['products']),6)
        self.assertEqual(a.req('/api/products',{'name':'X'},'POST',csrf=False)[0],403)
        self.assertEqual(a.req('/api/products',{'name':'X'},'POST',origin='https://attacker.test')[0],403)
        self.assertEqual(a.req('/server.py')[0],404)
        self.assertEqual(a.req('/pharmavision.sqlite3')[0],404)
        self.assertEqual(a.req('/api/logout',method='POST')[0],200)
        self.assertEqual(a.req('/api/products')[0],401)
        self.assertEqual(a.req('/api/login',{'email':'first@demo.vn','password':'wrong'},'POST')[0],401)
        a.login('first@demo.vn')
        self.assertEqual(a.req('/api/products')[0],200)
    def test_02_tenant_isolation_and_fefo(self):
        a=Client(self.base);a.register('tenant-a@test.vn','Tenant A')
        b=Client(self.base);b.register('tenant-b@test.vn','Tenant B')
        self.assertEqual(len(a.req('/api/products')[1]['products']),0)
        code,r=a.req('/api/products',{'name':'Test Medicine','active':'Sample','strength':'10mg','price':10000,'reorder_point':10},'POST');self.assertEqual(code,201);pid=r['id']
        self.assertEqual(len(b.req('/api/products')[1]['products']),0)
        self.assertEqual(b.req('/api/stock/import',{'product_id':pid,'qty':100,'lot':'A1','expires':'2088-06-30'},'POST')[0],404)
        # insert two batches, earliest expiry must be consumed first
        self.assertEqual(a.req('/api/stock/import',{'product_id':pid,'qty':10,'lot':'A-NEW','expires':'2088-06-30','cost':900},'POST')[0],200)
        self.assertEqual(a.req('/api/stock/import',{'product_id':pid,'qty':5,'lot':'A-OLD','expires':'2087-06-30'},'POST')[0],200)
        self.assertEqual(a.req('/api/sales',{'pharmacist_verified':True,'items':[{'product_id':pid,'qty':100}]},'POST')[0],409)
        self.assertEqual(a.req('/api/products')[1]['products'][0]['stock'],15)
        code,sale=a.req('/api/sales',{'pharmacist_verified':True,'items':[{'product_id':pid,'qty':7}]},'POST')
        self.assertEqual(code,201);self.assertEqual(sale['total'],70000)
        lots={x['lot']:x['qty'] for x in a.req('/api/products')[1]['products'][0]['batches']}
        self.assertEqual(lots['A-OLD'],0);self.assertEqual(lots['A-NEW'],8)
        self.assertEqual(a.req('/api/sales')[1]['sales'][0]['lines'][0]['qty'],5)
        self.assertEqual(len(b.req('/api/sales')[1]['sales']),0)
        # register recall in one tenant; hold must not affect other
        code,r=a.req('/api/recalls',{'lot':'A-NEW','reason':'Thông báo thu hồi kiểm thử','source':'Nhà phân phối'},'POST')
        self.assertEqual(code,201);self.assertEqual(r['matched'],1)
        self.assertEqual(a.req('/api/sales',{'pharmacist_verified':True,'items':[{'product_id':pid,'qty':1}]},'POST')[0],409)
        self.assertEqual(a.req('/api/stock/hold',{'batch_id':a.req('/api/products')[1]['products'][0]['batches'][1]['id'],'hold':False,'reason':'Thử mở lại'},'POST')[0],409)
        self.assertEqual(a.req('/api/dashboard')[1]['metrics']['products'],1)
        self.assertEqual(b.req('/api/dashboard')[1]['metrics']['products'],0)
    def test_03_staff_permissions_and_data_consent(self):
        a=Client(self.base);a.register('tenant-c@test.vn','Tenant C')
        self.assertEqual(a.req('/api/users',{'email':'staff-c@test.vn','full_name':'Nhân viên C','password':'staffpass-2026','role':'staff'},'POST')[0],201)
        staff=Client(self.base);staff.login('staff-c@test.vn','staffpass-2026')
        self.assertEqual(staff.req('/api/users')[0],403)
        self.assertEqual(staff.req('/api/recalls',{'lot':'A','reason':'Some reason','source':'Some source'},'POST')[0],403)
        self.assertEqual(staff.req('/api/customers',{'name':'Bệnh nhân thử','allergies':'Chưa rõ','consent':False},'POST')[0],400)
        status,result=staff.req('/api/customers',{'name':'Khách demo','phone':'0900000000','consent':True,'allergies':'Thông tin mô phỏng'},'POST')
        self.assertEqual(status,201)
        self.assertEqual(staff.req('/api/customers/'+str(result['id']),method='DELETE')[0],403)
        self.assertEqual(a.req('/api/customers/'+str(result['id']),method='DELETE')[0],200)
        self.assertEqual(a.req('/api/customers')[1]['customers'],[])
        self.assertEqual(a.req('/api/password',{'old_password':'bad','new_password':'newsecurepass-2026'},'POST')[0],403)
        self.assertEqual(a.req('/api/password',{'old_password':'securepass-2026','new_password':'newsecurepass-2026'},'POST')[0],200)
        self.assertEqual(a.req('/api/forecast')[0],200)
        self.assertEqual(a.req('/api/copilot',{'question':'Paracetamol'},'POST')[0],200)
    def test_04_rx_checks_and_expired(self):
        a=Client(self.base);a.register('tenant-d@test.vn','Tenant D')
        _,p=a.req('/api/products',{'name':'Thuốc Rx Demo','requires_rx':True,'price':20000},'POST');pid=p['id']
        a.req('/api/stock/import',{'product_id':pid,'lot':'EXPIRED','expires':'2022-04-01','qty':20},'POST')
        self.assertEqual(a.req('/api/sales',{'items':[{'product_id':pid,'qty':1}],'pharmacist_verified':True,'rx_verified':True,'prescription_code':'P-1'},'POST')[0],409)
        a.req('/api/stock/import',{'product_id':pid,'lot':'VALID','expires':'2088-04-01','qty':20},'POST')
        self.assertEqual(a.req('/api/sales',{'items':[{'product_id':pid,'qty':1}],'pharmacist_verified':True},'POST')[0],400)
        self.assertEqual(a.req('/api/sales',{'items':[{'product_id':pid,'qty':1}],'pharmacist_verified':True,'rx_verified':True},'POST')[0],400)
        self.assertEqual(a.req('/api/sales',{'items':[{'product_id':pid,'qty':1}],'pharmacist_verified':True,'rx_verified':True,'prescription_code':'P-1'},'POST')[0],201)
    def test_catalog_and_references(self):
        admin=Client(self.base)
        admin.register('catalog@test.vn','Catalog A')
        other=Client(self.base)
        other.register('independent@test.vn','Catalog B')
        product={'name':'Sản phẩm thử','strength':'Dòng một\nDòng hai','sku':'TEST-01','dosage':'Theo nhãn','side_effects':'Theo tài liệu'}
        status, saved=admin.req('/api/products',product,'POST')
        self.assertEqual(status,201)
        self.assertEqual(admin.req('/api/products',product,'POST')[0],409)
        product.update(id=saved['id'], name='Tên đã sửa')
        self.assertEqual(other.req('/api/products/edit',product,'POST')[0],404)
        self.assertEqual(admin.req('/api/products/edit',product,'POST')[0],200)
        item=admin.req('/api/products')[1]['products'][0]
        for field,value in product.items():
            self.assertEqual(item[field],value)
        source={'title':'Tài liệu kiểm thử','text':'Trang đầu\fMẫu tham chiếu SKU'}
        self.assertEqual(admin.req('/api/references',source,'POST')[0],200)
        query={'question':'tham chiếu'}
        hits=admin.req('/api/copilot',query,'POST')[1]['sources']
        self.assertEqual(hits,[{'title':source['title'],'page':2,'excerpt':'Mẫu tham chiếu SKU'}])
        self.assertEqual(other.req('/api/references')[1]['documents'],[])
        self.assertEqual(other.req('/api/copilot',query,'POST')[1]['sources'],[])

    def test_05_static(self):
        c=Client(self.base)
        self.assertEqual(c.req('/api/health'),(200,{'ok':True}))
        for path in ('/','/login','/register','/app','/operations.js','/workspace.js','/styles.css','/mobile.css','/mobile.js','/app.css'):
            status,blob=c.req(path)
            self.assertEqual(status,200)
            self.assertGreater(len(blob),50)

    def test_06_mobile_assets_and_navigation(self):
        c=Client(self.base)
        for path in ('/mobile.css','/mobile.js'):
            status,blob=c.req(path)
            self.assertEqual(status,200)
            self.assertGreater(len(blob),200)
        status,html=c.req('/app')
        self.assertEqual(status,200)
        html=html.decode('utf-8')
        self.assertIn('id="mobileBottomNav"',html)
        self.assertIn('data-mobile-page="sales"',html)
        self.assertIn('viewport-fit=cover',html)

    def test_07_design_system_assets(self):
        client = Client(self.base)
        for path in ('/design.css','/design.js'):
            status, payload = client.req(path)
            self.assertEqual(status, 200)
            self.assertGreater(len(payload), 500)
        for path in ('/','/login','/register','/app'):
            status, payload = client.req(path)
            self.assertEqual(status, 200)
            html = payload.decode('utf-8')
            self.assertIn('href="/app.css"', html)
            self.assertIn('src="/design.js"', html)
        status, payload = client.req('/app')
        html = payload.decode('utf-8')
        self.assertIn('id="headerQuickSearch"', html)
        self.assertIn('id="headerQuickSale"', html)

    def test_08_vietnamese_font_and_svg_icons(self):
        client = Client(self.base)
        for path in ('/typography.css','/icons.js'):
            status, payload = client.req(path)
            self.assertEqual(status, 200)
            self.assertGreater(len(payload), 500)
        status, sheet = client.req('/typography.css')
        self.assertIn(b'--pv-font:Arial', sheet)
        status, icons = client.req('/icons.js')
        self.assertIn(b'createElementNS', icons)
        for path in ('/','/login','/register','/app'):
            status, response = client.req(path)
            self.assertEqual(status, 200)
            html = response.decode('utf-8')
            self.assertIn('charset="UTF-8"', html.lower().replace('charset="utf-8"','charset="UTF-8"'))
            self.assertNotIn('fonts.googleapis.com', html)
            self.assertIn('href="/app.css"', html)
            self.assertIn('src="/icons.js"', html)

    def test_09_system_font_without_google_dependency(self):
        client = Client(self.base)
        for path in ('/','/login','/register','/app'):
            status, response = client.req(path)
            self.assertEqual(status, 200)
            html = response.decode('utf-8')
            self.assertNotIn('fonts.googleapis.com', html)
            self.assertNotIn('fonts.gstatic.com', html)
            self.assertIn('href="/app.css"', html)
        status, response = client.req('/typography.css')
        self.assertEqual(status, 200)
        css = response.decode('utf-8')
        self.assertIn("--pv-font:Arial", css)
        self.assertIn(".section-kicker,.section-kicker.light", css)
        self.assertNotIn("'Be Vietnam Pro'", css)

    def test_workspace_roboto_and_default_assistant(self):
        c=Client(self.base)
        html=c.req('/app')[1]
        for subset in ('latin','vietnamese'):
            path=f'/fonts/roboto-{subset}-wght-normal.woff2'
            self.assertIn(path.encode(),html)
            self.assertTrue(c.req(path)[1].startswith(b'wOF2'))
        for page in ('/','/login','/register'):
            self.assertNotIn(b'/fonts/roboto-',c.req(page)[1])
        self.assertNotIn(b'id="useAI"',c.req('/workspace.js')[1])

    def test_10_unified_stylesheet_and_asset_pipeline(self):
        import importlib.util
        builder = Path(__file__).resolve().parent / 'tools' / 'build_assets.py'
        spec = importlib.util.spec_from_file_location('pharmora_css_build', builder)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        expected = module.build_css()
        bundled = (Path(__file__).resolve().parent / 'static' / 'app.css').read_text(encoding='utf-8')
        self.assertEqual(bundled, expected)
        self.assertIn('font-family:Arial', bundled)
        self.assertIn('.pv-sale-no-results', bundled)
        self.assertIn('.section-kicker', bundled)
        client = Client(self.base)
        status, response = client.req('/app.css')
        self.assertEqual(status, 200)
        self.assertEqual(response.decode('utf-8'), bundled)
        for path in ('/','/login','/register','/app'):
            status, payload = client.req(path)
            self.assertEqual(status, 200)
            html = payload.decode('utf-8')
            self.assertEqual(html.count('rel="stylesheet"'), 1)
            self.assertIn('href="/app.css"', html)
        status, response = client.req('/app')
        html = response.decode('utf-8')
        self.assertIn('id="mobileBottomNav"', html)
        self.assertIn('id="headerQuickSearch"', html)


    def test_checkout_retries_do_not_duplicate_stock(self):
        client=Client(self.base)
        client.register('retry-check@test.vn','Kho kiểm thử')
        status,product=client.req('/api/products',{'name':'Thuốc kiểm thử giao dịch','price':15000,'barcode':'8931234567890'},'POST')
        self.assertEqual(status,201)
        pid=product['id']
        self.assertEqual(client.req('/api/stock/import',{'product_id':pid,'lot':'SAFE-01','expires':'2029-12-30','qty':10},'POST')[0],200)
        payload={'items':[{'product_id':pid,'qty':3}],'pharmacist_verified':True,'request_id':'retry_request_00001'}
        status,first=client.req('/api/sales',payload,'POST')
        self.assertEqual(status,201)
        status,repeat=client.req('/api/sales',payload,'POST')
        self.assertEqual(status,201)
        self.assertTrue(repeat['replayed'])
        self.assertEqual(repeat['id'],first['id'])
        self.assertEqual(client.req('/api/products')[1]['products'][0]['stock'],7)
        self.assertEqual(client.req('/api/sales',{**payload,'items':[{'product_id':pid,'qty':2}]},'POST')[0],409)
        self.assertEqual(client.req('/api/products')[1]['products'][0]['stock'],7)

    def test_barcode_conflict_and_invalid_pdf(self):
        client=Client(self.base)
        client.register('barcode-check@test.vn','Kho mã vạch thử')
        status,product=client.req('/api/products',{'name':'Thuốc barcode A','barcode':'8931234567891'},'POST')
        self.assertEqual(status,201)
        self.assertEqual(client.req('/api/products',{'name':'Thuốc barcode B','barcode':'8931234567891'},'POST')[0],409)
        status,other=client.req('/api/products',{'name':'Thuốc barcode C','barcode':'8931234567892'},'POST')
        self.assertEqual(status,201)
        self.assertEqual(client.req('/api/products/edit',{'id':other['id'],'name':'Thuốc barcode C','barcode':'8931234567891'},'POST')[0],409)
        self.assertEqual(client.req('/api/references',{'title':'Tài liệu lỗi','pdf':'invalid-base64!'},'POST')[0],400)

    def test_available_and_history(self):
        a=Client(self.base)
        a.register('history@test.vn','Lịch sử')
        pid=a.req('/api/products',dict(name='Thuốc thử',active='Sample',strength='10mg',price=10000,reorder_point=10),'POST')[1]['id']
        for lot,expiry,qty in [('OLD','2020-01-01',20),('HOLD','2090-01-01',20),('GOOD','2090-01-01',5)]:
            code,r=a.req('/api/stock/import',dict(product_id=pid,qty=qty,lot=lot,expires=expiry),'POST')
            self.assertEqual(code,200,r)
            if lot=='HOLD':
                self.assertEqual(a.req('/api/stock/hold',dict(batch_id=r['batch_id'],hold=True,reason='Kiểm tra'),'POST')[0],200)
        dash=a.req('/api/dashboard')[1]
        self.assertEqual(dash['metrics']['stock_units'],45)
        self.assertEqual(dash['metrics']['low_stock'],1)
        self.assertTrue(any(x['type']=='low' for x in dash['alerts']))
        self.assertEqual(a.req('/api/forecast')[1]['rows'][0]['stock'],5)
        for qty in (1,2):
            code,r=a.req('/api/sales',dict(pharmacist_verified=True,items=[dict(product_id=pid,qty=qty)]),'POST')
            self.assertIn(code,[200,201],r)
        r=a.req('/api/sales?size=1&page=2&q=good')[1]
        self.assertEqual(r['stats']['revenue'],30000)
        self.assertEqual(r['stats']['orders'],2)
        self.assertEqual(r['sales'][0]['lines'][0]['qty'],1)
        self.assertEqual(a.req('/api/sales?q=thuoc')[1]['stats']['orders'],2)
        self.assertEqual(a.req('/',method='HEAD'),(200,b''))
        self.assertEqual(a.req('/api/sales?q=hold')[1]['stats']['orders'],0)
        self.assertEqual(a.req('/api/sales?size=0')[0],400)
        self.assertEqual(a.req('/api/forecast?days=bad')[0],400)

    def test_ocr_label_fields(self):
        result=server.label_fields('Số lô SX: aB1234   NSX: 03/05/2025   HSD: 31/12/2028')
        self.assertEqual(result,{'lot_candidates':['aB1234'],'date_candidates':['2028-12-31']})
        self.assertEqual(server.label_fields('NSX 2025-01-01 HSD 31/02/2028 EXP 03/2029')['date_candidates'],[])
        self.assertEqual(server.label_fields('Lot No. F123 EXP 2029-09-01\nBatch 5123 Expiry: 01.02.2030')['date_candidates'],['2029-09-01','2030-02-01'])

    def test_missing_ocr_engine(self):
        from unittest.mock import patch
        a=Client(self.base)
        self.assertEqual(a.req('/api/ocr/status')[0],401)
        a.register('ocr@example.vn','OCR test')
        with patch.object(server.shutil,'which',return_value=None):
            self.assertFalse(a.req('/api/ocr/status')[1]['ready'])
            self.assertEqual(a.req('/api/ocr',{'image_data':'data:image/png;base64,AA=='},'POST')[0],503)

    def test_reports_receipts_and_stock_log(self):
        a=Client(self.base);a.register('analytics@test.vn','Báo cáo')
        b=Client(self.base);b.register('separate@test.vn','Nhà thuốc khác')
        product=dict(name='Mẫu bán',price=30000,unit='chai',active='Vitamin')
        pid=a.req('/api/products',product,'POST')[1]['id']
        for lot in ('ABC','DEF'):
            self.assertEqual(a.req('/api/stock/import',dict(product_id=pid,lot=lot,qty=3,expires='2090-12-31'),'POST')[0],200)
        item=dict(product_id=pid,qty=5,expected_price=12000)
        payload=dict(items=[item],pharmacist_verified=True)
        self.assertEqual(a.req('/api/sales',payload,'POST')[0],409)
        self.assertEqual(a.req('/api/products')[1]['products'][0]['sellable'],6)
        item['expected_price']=30000
        sid=a.req('/api/sales',payload,'POST')[1]['id']
        product.update(id=pid,name='Đổi tên',price=60000,unit='hộp')
        self.assertEqual(a.req('/api/products/edit',product,'POST')[0],200)
        bill='/api/receipt?id='+str(sid)
        receipt=a.req(bill)[1]
        self.assertEqual(len(receipt['lines']),2)
        self.assertEqual(receipt['lines'][0]['product_name'],'Mẫu bán')
        self.assertEqual(receipt['lines'][1]['unit'],'chai')
        self.assertEqual(receipt['total'],150000)
        self.assertEqual(a.req('/api/sales?q=mau')[1]['stats']['orders'],1)
        report=a.req('/api/reports')[1]
        self.assertEqual((report['revenue'],report['orders']),(150000,1))
        self.assertEqual(report['products'][0]['orders'],1)
        self.assertEqual(report['products'][0]['qty'],5)
        self.assertEqual(a.req('/api/movements?kind=sale&q=abc')[1]['count'],1)
        self.assertEqual(b.req('/api/movements')[1]['count'],0)
        self.assertEqual(b.req('/api/reports')[1]['revenue'],0)
        self.assertEqual(b.req(bill)[0],404)
        self.assertEqual(Client(self.base).req('/api/reports')[0],401)
        self.assertEqual(a.req('/api/reports?start=2020-01-01&end=2021-02-01')[0],400)
        self.assertEqual(a.req('/api/movements?kind=invalid')[0],400)
        self.assertEqual(a.req('/api/reports?start=bad')[0],400)
        self.assertEqual(a.req('/api/reports?start=2025-01-02&end=2025-01-01')[0],400)

    def test_staff_status(self):
        admin=Client(self.base);admin.register('boss@test.vn','Nhà thuốc A')
        other=Client(self.base);other.register('second@test.vn','Nhà thuốc B')
        creds=dict(full_name='Nhân viên',email='worker@test.vn',password='securepass-2026')
        self.assertEqual(admin.req('/api/users',creds,'POST')[0],201)
        staff=Client(self.base);staff.login(creds['email'])
        owner,user=admin.req('/api/users')[1]['users']
        url='/api/users/status'
        block={'id':user['id'],'enabled':False}
        self.assertEqual(staff.req(url,block,'POST')[0],403)
        self.assertEqual(other.req(url,block,'POST')[0],404)
        self.assertEqual(admin.req(url,dict(id=owner['id'],enabled=False),'POST')[0],404)
        self.assertEqual(admin.req(url,block,'POST',csrf=False)[0],403)
        self.assertEqual(admin.req(url,block,'POST')[0],200)
        self.assertEqual(staff.req('/api/products')[0],401)
        self.assertEqual(staff.req('/api/login',creds,'POST')[0],401)
        self.assertEqual(admin.req(url,dict(id=user['id'],enabled=True),'POST')[0],200)
        self.assertEqual(staff.req('/api/products')[0],401)
        staff.login(creds['email'])

    def test_backup_and_reopen(self):
        from tools.backup import snapshot,daily
        from contextlib import closing
        import sqlite3
        client=Client(self.base);client.register('snapshot@test.vn','Kiểm tra sao lưu')
        with tempfile.TemporaryDirectory() as tmp,server.database() as db:
            db.execute("UPDATE pharmacies SET name='Bản chụp' WHERE name='Kiểm tra sao lưu'")
            backup=snapshot(server.DB_FILE,tmp)
            with closing(sqlite3.connect(backup)) as restored:
                self.assertEqual(restored.execute("SELECT COUNT(*) FROM pharmacies WHERE name='Bản chụp'").fetchone()[0],1)
                self.assertEqual(restored.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            for i in range(15):daily(server.DB_FILE,tmp)
            self.assertEqual(len(list((Path(tmp)/'daily').glob('*.sqlite3'))),14)
            self.assertTrue(backup.exists())
            with self.assertRaises(FileNotFoundError):snapshot(Path(tmp)/'missing.db',tmp)
        server.init_database()
        self.assertEqual(client.req('/api/me')[1]['user']['pharmacy_name'],'Bản chụp')

    def test_openrouter_default_is_scoped(self):
        from unittest.mock import patch
        a=Client(self.base);a.register('router1@test.vn','Pharmacy A',True)
        b=Client(self.base);b.register('router2@test.vn','Pharmacy B')
        uid=a.get_me()[1]['user']['id']
        options={'OPENROUTER_MODEL':'private/test-model','OPENROUTER_API_KEY':'unit-test-only','PHARMORA_AI_USER_IDS':str(uid)}
        with patch.dict(server.os.environ,options),patch('copilot.http.client.HTTPSConnection') as http:
            self.assertEqual(a.req('/api/copilot/status')[1],{'configured':True})
            self.assertFalse(b.req('/api/copilot/status')[1]['configured'])
            query={'question':'Thuốc nào cần nhập thêm?'}
            self.assertEqual(a.req('/api/copilot',dict(query,use_ai=False),'POST')[1]['mode'],'local')
            self.assertEqual(b.req('/api/copilot',query,'POST')[1]['mode'],'local')
            http.assert_not_called()
            result=http.return_value.getresponse.return_value
            result.status=200
            result.read.return_value=json.dumps({'choices':[{'message':{'content':json.dumps(dict(intent='low',term='',days=1))}}]}).encode()
            status,report=a.req('/api/copilot',query,'POST')
            self.assertEqual(status,200)
            self.assertEqual(report['mode'],'ai')
            self.assertNotIn('openrouter',str(report).lower())
            self.assertNotIn('private/test-model',str(report))
            self.assertIn('Natri clorid',report['answer'])
            self.assertNotIn('unit-test-only',str(report))
            args=http.return_value.request.call_args.args
            self.assertEqual(args[1],'/api/v1/chat/completions')
            payload=json.loads(args[2])
            self.assertEqual(payload['messages'][1]['content'],query['question'])
            self.assertTrue(payload['provider']['zdr'])
            self.assertNotIn('Natri clorid',str(payload))
            self.assertNotIn('router1@test.vn',str(payload))

    def test_openrouter_fallbacks(self):
        from unittest.mock import patch
        a=Client(self.base);a.register('router3@test.vn','Pharmacy C',True)
        with patch('copilot.config',return_value=('unit-test-only','example')),patch('copilot.http.client.HTTPSConnection') as http:
            result=http.return_value.getresponse.return_value
            result.status=402
            query=dict(question='Paracetamol',use_ai=True)
            d=a.req('/api/copilot',query,'POST')[1]
            self.assertTrue(d['notice'])
            self.assertNotIn('openrouter',str(d).lower())
            self.assertNotIn('số dư',str(d))
            self.assertEqual(d['matches'][0]['sellable'],96)
            result.status=200
            result.read.return_value=b'invalid'
            self.assertEqual(a.req('/api/copilot',query,'POST')[1]['mode'],'local')
            http.return_value.request.side_effect=TimeoutError()
            self.assertEqual(a.req('/api/copilot',query,'POST')[1]['mode'],'local')

    def test_copilot_local_calculations(self):
        from unittest.mock import patch
        a=Client(self.base);a.register('router4@test.vn','Pharmacy D',True)
        b=Client(self.base);b.register('router5@test.vn','Pharmacy E')
        p=a.req('/api/products')[1]['products'][0]
        self.assertEqual(a.req('/api/sales',dict(pharmacist_verified=True,items=[dict(product_id=p['id'],qty=2)]),'POST')[0],201)
        with patch('copilot.config',return_value=('unit-test-only','example')),patch('copilot.plan') as plan:
            def ask(client,intent):
                plan.return_value=(dict(intent=intent,term='',days=30),'')
                return client.req('/api/copilot',dict(question='Tra cứu',use_ai=True),'POST')[1]['answer']
            self.assertIn('13.000',ask(a,'revenue'))
            self.assertIn('0 đơn',ask(b,'revenue'))
            self.assertIn('Vitamin C',ask(a,'expiry'))
            self.assertIn('Cetirizine',ask(a,'expired'))
            self.assertNotIn('Vitamin C',ask(b,'expiry'))
            self.assertIn('không chẩn đoán',ask(a,'unsupported'))


    def test_ledger_and_recall(self):
        a=Client(self.base)
        a.register('ledger@test.vn','Test ledger')
        def post(path,**data):
            status,result=a.req('/api/'+path,data,'POST')
            self.assertLess(status,300,result)
            return result
        pid=post('products',name='Item',price=30000,reorder_point=25)['id']
        for cost,lot in [(10000,'LotA'),(20000,'lota')]:
            post('stock/import',product_id=pid,qty=2,pack_size=5,lot=lot,expires='2090-01-01',cost=cost*5,supplier='ABC')
        self.assertEqual(a.req('/api/forecast')[1]['rows'][0]['suggested'],5)
        sale=dict(items=[dict(product_id=pid,qty=2)],payment='cash',cash=50000,pharmacist_verified=True)
        self.assertEqual(a.req('/api/sales',sale,'POST')[0],400)
        sale['cash']=100000
        sid=post('sales',**sale)['id']
        self.assertEqual(a.req('/api/receipt?id='+str(sid))[1]['cash'],100000)
        post('finance/expense',reason='Electricity',amount=1000)
        f=a.req('/api/reports')[1]['finance']
        self.assertEqual(f['cost']['total'],30000)
        self.assertEqual(f['suppliers'][0]['total'],300000)
        self.assertEqual(f['expenses'][0]['amount'],1000)
        self.assertEqual(f['payments'][0]['total'],60000)
        self.assertIn('60.000',post('copilot',question='Doanh thu 7 ngày qua?',use_ai=False)['answer'])
        self.assertIn('Xin chào',post('copilot',question='Chào bạn!',use_ai=False)['answer'])
        self.assertEqual(post('recalls',lot='LOTA',reason='Test recall')['matched'],1)
        void=dict(id=sid,reason='Test cancellation',not_delivered=True)
        post('sales/void',**void)
        self.assertEqual(a.req('/api/sales/void',void,'POST')[0],409)
        self.assertEqual(a.req('/api/reports')[1]['revenue'],0)
        product=a.req('/api/products')[1]['products'][0]
        self.assertEqual((product['stock'],product['sellable']),(20,0))
        self.assertEqual(a.req('/api/forecast')[1]['rows'][0]['sold_30d'],0)

    def test_customer_phone_and_revocation(self):
        a=Client(self.base)
        a.register('contacts@test.vn','Test CRM')
        cid=a.req('/api/customers',dict(name='An',phone='0901234567',consent=True,allergies='test'),'POST')[1]['id']
        data=dict(name='Anh',phone='+84 901 234 567')
        self.assertEqual(a.req('/api/customers',data,'POST')[0],409)
        self.assertLess(a.req('/api/customers/edit',dict(data,id=cid),'POST')[0],300)
        c=a.req('/api/customers')[1]['customers'][0]
        self.assertEqual((c['name'],c['consent_at'],c['allergies']),('Anh',None,''))

    def test_shift_discount_refund(self):
        a=Client(self.base);a.register('work@pv.vn','Work',True)
        def op(action,**data):
            status,r=a.req('/api/operations',dict(action=action,**data),'POST')
            self.assertEqual(status,200,r)
            return r
        op('open',amount=50000)
        op('campaign',percent=10,until_day='2099-12-31')
        products=a.req('/api/products')[1]['products']
        p=next(x for x in products if x['barcode']=='8936000000101')
        self.assertEqual(p['sale_price'],28800)
        self.assertTrue(all(x['sale_price']==x['price'] for x in products if x['requires_rx']))
        cid=a.req('/api/customers',dict(name='Lan'),'POST')[1]['id']
        order=dict(payment='cash',cash=30000,customer_id=cid,items=[dict(product_id=p['id'],qty=1)],pharmacist_verified=True)
        sid=a.req('/api/sales',order,'POST')[1]['id']
        self.assertEqual(a.req('/api/customers')[1]['customers'][0]['points'],2)
        state=lambda:a.req('/api/operations')[1]
        self.assertEqual(state()['shift']['expected'],78800)
        refund=dict(id=sid,reason='Hàng trả',reference='PC123',confirmed=True)
        op('refund',**refund)
        self.assertEqual(a.req('/api/operations',dict(action='refund',**refund),'POST')[0],400)
        self.assertEqual(state()['shift']['expected'],50000)
        self.assertIn('PAR-0427',state()['refunds'][0]['items'])
        self.assertEqual(a.req('/api/customers')[1]['customers'][0]['points'],0)
        self.assertEqual(a.req('/api/reports')[1]['revenue'],0)
        self.assertEqual(next(x for x in a.req('/api/products')[1]['products'] if x['id']==p['id'])['stock'],p['stock']-1)
        op('close',amount=49000,id=state()['shift']['id'])
        self.assertEqual(state()['shifts'][0]['expected'],50000)

    def test_debt_scope(self):
        a=Client(self.base);a.register('debt@pv.vn','Debt')
        b=Client(self.base);b.register('other-debt@pv.vn','Other')
        path='/api/operations'
        debt=dict(action='debt',invoice='INV',supplier='NCC',due='2031-01-01',amount=60000)
        self.assertEqual(a.req(path,debt,'POST')[0],200)
        self.assertEqual(a.req(path,debt,'POST')[0],400)
        pay=dict(action='pay',amount=40000,id=a.req(path)[1]['debts'][0]['id'],paid=0)
        self.assertEqual(b.req(path,pay,'POST')[0],400)
        self.assertEqual(a.req(path,pay,'POST')[0],200)
        self.assertEqual(a.req(path,pay,'POST')[0],400)
        self.assertEqual(a.req(path,dict(pay,paid=40000),'POST')[0],400)
        self.assertEqual(len(a.req(path)[1]['payments']),1)

    def test_factor_login(self):
        import features,time
        a=Client(self.base);a.register('factor@pv.vn','Factors')
        path='/api/operations'
        payload={'password':'securepass-2026'}
        secret=a.req(path,dict(payload,action='setup'),'POST')[1]['secret']
        code=features.otp(secret,int(time.time()//30))
        recovery=a.req(path,dict(payload,action='enable',otp=code),'POST')[1]['recovery']
        user=dict(payload,email='factor@pv.vn')
        for token,want in [('',400),(code,400),(recovery,200),(recovery,400)]:
            self.assertEqual(a.req('/api/login',dict(user,otp=token),'POST')[0],want)

    def test_sepay_browser_and_trailing_slash(self):
        a=Client(self.base)
        for path in ('/api/sepay','/api/sepay/'):
            status,data=a.req(path)
            self.assertEqual(status,405)
            self.assertIn('/api/health',data['error'])
            self.assertEqual(a.req(path,{},'POST')[0],403)
        self.assertEqual(a.req('/api/health'),(200,{'ok':True}))

    def test_bank_confirmation(self):
        import hashlib,hmac,time
        from unittest.mock import patch
        a=Client(self.base);a.register('qr@pv.vn','QR Test',True)
        path='/api/operations'
        cfg=dict(SEPAY_PHARMACY_ID=str(a.req(path)[1]['ph']),SEPAY_ACCOUNT='1234',SEPAY_BANK='TEST',SEPAY_WEBHOOK_SECRET='test-secret')
        with patch.dict(server.os.environ,cfg):
            p=next(x for x in a.req('/api/products')[1]['products'] if x['barcode']=='8936000000101')
            code=a.req(path,dict(action='qr',amount=32000,items=[dict(product_id=p['id'],qty=1)]),'POST')[1]['code']
            sale=dict(payment='qr',qr=code,pharmacist_verified=True,items=[dict(product_id=p['id'],qty=1)])
            self.assertEqual(a.req('/api/sales',sale,'POST')[0],409)
            def send(amount,sign=True):
                payload=json.dumps(dict(id=123,code=code,transferType='in',transferAmount=amount,accountNumber='1234')).encode()
                ts=str(int(time.time()))
                sig=hmac.new(b'test-secret',ts.encode()+b'.'+payload,hashlib.sha256).hexdigest()
                headers={'Content-Type':'application/json','X-SePay-Timestamp':ts,'X-SePay-Signature':'sha256='+sig if sign else 'invalid'}
                try:
                    with a.opener.open(Request(self.base+'/api/sepay',data=payload,headers=headers)) as r:return r.status
                except HTTPError as e:return e.code
            self.assertEqual(send(32000,False),403)
            self.assertEqual(send(100),403)
            self.assertEqual(send(32000),200)
            self.assertEqual(send(32000),200)
            self.assertTrue(a.req(path,dict(action='check',code=code),'POST')[1]['paid'])
            self.assertEqual(a.req('/api/sales',sale,'POST')[0],201)
            self.assertEqual(a.req('/api/sales',sale,'POST')[0],409)
            self.assertEqual(a.req('/api/reports')[1]['revenue'],32000)

    def test_excel_catalog(self):
        import io,base64
        try:import openpyxl
        except ImportError:self.skipTest('Install openpyxl for XLSX')
        a=Client(self.base);a.register('xlsx@pv.vn','Excel')
        book=openpyxl.load_workbook(io.BytesIO(a.req('/catalog.xlsx')[1]))
        def upload():
            buf=io.BytesIO();book.save(buf)
            return a.req('/api/operations',dict(action='import',file=base64.b64encode(buf.getvalue()).decode()),'POST')
        book.active.append(['SKU1','Item','hộp',10000,'001',2,0])
        book.active.append(['SKU1','Item','hộp',10000,'002',2,1])
        self.assertEqual(upload()[0],400)
        self.assertFalse(a.req('/api/products')[1]['products'])
        book.active['A3']='SKU2'
        self.assertEqual(upload()[1]['count'],2)
        self.assertEqual(a.req('/api/products')[1]['products'][0]['barcode'],'002')

    def test_ridge_and_followup(self):
        import features
        self.assertTrue(features.demand(list(range(1,13)),1,14)[1])
        self.assertEqual(features.demand([1,2],2,14),(28,False))
        a=Client(self.base);a.register('follow@pv.vn','Follow',True)
        for q in ('Dự báo nhập hàng 30 ngày?', 'Công nợ nhà cung cấp?'):
            self.assertTrue(a.req('/api/copilot',dict(question=q,use_ai=False),'POST')[1]['answer'])
        query=dict(question='Giá bán?',context='Paracetamol 500mg',use_ai=False)
        self.assertEqual(a.req('/api/copilot',query,'POST')[1]['matches'][0]['price'],32000)


if __name__=='__main__':unittest.main()
