"""PharmaVision AI local multi-tenant demonstration server.

Python standard library only. Security/compliance verification required before real deployment.
No online clinical or regulatory integrations are implied.
"""
import argparse
import copilot
import features
import unicodedata
import base64
import binascii
from contextlib import contextmanager
from datetime import date, timedelta, datetime
import hashlib
import hmac
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import subprocess
import threading
import time
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / 'static'
DB_FILE = Path(os.environ.get('PHARMAVISION_DB', str(ROOT / 'pharmavision.sqlite3'))).resolve()
SESSION_AGE = 12 * 3600
COOKIE_NAME = 'pv_session'
LOCK = threading.RLock()
RATE = {}
EMAIL_RE = re.compile(r'^[^\s@]{1,64}@[^\s@]{1,200}\.[^\s@]{2,}$')
ALLOWED_STATIC = {'/': 'index.html', '/index.html': 'index.html', '/login': 'login.html', '/register': 'register.html', '/app': 'workspace.html',
                  '/styles.css': 'styles.css', '/site.js': 'site.js', '/workspace.js': 'workspace.js', '/operations.js':'operations.js',
                  '/mobile.css': 'mobile.css', '/mobile.js': 'mobile.js',
                  '/design.css': 'design.css', '/design.js': 'design.js',
                  '/typography.css': 'typography.css', '/icons.js': 'icons.js',
                  '/app.css': 'app.css'}
for filename in ('suite.js','app.webmanifest','sw.js','mark.svg','offline.html'):
    ALLOWED_STATIC['/'+filename]=filename
for subset in ('latin','vietnamese'):
    font_path=f'fonts/roboto-{subset}-wght-normal.woff2'
    ALLOWED_STATIC['/'+font_path]=font_path


@contextmanager
def database():
    DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_FILE, timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    conn.execute('PRAGMA busy_timeout=15000')
    try:
        yield conn
    finally:
        conn.close()


def init_database():
    with database() as c:
        c.executescript('''
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS pharmacies (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL, demo INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY, pharmacy_id INTEGER NOT NULL REFERENCES pharmacies(id) ON DELETE CASCADE,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE, full_name TEXT NOT NULL,
                pass_hash TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('admin','staff')),
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                csrf TEXT NOT NULL, expires_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY, pharmacy_id INTEGER NOT NULL REFERENCES pharmacies(id) ON DELETE CASCADE,
                name TEXT NOT NULL, active TEXT NOT NULL DEFAULT '', strength TEXT NOT NULL DEFAULT '',
                form TEXT NOT NULL DEFAULT '', unit TEXT NOT NULL DEFAULT 'hộp', barcode TEXT NOT NULL DEFAULT '',
                price INTEGER NOT NULL DEFAULT 0 CHECK(price>=0), reorder_point INTEGER NOT NULL DEFAULT 20 CHECK(reorder_point>=0),
                requires_rx INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_products_ph ON products(pharmacy_id);
            CREATE TABLE IF NOT EXISTS batches (
                id INTEGER PRIMARY KEY, pharmacy_id INTEGER NOT NULL REFERENCES pharmacies(id) ON DELETE CASCADE,
                product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
                lot TEXT NOT NULL, expires TEXT NOT NULL, qty INTEGER NOT NULL DEFAULT 0 CHECK(qty>=0),
                supplier TEXT NOT NULL DEFAULT '', cost INTEGER NOT NULL DEFAULT 0 CHECK(cost>=0),
                status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','quarantine')),
                received_at TEXT NOT NULL, UNIQUE(pharmacy_id,product_id,lot)
            );
            CREATE INDEX IF NOT EXISTS idx_batches_ph ON batches(pharmacy_id,product_id,expires);
            CREATE TABLE IF NOT EXISTS customers (
                id INTEGER PRIMARY KEY, pharmacy_id INTEGER NOT NULL REFERENCES pharmacies(id) ON DELETE CASCADE,
                name TEXT NOT NULL, phone TEXT NOT NULL DEFAULT '', consent INTEGER NOT NULL DEFAULT 0,
                consent_at TEXT, allergies TEXT NOT NULL DEFAULT '', reported_meds TEXT NOT NULL DEFAULT '',
                care_notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sales (
                id INTEGER PRIMARY KEY, pharmacy_id INTEGER NOT NULL REFERENCES pharmacies(id) ON DELETE CASCADE,
                customer_id INTEGER REFERENCES customers(id) ON DELETE SET NULL,
                total INTEGER NOT NULL CHECK(total>=0), created_at TEXT NOT NULL,
                verified_by INTEGER NOT NULL REFERENCES users(id), prescription_code TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS sale_lines (
                id INTEGER PRIMARY KEY, sale_id INTEGER NOT NULL REFERENCES sales(id) ON DELETE CASCADE,
                product_id INTEGER NOT NULL REFERENCES products(id), batch_id INTEGER NOT NULL REFERENCES batches(id),
                qty INTEGER NOT NULL CHECK(qty>0), unit_price INTEGER NOT NULL CHECK(unit_price>=0)
            );
            CREATE INDEX IF NOT EXISTS sales_by_pharmacy ON sales(pharmacy_id,id);
            CREATE INDEX IF NOT EXISTS lines_by_sale ON sale_lines(sale_id);
            CREATE TABLE IF NOT EXISTS stock_moves (
                id INTEGER PRIMARY KEY, pharmacy_id INTEGER NOT NULL REFERENCES pharmacies(id) ON DELETE CASCADE,
                batch_id INTEGER NOT NULL REFERENCES batches(id), change_qty INTEGER NOT NULL,
                kind TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '', actor_id INTEGER REFERENCES users(id),
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS recalls (
                id INTEGER PRIMARY KEY, pharmacy_id INTEGER NOT NULL REFERENCES pharmacies(id) ON DELETE CASCADE,
                product_id INTEGER REFERENCES products(id), lot TEXT NOT NULL, reason TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT 'Nhập thủ công', created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS audit (
                id INTEGER PRIMARY KEY, pharmacy_id INTEGER NOT NULL REFERENCES pharmacies(id),
                actor_id INTEGER REFERENCES users(id), action TEXT NOT NULL, detail TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
        ''')


        c.execute("BEGIN IMMEDIATE")
        columns = {row['name'] for row in c.execute("PRAGMA table_info(products)")}
        for field in ('sku', 'dosage', 'side_effects'):
            if field not in columns:
                c.execute(f"ALTER TABLE products ADD COLUMN {field} TEXT NOT NULL DEFAULT ''")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS product_sku ON products(pharmacy_id, sku COLLATE NOCASE) WHERE sku != ''")
        c.execute("CREATE INDEX IF NOT EXISTS product_barcode_lookup ON products(pharmacy_id, barcode COLLATE NOCASE)")
        if 'enabled' not in {r['name'] for r in c.execute('PRAGMA table_info(users)')}:
            c.execute('ALTER TABLE users ADD COLUMN enabled INTEGER NOT NULL DEFAULT 1')
        line_columns={r['name'] for r in c.execute('PRAGMA table_info(sale_lines)')}
        for field in ('label','unit'):
            if field not in line_columns:
                c.execute(f'ALTER TABLE sale_lines ADD COLUMN {field} TEXT')
        c.execute('CREATE INDEX IF NOT EXISTS movements_by_date ON stock_moves(pharmacy_id,created_at)')
        c.execute('CREATE INDEX IF NOT EXISTS sales_by_date ON sales(pharmacy_id,created_at)')
        c.execute('CREATE INDEX IF NOT EXISTS expired_sessions ON sessions(expires_at)')
        sales_columns = {row['name'] for row in c.execute("PRAGMA table_info(sales)")}
        for field in ('request_key', 'request_hash'):
            if field not in sales_columns:
                c.execute(f"ALTER TABLE sales ADD COLUMN {field} TEXT NOT NULL DEFAULT ''")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS sale_idempotency ON sales(pharmacy_id, request_key) WHERE request_key != ''")
        c.execute("""CREATE TABLE IF NOT EXISTS reference_docs (
            id INTEGER PRIMARY KEY, pharmacy_id INTEGER NOT NULL REFERENCES pharmacies(id),
            title TEXT NOT NULL, content TEXT NOT NULL)""")
        for table,fields in {
            'sales':{'payment':"TEXT DEFAULT 'unknown'",'cash':'INTEGER','void_reason':'TEXT','void_at':'TEXT'},
            'sale_lines':{'cost_at_sale':'INTEGER'},
            'stock_moves':{'supplier':'TEXT','purchase_price':'INTEGER','pack_size':'INTEGER','pack_cost':'INTEGER'}
        }.items():
            known={r['name'] for r in c.execute(f'PRAGMA table_info({table})')}
            for key,definition in fields.items():
                if key not in known:c.execute(f'ALTER TABLE {table} ADD COLUMN {key} {definition}')
        c.execute('CREATE VIEW IF NOT EXISTS posted_sales AS SELECT * FROM sales WHERE void_reason IS NULL')
        c.execute("""CREATE TABLE IF NOT EXISTS expenses(
          id INTEGER PRIMARY KEY,pharmacy_id INTEGER REFERENCES pharmacies(id),
          actor INTEGER REFERENCES users(id),label TEXT,amount INTEGER,created_at TEXT)""")
        c.execute("""UPDATE batches SET status='quarantine' WHERE status='active' AND EXISTS(
          SELECT 1 FROM recalls r WHERE r.pharmacy_id=batches.pharmacy_id
          AND (r.product_id IS NULL OR r.product_id=batches.product_id) AND r.lot=batches.lot COLLATE NOCASE)""")
        features.migrate(c)
        c.commit()


def reference_text(data):
    if not data.get('pdf'):
        return require_text(data.get('text'), 'Nội dung tài liệu', 1, 1000000)
    try:
        raw = base64.b64decode(data['pdf'], validate=True)
    except (binascii.Error, ValueError, TypeError, KeyError):
        raise ApiError(400, 'Dữ liệu PDF base64 không hợp lệ.')
    if len(raw) > 3*1024*1024 or not raw.startswith(b'%PDF-'):
        raise ApiError(400, 'PDF không hợp lệ hoặc vượt 3 MB.')
    if not shutil.which('pdftotext'):
        raise ApiError(501, 'Máy chủ cần poppler-utils để đọc PDF. Có thể tải TXT hoặc dán văn bản.')
    try:
        result = subprocess.run(['pdftotext','-enc','UTF-8','-','-'], input=raw,
                                capture_output=True, timeout=15)
    except subprocess.TimeoutExpired:
        raise ApiError(400, 'PDF mất quá nhiều thời gian để đọc.')
    if result.returncode or not result.stdout.strip():
        raise ApiError(400, 'PDF không có lớp văn bản đọc được. Hãy OCR hoặc dán nội dung.')
    return require_text(result.stdout.decode('utf-8'), 'Nội dung PDF', 1, 1000000)


def reference_matches(conn, pharmacy, question):
    import math
    from collections import Counter
    def terms(text):return re.findall(r'\w{2,}',search_key(text))
    words=set(terms(question))-set('co la cua cho va nhu nao bao nhieu tai lieu'.split())
    if not words:return []
    docs=[];freq=Counter();length=0
    for doc in conn.execute('SELECT title,content FROM reference_docs WHERE pharmacy_id=?',(pharmacy,)):
        for page,body in enumerate(doc['content'].split('\f'),1):
            for line in body.splitlines():
                for start in range(0,len(line),520):
                    paragraph=line[start:start+600].strip()
                    tokens=terms(paragraph)
                    if not tokens:continue
                    length+=len(tokens)
                    counts=Counter(w for w in tokens if w in words)
                    freq.update(counts.keys())
                    docs.append((doc['title'],page,paragraph,counts,len(tokens)))
    hits=[]
    for title,page,text,counts,size in docs:
        if not counts:continue
        score=sum(math.log(1+(len(docs)-freq[w]+.5)/(freq[w]+.5))*n*2.2/
                  (n+1.2*(.25+.75*size*len(docs)/length)) for w,n in counts.items())
        score+=2*(search_key(question) in search_key(text))
        hits.append((score,title,page,text))
    hits.sort(key=lambda hit:-hit[0])
    hits=hits[:3]
    return [{'title':title,'page':page,'excerpt':excerpt} for _,title,page,excerpt in hits]


def search_key(value):
    text=unicodedata.normalize('NFD',(value or '').casefold().replace('đ','d'))
    return ''.join(ch for ch in text if not unicodedata.combining(ch))


def ocr_status():
    binary=shutil.which('tesseract')
    if not binary:
        return {'ready':False,'message':'Máy chủ chưa cài Tesseract OCR.'}
    try:
        info=subprocess.run([binary,'--list-langs'],capture_output=True,text=True,timeout=5)
    except (OSError,subprocess.TimeoutExpired):
        return {'ready':False,'message':'Không chạy được Tesseract trên máy chủ.'}
    available=set(info.stdout.split())
    langs=[lang for lang in ('vie','eng') if lang in available]
    if info.returncode or not langs:
        return {'ready':False,'message':'Máy chủ thiếu dữ liệu ngôn ngữ OCR (vie hoặc eng).'}
    return {'ready':True,'language':'+'.join(langs),
            'message':'Tesseract · '+('Tiếng Việt và tiếng Anh' if len(langs)==2 else
              'Tiếng Việt' if 'vie' in langs else 'Tiếng Anh · Chưa cài tiếng Việt')}


def label_fields(text):
    lots=[]; dates=[]
    for line in text.splitlines():
        line="".join(ch for ch in unicodedata.normalize("NFD",line) if not unicodedata.combining(ch))
        for match in re.finditer(r'\b(?:so\s*lo|lo(?:\s*sx)?|lot|batch)(?:\s+(?:no\.?|number|sx))?(?:\s*[:#.-]\s*|\s+)([a-z0-9][a-z0-9./-]{1,39})',line,re.I):
            value=match[1].rstrip('./-')
            if any(c.isdigit() for c in value) and value not in lots:lots.append(value)
        for match in re.finditer(r'\b(?:hsd|han (?:su )?dung|exp(?:iry|ires)?(?: date)?|use by)\s*[:.-]?\s*(\d{1,4})[./-](\d{1,2})[./-](\d{1,4})\b',line,re.I):
            a,b,c=match.groups()
            if len(a)==4:a,c=c,a
            if len(c)!=4:continue
            try:value=date(int(c),int(b),int(a)).isoformat()
            except ValueError:continue
            if value not in dates:dates.append(value)
    return {'lot_candidates':lots[:5],'date_candidates':dates[:6]}


def now():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def hash_password(pw):
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(pw.encode(),salt=salt,n=2**14,r=8,p=1,dklen=32)
    return 'scrypt$'+base64.b64encode(salt).decode()+'$'+base64.b64encode(digest).decode()


def verify_password(pw, enc):
    try:
        algo,salt,digest=enc.split('$')
        if algo!='scrypt':return False
        actual=hashlib.scrypt(pw.encode(),salt=base64.b64decode(salt),n=2**14,r=8,p=1,dklen=32)
        return hmac.compare_digest(actual,base64.b64decode(digest))
    except Exception:return False

DUMMY_HASH=hash_password('timing-placeholder-not-a-user')


def require_text(val, label, min_len=1, max_len=150):
    if not isinstance(val,str) or not min_len<=len(val.strip())<=max_len:
        raise ValueError(f'{label} cần {min_len}–{max_len} ký tự.')
    return val.strip()


def number(val,label,minimum=0,maximum=1000000000):
    if isinstance(val,bool):raise ValueError(f'{label} không hợp lệ.')
    try:
        parsed=int(val)
        if str(val).strip()!=str(parsed):raise ValueError()
    except (ValueError,TypeError):raise ValueError(f'{label} phải là số nguyên.')
    if not minimum<=parsed<=maximum:raise ValueError(f'{label} vượt giới hạn cho phép.')
    return parsed


def iso_date(value):
    if not isinstance(value,str):raise ValueError('Ngày hết hạn không hợp lệ.')
    try:
        if date.fromisoformat(value).isoformat()!=value:raise ValueError()
    except ValueError:raise ValueError('Ngày hết hạn phải theo định dạng YYYY-MM-DD.')
    return value


def audit(conn, pharmacy, actor, action, detail):
    conn.execute('INSERT INTO audit(pharmacy_id,actor_id,action,detail,created_at) VALUES(?,?,?,?,?)',
                 (pharmacy,actor,action,json.dumps(detail,ensure_ascii=False),now()))


def seed_demo(conn, pharmacy):
    """All demo rows are synthetic and tagged at pharmacy level."""
    samples=[
      ('Paracetamol 500mg','Paracetamol','500mg','viên','hộp','8936000000101',32000,30,0,'PAR-0427',150,96,'Dược phẩm Minh Họa'),
      ('Vitamin C 500mg','Acid ascorbic','500mg','viên','hộp','8936000000102',56000,24,0,'VIT-1226',14,25,'Dược phẩm Minh Họa'),
      ('Amoxicillin 500mg','Amoxicillin','500mg','viên nang','hộp','8936000000103',92000,20,1,'AMX-0527',220,47,'Dược phẩm Minh Họa'),
      ('Natri clorid 0,9%','Natri clorid','0,9%','dung dịch','chai','8936000000104',14000,25,0,'NCL-0827',300,14,'Dược phẩm Minh Họa'),
      ('Cetirizine 10mg','Cetirizine','10mg','viên','hộp','8936000000105',39000,22,0,'CET-1226',-5,43,'Dược phẩm Minh Họa'),
      ('Oresol','Hỗn hợp điện giải','','gói','gói','8936000000106',6500,35,0,'ORS-1027',450,123,'Dược phẩm Minh Họa'),
    ]
    for name,active,strength,form,unit,barcode,price,reorder,rx,lot,days_left,qty,supplier in samples:
        exp=(date.today()+timedelta(days=days_left)).isoformat()
        row=conn.execute('INSERT INTO products(pharmacy_id,name,active,strength,form,unit,barcode,price,reorder_point,requires_rx,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
            (pharmacy,name,active,strength,form,unit,barcode,price,reorder,rx,now()))
        pid=row.lastrowid
        b=conn.execute('INSERT INTO batches(pharmacy_id,product_id,lot,expires,qty,supplier,cost,status,received_at) VALUES(?,?,?,?,?,?,?,?,?)',
            (pharmacy,pid,lot,exp,qty,supplier,price//2,'active',now()))
        conn.execute('INSERT INTO stock_moves(pharmacy_id,batch_id,change_qty,kind,reason,created_at) VALUES(?,?,?,?,?,?)',
                     (pharmacy,b.lastrowid,qty,'initial','Dữ liệu mẫu',now()))


def normalized_error(e):
    return str(e) if isinstance(e,ValueError) else 'Không thể thực hiện thao tác.'


class ApiError(Exception):
    def __init__(self,status,message):super().__init__(message);self.status=status


class Handler(BaseHTTPRequestHandler):
    server_version='PharmaVisionLocal/1.0'

    def reply(self,status,payload,extra=None):
        raw=json.dumps(payload,ensure_ascii=False,allow_nan=False).encode()
        self.send_response(status)
        self.headers_common('application/json; charset=utf-8',len(raw),extra)
        if self.command!='HEAD':self.wfile.write(raw)

    def headers_common(self,ctype,length,extra=None):
        self.send_header('Content-Type',ctype)
        self.send_header('Content-Length',str(length))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Referrer-Policy','strict-origin-when-cross-origin')
        self.send_header('Permissions-Policy','geolocation=(), microphone=()')
        if extra:
            for k,v in extra.items():self.send_header(k,v)
        self.end_headers()

    def cookie(self, token='', clear=False):
        s=f'{COOKIE_NAME}={token}; Path=/; HttpOnly; SameSite=Lax'
        if os.getenv('PHARMAVISION_SECURE_COOKIE')=='1':s+='; Secure'
        return s+ ('; Max-Age=0' if clear else f'; Max-Age={SESSION_AGE}')

    def origin_ok(self):
        origin=self.headers.get('Origin')
        if not origin:return True
        host=self.headers.get('Host','')
        return origin in ('http://'+host,'https://'+host)

    def json_body(self):
        try:
            count=int(self.headers.get('Content-Length','0'))
            if count<=0 or count>6*1024*1024 or self.headers.get('Content-Type','').split(';')[0].strip()!='application/json':
                raise ApiError(400,'JSON không hợp lệ hoặc vượt quá 6 MB.')
            self.raw_body=self.rfile.read(count)
            data=json.loads(self.raw_body)
            if not isinstance(data,dict):raise ValueError()
            return data
        except (ValueError,TypeError,UnicodeDecodeError):raise ApiError(400,'Dữ liệu JSON không hợp lệ.')

    def me(self):
        try:
            cookie=SimpleCookie();cookie.load(self.headers.get('Cookie',''))
            token=cookie[COOKIE_NAME].value
        except Exception:return None
        with database() as c:
            user=c.execute('''SELECT u.id,u.pharmacy_id,u.email,u.full_name,u.role,p.name AS pharmacy_name,p.demo,s.csrf
              FROM sessions s JOIN users u ON u.id=s.user_id JOIN pharmacies p ON p.id=u.pharmacy_id
              WHERE s.token_hash=? AND u.enabled=1 AND s.expires_at>?''',(hashlib.sha256(token.encode()).hexdigest(),int(time.time()))).fetchone()
            return dict(user) if user else None

    def require(self,csrf=False,admin=False):
        u=self.me()
        if not u:raise ApiError(401,'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.')
        if admin and u['role']!='admin':raise ApiError(403,'Chỉ quản trị viên có quyền thao tác này.')
        if csrf and not hmac.compare_digest(self.headers.get('X-CSRF-Token',''),u['csrf']):
            raise ApiError(403,'Yêu cầu thiếu mã bảo vệ CSRF.')
        return u

    def rate_limit(self,subject,limit=8,seconds=300):
        key=(self.client_address[0],subject)
        current=time.monotonic()
        with LOCK:
            attempts=[t for t in RATE.get(key,[]) if current-t<seconds]
            if len(attempts)>=limit:raise ApiError(429,'Quá nhiều yêu cầu. Vui lòng thử lại sau.')
            RATE[key]=attempts+[current]

    def issue_session(self,conn,user_id):
        conn.execute('DELETE FROM sessions WHERE expires_at<=?',(int(time.time()),))
        if not conn.execute('SELECT 1 FROM users WHERE id=? AND enabled=1',(user_id,)).fetchone():
            raise ApiError(403,'Tài khoản đã ngừng hoạt động.')
        token=secrets.token_urlsafe(48)
        conn.execute('INSERT INTO sessions(token_hash,user_id,csrf,expires_at) VALUES(?,?,?,?)',
                   (hashlib.sha256(token.encode()).hexdigest(),user_id,secrets.token_urlsafe(30),int(time.time())+SESSION_AGE))
        return token

    def transaction(self,conn,fn):
        with LOCK:
            conn.execute('BEGIN IMMEDIATE')
            try:
                result=fn()
                conn.execute('COMMIT')
                return result
            except Exception:
                conn.execute('ROLLBACK')
                raise

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        try:
            path=urlsplit(self.path).path
            if path in ('/api/sepay','/api/sepay/'):
                return self.reply(405,{'error':'Webhook SePay chỉ nhận POST có chữ ký. Để kiểm tra máy chủ, mở /api/health.'},{'Allow':'POST'})
            if path.startswith('/api/'):
                result=self.get_api(path,parse_qs(urlsplit(self.path).query))
                self.reply(200,result)
                return
            if path=='/catalog.xlsx':
                self.require(admin=True)
                raw=features.template()
                self.send_response(200)
                self.headers_common('application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',len(raw))
                if self.command!='HEAD':self.wfile.write(raw)
                return
            filename=ALLOWED_STATIC.get(path)
            if filename is None:raise ApiError(404,'Không tìm thấy tài nguyên.')
            data=(STATIC/filename).read_bytes()
            typ=mimetypes.guess_type(filename)[0] or 'text/plain'
            self.send_response(200)
            self.headers_common('font/woff2' if filename.endswith('.woff2') else typ+'; charset=utf-8',len(data))
            if self.command!='HEAD':self.wfile.write(data)
        except (BrokenPipeError,ConnectionResetError):return
        except ApiError as e:self.reply(e.status,{'error':str(e)})
        except ValueError as e:self.reply(400,{'error':str(e)})
        except Exception as e:
            print('GET unexpected:',repr(e))
            self.reply(500,{'error':'Lỗi máy chủ.'})

    def get_api(self,path,params):
        if path=='/api/health':
            with database() as c:
                c.execute('SELECT enabled FROM users LIMIT 1')
                c.execute('SELECT label,unit FROM sale_lines LIMIT 1')
            return {'ok':True}
        if path=='/api/me':
            u=self.me()
            if not u:return {'authenticated':False}
            return {'authenticated':True,'csrf':u['csrf'], 'user':{k:u[k] for k in ('id','email','full_name','role','pharmacy_name','demo')}}
        user=self.require();ph=user['pharmacy_id']
        with database() as c:
            if path=='/api/operations':return features.status(c,user)
            if path=='/api/reports':
                report=analytics(c,ph,params)
                if user['role']=='admin':
                    keys=(ph,report['start'],report['end']+'T23:59:59.999999')
                    def rows(sql):return list(map(dict,c.execute(sql,keys)))
                    report['finance']={
                      'payments':rows('SELECT payment,SUM(total) total FROM posted_sales WHERE pharmacy_id=? AND created_at BETWEEN ? AND ? GROUP BY payment'),
                      'cost':rows('SELECT SUM(l.qty*l.cost_at_sale) total,COUNT(*)-COUNT(l.cost_at_sale) missing FROM posted_sales s JOIN sale_lines l ON s.id=l.sale_id WHERE s.pharmacy_id=? AND s.created_at BETWEEN ? AND ?')[0],
                      'suppliers':rows("SELECT supplier,SUM(COALESCE(change_qty/pack_size*pack_cost,change_qty*purchase_price)) total,COUNT(*) entries FROM stock_moves WHERE pharmacy_id=? AND created_at BETWEEN ? AND ? AND kind='import' AND purchase_price IS NOT NULL GROUP BY supplier ORDER BY total DESC"),
                      'expenses':rows('SELECT * FROM expenses WHERE pharmacy_id=? AND created_at BETWEEN ? AND ? ORDER BY id DESC'),
                      'staff':rows('SELECT u.full_name,COUNT(*) orders,SUM(total) total FROM posted_sales s JOIN users u ON u.id=s.verified_by WHERE s.pharmacy_id=? AND s.created_at BETWEEN ? AND ? GROUP BY u.id'),
                      'stock':dict(c.execute('SELECT SUM(qty*cost) total,SUM(CASE WHEN cost=0 AND qty>0 THEN 1 ELSE 0 END) missing FROM batches WHERE pharmacy_id=?',(ph,)).fetchone())}
                return report
            if path=='/api/movements':return movements(c,ph,params)
            if path=='/api/receipt':return receipt(c,ph,number(params.get('id',[''])[0],'Mã đơn',1))
            if path=='/api/dashboard':
                products=stock_summary(c,ph)
                today=date.today().isoformat()
                low=sum(p['stock']<p['reorder_point'] for p in products)
                expiry=c.execute('SELECT COUNT(*) FROM batches WHERE pharmacy_id=? AND qty>0 AND expires<=? AND status="active"',
                                 (ph,(date.today()+timedelta(days=60)).isoformat())).fetchone()[0]
                daily=c.execute('SELECT substr(created_at,1,10) day,SUM(total) amount,COUNT(*) orders FROM posted_sales WHERE pharmacy_id=? GROUP BY day ORDER BY day DESC LIMIT 7',(ph,)).fetchall()
                revenue=c.execute('SELECT COALESCE(SUM(total),0),COUNT(*) FROM posted_sales WHERE pharmacy_id=? AND substr(created_at,1,10)=?',(ph,today)).fetchone()
                recent=c.execute('SELECT id,total,created_at FROM posted_sales WHERE pharmacy_id=? ORDER BY id DESC LIMIT 6',(ph,)).fetchall()
                audit_recent=c.execute('SELECT action,detail,created_at FROM audit WHERE pharmacy_id=? ORDER BY id DESC LIMIT 6',(ph,)).fetchall()
                alerts=make_alerts(c,ph)
                return {'metrics':{'products':len(products),'stock_units':sum(p['physical'] for p in products),'low_stock':low,'expiry_risks':expiry,'revenue_today':revenue[0],'orders_today':revenue[1]},
                        'daily':[dict(x) for x in daily], 'recent_sales':[dict(x) for x in recent],
                        'recent_activity':[dict(x) for x in audit_recent], 'alerts':alerts, 'demo':bool(user['demo'])}
            if path=='/api/references':
                return {'documents':[dict(row) for row in c.execute('SELECT id,title,length(content) AS size FROM reference_docs WHERE pharmacy_id=? ORDER BY id DESC',(ph,))]}
            if path=='/api/products':
                rows=c.execute('SELECT * FROM products WHERE pharmacy_id=? ORDER BY id DESC',(ph,)).fetchall()
                batches=c.execute('SELECT * FROM batches WHERE pharmacy_id=? ORDER BY expires, id',(ph,)).fetchall()
                grouped={}
                for b in batches:grouped.setdefault(b['product_id'],[]).append(dict(b))
                percent=features.campaign(c,ph)['percent']
                return {'products':[{**dict(p),'sale_price':features.price(p,percent),'batches':grouped.get(p['id'],[]),'stock':sum(b['qty'] for b in grouped.get(p['id'],[])),
                                     'sellable':sum(b['qty'] for b in grouped.get(p['id'],[]) if b['expires']>=date.today().isoformat() and b['status']=='active')} for p in rows]}
            if path=='/api/customers':
                return {'customers':[dict(x) for x in c.execute('SELECT customers.*, (SELECT coalesce(sum(total/10000),0) FROM posted_sales WHERE customer_id=customers.id AND pharmacy_id=customers.pharmacy_id) points, (SELECT COUNT(*) FROM posted_sales sales WHERE sales.customer_id=customers.id AND sales.pharmacy_id=customers.pharmacy_id) AS purchases FROM customers WHERE pharmacy_id=? ORDER BY id DESC',(ph,))]}
            customer_history=re.fullmatch(r'/api/customers/(\d+)/history',path)
            if customer_history:
                cid=int(customer_history.group(1))
                person=c.execute('SELECT id,name FROM customers WHERE id=? AND pharmacy_id=?',(cid,ph)).fetchone()
                if not person:raise ApiError(404,'Không tìm thấy khách hàng.')
                history=c.execute('''SELECT s.id,s.total,s.created_at,s.prescription_code,
                    GROUP_CONCAT(COALESCE(sl.label,p.name) || ' × ' || sl.qty, '; ') AS items
                    FROM posted_sales s JOIN sale_lines sl ON sl.sale_id=s.id
                    JOIN products p ON p.id=sl.product_id
                    WHERE s.customer_id=? AND s.pharmacy_id=? GROUP BY s.id ORDER BY s.id DESC LIMIT 50''',(cid,ph)).fetchall()
                return {'history':[dict(x) for x in history]}
            if path=='/api/sales':
                page=number(params.get('page',['1'])[0],'Trang',1)
                size=number(params.get('size',['150'])[0],'Số đơn mỗi trang',1,150)
                query=params.get('q',[''])[0].strip().casefold()
                if len(query)>100:raise ValueError('Từ khóa quá dài.')
                c.create_function('fold',1,search_key)
                source=''' FROM posted_sales s LEFT JOIN customers c ON s.customer_id=c.id
                    LEFT JOIN users u ON s.verified_by=u.id WHERE s.pharmacy_id=?'''
                args=[ph]
                if query:
                    source+=" AND (instr(fold(c.name),?) OR instr(fold(s.prescription_code),?) OR instr(printf('pv-%05d',s.id),?) OR EXISTS (SELECT 1 FROM sale_lines l JOIN batches b ON b.id=l.batch_id JOIN products p ON p.id=l.product_id WHERE l.sale_id=s.id AND (instr(fold(b.lot),?) OR instr(fold(COALESCE(l.label,p.name)),?))))"
                    args.extend([search_key(query)]*5)
                c.execute('BEGIN')
                stats=c.execute('''SELECT COUNT(*) orders,COALESCE(SUM(s.total),0) revenue,
                    COUNT(NULLIF(s.prescription_code,'')) rx,COUNT(s.customer_id) linked'''+source,args).fetchone()
                page=min(page,max(1,(stats['orders']+size-1)//size))
                rows=c.execute('SELECT s.*,c.name customer_name,u.full_name operator'+source+
                    ' ORDER BY s.id DESC LIMIT ? OFFSET ?',args+[size,(page-1)*size]).fetchall()
                group={}
                if rows:
                    ids=[r['id'] for r in rows]
                    marks=','.join('?' for _ in ids)
                    lines=c.execute(f'''SELECT sl.*,COALESCE(sl.label,p.name) product_name,b.lot FROM sale_lines sl
                        JOIN products p ON p.id=sl.product_id JOIN batches b ON b.id=sl.batch_id
                        WHERE sl.sale_id IN ({marks}) ORDER BY sl.sale_id,b.expires,b.id''',ids)
                    for x in lines:group.setdefault(x['sale_id'],[]).append(dict(x))
                return {'stats':dict(stats),'page':page,'size':size,
                        'sales':[{**dict(r),'lines':group.get(r['id'],[])} for r in rows]}
            if path=='/api/recalls':
                return {'recalls':[dict(x) for x in c.execute('''SELECT r.*,p.name product_name FROM recalls r LEFT JOIN products p ON p.id=r.product_id WHERE r.pharmacy_id=? ORDER BY r.id DESC''',(ph,))]}
            if path=='/api/forecast':
                lead=number(params.get('lead',['7'])[0],'Thời gian giao hàng',1,90)
                horizon=number(params.get('days',['14'])[0],'Khoảng dự báo',1,90)
                return forecast(c,ph,lead,horizon)
            if path=='/api/users':
                self.require(admin=True)
                return {'users':[dict(x) for x in c.execute('SELECT id,email,full_name,role,enabled,created_at FROM users WHERE pharmacy_id=? ORDER BY id',(ph,))]}
            if path=='/api/audit':
                self.require(admin=True)
                return {'audit':[dict(x) for x in c.execute('SELECT a.*,u.full_name actor FROM audit a LEFT JOIN users u ON a.actor_id=u.id WHERE a.pharmacy_id=? ORDER BY a.id DESC LIMIT 100',(ph,))]}
            if path=='/api/copilot/status':
                settings=copilot.config(user['id'])
                return {'configured':bool(settings)}
            if path=='/api/ocr/status':return ocr_status()
            if path=='/api/ai/status':
                return {'inventory_forecast':'Hồi quy Ridge hoặc trung bình 30 ngày tùy lịch sử bán',
                        'ocr':ocr_status()['message'],
                        'barcode':'Browser BarcodeDetector (nếu được hỗ trợ) hoặc máy quét USB',
                        'drug_interactions':'Chưa kết nối kho tương tác lâm sàng đã thẩm định',
                        'drug_regulatory_api':'Chưa kết nối Hệ thống cơ sở dữ liệu về dược',
                        'zalo':'Chưa kết nối Zalo OA'}
        raise ApiError(404,'API không tồn tại.')

    def do_POST(self):
        try:
            if not self.origin_ok():raise ApiError(403,'Nguồn yêu cầu không được chấp nhận.')
            path=urlsplit(self.path).path
            if path in ('/api/sepay','/api/sepay/'):
                payload=self.json_body()
                with database() as c:
                    ok=self.transaction(c,lambda:features.webhook(c,self.headers,self.raw_body,payload))
                return self.reply(200 if ok else 403,{'success':ok})
            if path not in {'/api/operations','/api/register','/api/login','/api/logout','/api/password','/api/users','/api/products','/api/stock/import','/api/stock/adjust',
                            '/api/users/status','/api/finance/expense','/api/sales/void','/api/customers/edit','/api/stock/hold','/api/sales','/api/customers','/api/recalls','/api/ocr','/api/copilot','/api/references','/api/products/edit'}:
                raise ApiError(404,'API không tồn tại.')
            data=self.json_body() if path!='/api/logout' else {}
            result,extra=self.post_api(path,data)
            self.reply(201 if path in ('/api/register','/api/products','/api/customers','/api/sales','/api/recalls','/api/users') else 200,result,extra)
        except (BrokenPipeError,ConnectionResetError):return
        except ApiError as e:self.reply(e.status,{'error':str(e)})
        except (ValueError,sqlite3.IntegrityError) as e:
            self.reply(400,{'error':normalized_error(e)})
        except Exception as e:
            print('POST unexpected',repr(e))
            self.reply(500,{'error':'Lỗi máy chủ. Không có dữ liệu nào được xác nhận.'})

    def post_api(self,path,data):
        if path=='/api/register':
            self.rate_limit('registration',5,3600)
            pharmacy=require_text(data.get('pharmacy_name'),'Tên nhà thuốc',3,100)
            full_name=require_text(data.get('full_name'),'Họ tên',2,90)
            email=require_text(data.get('email'),'Email',6,250).lower()
            pw=data.get('password','')
            if not EMAIL_RE.fullmatch(email):raise ApiError(400,'Email không hợp lệ.')
            if not isinstance(pw,str) or not 10<=len(pw)<=128:raise ApiError(400,'Mật khẩu cần tối thiểu 10 ký tự.')
            if data.get('password_confirm')!=pw:raise ApiError(400,'Nhập lại mật khẩu chưa khớp.')
            if data.get('accept') is not True:raise ApiError(400,'Cần xác nhận điều khoản sử dụng bản demo.')
            demo=data.get('demo') is True
            with database() as c:
                def work():
                    if c.execute('SELECT 1 FROM users WHERE email=? COLLATE NOCASE',(email,)).fetchone():raise ApiError(409,'Email đã được sử dụng.')
                    phid=c.execute('INSERT INTO pharmacies(name,created_at,demo) VALUES(?,?,?)',(pharmacy,now(),int(demo))).lastrowid
                    uid=c.execute('INSERT INTO users(pharmacy_id,email,full_name,pass_hash,role,created_at) VALUES(?,?,?,?,?,?)',
                                 (phid,email,full_name,hash_password(pw),'admin',now())).lastrowid
                    if demo:seed_demo(c,phid)
                    audit(c,phid,uid,'account.register',{'pharmacy':pharmacy,'demo':demo})
                    return self.issue_session(c,uid)
                token=self.transaction(c,work)
            return {'ok':True}, {'Set-Cookie':self.cookie(token)}
        if path=='/api/login':
            self.rate_limit('login:'+str(data.get('email','')).lower(),10,300)
            email=str(data.get('email','')).strip().lower()
            pw=data.get('password','')
            if not isinstance(pw,str) or len(pw)>128 or len(email)>250:raise ApiError(400,'Email hoặc mật khẩu không hợp lệ.')
            with database() as c:
                row=c.execute('SELECT id,pass_hash FROM users WHERE enabled=1 AND email=? COLLATE NOCASE',(email,)).fetchone()
                if not verify_password(pw,row['pass_hash'] if row else DUMMY_HASH) or row is None:raise ApiError(401,'Email hoặc mật khẩu không đúng.')
                def sign_in():
                    features.challenge(c,row['id'],data.get('otp'))
                    return self.issue_session(c,row['id'])
                token=self.transaction(c,sign_in)
            return {'ok':True},{'Set-Cookie':self.cookie(token)}
        user=self.require(csrf=True)
        ph=user['pharmacy_id'];uid=user['id']
        if path=='/api/operations':
            action=data.get('action')
            if action in ('setup','enable','disable'):self.rate_limit('factor:'+str(uid),8,300)
            if action=='qr':self.rate_limit('qr:'+str(uid),20,60)
            with database() as c:
                def work():
                    result=features.operate(c,user,data,now(),verify_password)
                    if action!='check':
                        audit(c,ph,uid,'ops.'+action,{k:data[k] for k in ('id','amount','percent') if k in data and isinstance(data[k],int)})
                    return result
                return self.transaction(c,work),None
        if path=='/api/logout':
            try:
                cookie=SimpleCookie();cookie.load(self.headers.get('Cookie',''))
                token=cookie[COOKIE_NAME].value
                with database() as c:c.execute('DELETE FROM sessions WHERE token_hash=?',(hashlib.sha256(token.encode()).hexdigest(),))
            except Exception:pass
            return {'ok':True},{'Set-Cookie':self.cookie(clear=True)}
        if path=='/api/password':
            old=data.get('old_password');new=data.get('new_password')
            if not isinstance(old,str) or not isinstance(new,str) or not 10<=len(new)<=128:raise ApiError(400,'Mật khẩu mới cần ít nhất 10 ký tự.')
            with database() as c:
                def work():
                    current=c.execute('SELECT pass_hash FROM users WHERE id=?',(uid,)).fetchone()
                    if not verify_password(old,current['pass_hash']):raise ApiError(403,'Mật khẩu hiện tại không đúng.')
                    c.execute('UPDATE users SET pass_hash=? WHERE id=?',(hash_password(new),uid))
                    cookie=SimpleCookie();cookie.load(self.headers.get('Cookie',''))
                    token_hash=hashlib.sha256(cookie[COOKIE_NAME].value.encode()).hexdigest()
                    c.execute('DELETE FROM sessions WHERE user_id=? AND token_hash!=?',(uid,token_hash))
                    audit(c,ph,uid,'account.password',{})
                self.transaction(c,work)
            return {'ok':True},None
        if path=='/api/users/status':
            self.require(admin=True)
            target=number(data.get('id'),'Nhân viên',1)
            enabled=data.get('enabled')
            if type(enabled) is not bool:raise ApiError(400,'Trạng thái không hợp lệ.')
            with database() as c:
                def work():
                    changed=c.execute("UPDATE users SET enabled=? WHERE pharmacy_id=? AND id=? AND role='staff'",
                                      (int(enabled),ph,target))
                    if not changed.rowcount:raise ApiError(404,'Không tìm thấy nhân viên.')
                    if not enabled:c.execute('DELETE FROM sessions WHERE user_id=?',(target,))
                    audit(c,ph,uid,'staff.enable' if enabled else 'staff.disable',{'id':target})
                self.transaction(c,work)
            return {'ok':True},None
        if path=='/api/users':
            self.require(admin=True)
            email=require_text(data.get('email'),'Email',6,250).lower();name=require_text(data.get('full_name'),'Họ tên',2,90)
            pw=data.get('password','');role=data.get('role','staff')
            if not EMAIL_RE.fullmatch(email) or role not in ('admin','staff') or not isinstance(pw,str) or not 10<=len(pw)<=128:
                raise ApiError(400,'Email, vai trò hoặc mật khẩu không hợp lệ.')
            with database() as c:
                def work():
                    c.execute('INSERT INTO users(pharmacy_id,email,full_name,pass_hash,role,created_at) VALUES(?,?,?,?,?,?)',
                              (ph,email,name,hash_password(pw),role,now()))
                    audit(c,ph,uid,'account.add',{'email':email,'role':role})
                self.transaction(c,work)
            return {'ok':True},None
        if path=='/api/references':
            self.require(admin=True)
            title=require_text(data.get('title'),'Tên nguồn',2,180)
            content=reference_text(data)
            with database() as c:
                self.transaction(c,lambda: c.execute('INSERT INTO reference_docs(pharmacy_id,title,content) VALUES(?,?,?)',(ph,title,content)))
            return {'ok':True},None
        if path in ('/api/products','/api/products/edit'):
            editing=path.endswith('/edit')
            if editing:
                self.require(admin=True)
            sku=require_text(data.get('sku',''),'Mã sản phẩm',0,65)
            dosage=require_text(data.get('dosage',''),'Liều dùng',0,4000)
            effects=require_text(data.get('side_effects',''),'Tác dụng phụ',0,4000)
            name=require_text(data.get('name'),'Tên thuốc',2,120)
            active=require_text(data.get('active',''),'Hoạt chất',0,160)
            strength=require_text(data.get('strength',''),'Hàm lượng',0,80)
            form=require_text(data.get('form',''),'Dạng bào chế',0,80)
            unit=require_text(data.get('unit','hộp'),'Đơn vị',1,32)
            barcode=require_text(data.get('barcode',''),'Mã vạch',0,65)
            price=number(data.get('price',0),'Giá bán',0,1000000000)
            reorder=number(data.get('reorder_point',20),'Ngưỡng tồn tối thiểu',0,10000000)
            with database() as c:
                def work():
                    target_id=number(data.get('id'),'Sản phẩm',1) if editing else 0
                    if sku and c.execute("SELECT 1 FROM products WHERE pharmacy_id=? AND sku=? COLLATE NOCASE AND id!=?",(ph,sku,target_id)).fetchone():
                        raise ApiError(409,'Mã sản phẩm đã được sử dụng.')
                    if barcode and c.execute("SELECT 1 FROM products WHERE pharmacy_id=? AND barcode=? COLLATE NOCASE AND id!=?",(ph,barcode,target_id)).fetchone():
                        raise ApiError(409,'Mã vạch đã được sử dụng cho một sản phẩm khác.')
                    if editing:
                        pid=target_id
                        changed=c.execute('UPDATE products SET name=?,active=?,strength=?,form=?,unit=?,barcode=?,price=?,reorder_point=?,requires_rx=?,sku=?,dosage=?,side_effects=? WHERE pharmacy_id=? AND id=?',
                            (name,active,strength,form,unit,barcode,price,reorder,int(data.get('requires_rx') is True),sku,dosage,effects,ph,pid))
                        if not changed.rowcount:
                            raise ApiError(404,'Không tìm thấy sản phẩm.')
                        audit(c,ph,uid,'product.edit',{'product_id':pid})
                        return pid
                    pid=c.execute('INSERT INTO products(pharmacy_id,name,active,strength,form,unit,barcode,price,reorder_point,requires_rx,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                        (ph,name,active,strength,form,unit,barcode,price,reorder,int(data.get('requires_rx') is True),now())).lastrowid
                    c.execute('UPDATE products SET sku=?,dosage=?,side_effects=? WHERE id=?',(sku,dosage,effects,pid))
                    audit(c,ph,uid,'product.create',{'product_id':pid,'name':name})
                    return pid
                pid=self.transaction(c,work)
            return {'ok':True,'id':pid},None
        if path=='/api/stock/import':
            pid=number(data.get('product_id'),'Sản phẩm',1)
            lot=require_text(data.get('lot'),'Số lô',1,70)
            expires=iso_date(data.get('expires'))
            qty=number(data.get('qty'),'Số lượng nhập',1,1000000)
            packs=qty
            size=number(data.get('pack_size',1),'Số đơn vị mỗi kiện',1,100000)
            qty=number(packs*size,'Tổng số lượng nhập',1,1000000)
            supplier=require_text(data.get('supplier',''),'Nhà cung cấp',0,150)
            pack_cost=number(data.get('cost',0),'Giá nhập',0,1000000000)
            cost=(2*pack_cost+size)//(2*size)
            if pack_cost and not cost:raise ApiError(400,'Đơn giá quy đổi quá nhỏ.')
            with database() as c:
                def work():
                    product=c.execute('SELECT unit FROM products WHERE id=? AND pharmacy_id=?',(pid,ph)).fetchone()
                    if not product:raise ApiError(404,'Sản phẩm không có trong nhà thuốc.')
                    if data.get('expected_unit',product['unit'])!=product['unit']:
                        raise ApiError(409,'Đơn vị đã thay đổi. Kiểm tra lại quy cách nhập.')
                    previous=c.execute('SELECT * FROM batches WHERE pharmacy_id=? AND product_id=? AND lot=? COLLATE NOCASE',(ph,pid,lot)).fetchone()
                    if previous:
                        if previous['expires']!=expires:raise ApiError(409,'Lô đã có nhưng hạn sử dụng không trùng khớp. Cần kiểm duyệt.')
                        avg=round((previous['cost']*previous['qty']+cost*qty)/(previous['qty']+qty)) if not previous['qty'] or (cost and previous['cost']) else 0
                        c.execute('UPDATE batches SET qty=qty+?,cost=? WHERE id=?',(qty,avg,previous['id']))
                        bid=previous['id']
                    else:
                        blocked=c.execute('SELECT 1 FROM recalls WHERE pharmacy_id=? AND lot=? COLLATE NOCASE AND (product_id IS NULL OR product_id=?)',(ph,lot,pid)).fetchone()
                        bid=c.execute('INSERT INTO batches(pharmacy_id,product_id,lot,expires,qty,supplier,cost,status,received_at) VALUES(?,?,?,?,?,?,?,?,?)',
                            (ph,pid,lot,expires,qty,supplier,cost,'quarantine' if blocked else 'active',now())).lastrowid
                    c.execute('INSERT INTO stock_moves(pharmacy_id,batch_id,change_qty,kind,reason,actor_id,created_at,supplier,purchase_price,pack_size,pack_cost) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                              (ph,bid,qty,'import',f'{packs} × {size} · {pack_cost} đ/gói · NCC: '+supplier,uid,now(),supplier,cost,size,pack_cost))
                    audit(c,ph,uid,'stock.import',{'product_id':pid,'batch_id':bid,'qty':qty,'lot':lot})
                    return bid
                bid=self.transaction(c,work)
            return {'ok':True,'batch_id':bid},None
        if path=='/api/stock/adjust':
            self.require(admin=True)
            bid=number(data.get('batch_id'),'Lô',1)
            delta=number(data.get('delta'),'Chênh lệch',-1000000,1000000)
            reason=require_text(data.get('reason'),'Lý do kiểm kê',5,200)
            if delta==0:raise ApiError(400,'Số lượng điều chỉnh phải khác 0.')
            with database() as c:
                def work():
                    b=c.execute('SELECT qty FROM batches WHERE id=? AND pharmacy_id=?',(bid,ph)).fetchone()
                    if not b:raise ApiError(404,'Không tìm thấy lô thuốc.')
                    if b['qty']+delta<0:raise ApiError(409,'Điều chỉnh vượt quá số lượng tồn.')
                    c.execute('UPDATE batches SET qty=qty+? WHERE id=?',(delta,bid))
                    c.execute('INSERT INTO stock_moves(pharmacy_id,batch_id,change_qty,kind,reason,actor_id,created_at) VALUES(?,?,?,?,?,?,?)',
                             (ph,bid,delta,'adjust',reason,uid,now()))
                    audit(c,ph,uid,'stock.adjust',{'batch_id':bid,'delta':delta,'reason':reason})
                self.transaction(c,work)
            return {'ok':True},None
        if path=='/api/stock/hold':
            self.require(admin=True)
            bid=number(data.get('batch_id'),'Lô',1)
            hold=data.get('hold') is True
            reason=require_text(data.get('reason'),'Lý do',4,200)
            with database() as c:
                def work():
                    row=c.execute('SELECT b.*,p.name FROM batches b JOIN products p ON b.product_id=p.id WHERE b.id=? AND b.pharmacy_id=?',(bid,ph)).fetchone()
                    if not row:raise ApiError(404,'Không tìm thấy lô thuốc.')
                    if not hold and c.execute('SELECT 1 FROM recalls WHERE pharmacy_id=? AND lot=? COLLATE NOCASE AND (product_id IS NULL OR product_id=?)',(ph,row['lot'],row['product_id'])).fetchone():
                        raise ApiError(409,'Lô đã được đánh dấu theo thông báo thu hồi. Không thể bỏ khóa khi cảnh báo còn hiệu lực.')
                    c.execute('UPDATE batches SET status=? WHERE id=?',('quarantine' if hold else 'active',bid))
                    audit(c,ph,uid,'stock.hold' if hold else 'stock.release',{'batch_id':bid,'reason':reason})
                self.transaction(c,work)
            return {'ok':True},None
        if path in ('/api/sales/void','/api/finance/expense'):
            self.require(admin=True)
            reason=require_text(data.get('reason'),'Nội dung',4,200)
            with database() as c:
                def work():
                    if path=='/api/finance/expense':
                        amount=number(data.get('amount'),'Số tiền',1,1000000000)
                        c.execute('INSERT INTO expenses(pharmacy_id,actor,label,amount,created_at) VALUES(?,?,?,?,?)',(ph,uid,reason,amount,now()))
                        audit(c,ph,uid,'expense.create',{'amount':amount,'label':reason})
                        return
                    sid=number(data.get('id'),'Đơn bán',1)
                    if data.get('not_delivered') is not True:raise ApiError(400,'Chỉ hủy đơn chưa giao hàng.')
                    if c.execute("SELECT 1 FROM sales s LEFT JOIN shifts t ON s.shift_id=t.id WHERE s.id=? AND s.pharmacy_id=? AND (t.ended IS NOT NULL OR s.payment='qr')",(sid,ph)).fetchone():
                        raise ApiError(409,'Đơn đã đóng ca hoặc nhận tiền QR. Cần đối soát hoàn tiền.')
                    changed=c.execute('UPDATE sales SET void_reason=?,void_at=? WHERE pharmacy_id=? AND id=? AND void_reason IS NULL',(reason,now(),ph,sid))
                    if not changed.rowcount:raise ApiError(409,'Không tìm thấy đơn hoặc đơn đã hủy.')
                    for line in c.execute('SELECT * FROM sale_lines WHERE sale_id=?',(sid,)):
                        b=c.execute('SELECT * FROM batches WHERE pharmacy_id=? AND id=?',(ph,line['batch_id'])).fetchone()
                        q=line['qty']
                        cost=line['cost_at_sale'] or 0
                        avg=round((cost*q+b['cost']*b['qty'])/(q+b['qty'])) if cost and (not b['qty'] or b['cost']) else 0
                        c.execute('UPDATE batches SET qty=qty+?,cost=? WHERE id=?',(q,avg,b['id']))
                        c.execute('INSERT INTO stock_moves(pharmacy_id,batch_id,change_qty,kind,reason,actor_id,created_at) VALUES(?,?,?,?,?,?,?)',
                                  (ph,b['id'],q,'void',f'Hủy #{sid}: '+reason,uid,now()))
                    audit(c,ph,uid,'sale.void',{'id':sid,'reason':reason})
                self.transaction(c,work)
            return {'ok':True},None
        if path=='/api/sales':
            payment=data.get('payment','unknown')
            if payment not in ('unknown','cash','transfer','card','qr'):raise ApiError(400,'Phương thức không hợp lệ.')
            qr=features.field(data,'qr') if payment=='qr' else ''
            cash=number(data['cash'],'Khách đưa',0,9007199254740991) if payment=='cash' and data.get('cash') is not None else None
            items=data.get('items')
            if not isinstance(items,list) or not 1<=len(items)<=50:raise ApiError(400,'Đơn bán cần 1–50 sản phẩm.')
            if data.get('pharmacist_verified') is not True:raise ApiError(400,'Dược sĩ cần xác nhận đã kiểm tra đơn hàng.')
            customer_id=data.get('customer_id')
            cid=number(customer_id,'Khách hàng',1) if customer_id not in (None,'') else None
            code=require_text(data.get('prescription_code',''),'Mã đơn điện tử',0,100)
            request_key=data.get('request_id','')
            if not isinstance(request_key,str) or (request_key and not re.fullmatch(r'[A-Za-z0-9_-]{12,100}',request_key)):
                raise ApiError(400,'Mã yêu cầu bán hàng không hợp lệ.')
            expected={}
            consolidated={}
            for item in items:
                if not isinstance(item,dict):raise ApiError(400,'Sản phẩm trong giỏ hàng không hợp lệ.')
                pid=number(item.get('product_id'),'Sản phẩm',1)
                qty=number(item.get('qty'),'Số lượng bán',1,100000)
                if 'expected_price' in item:
                    expected[pid]=number(item['expected_price'],'Giá bán',0,1000000000)
                consolidated[pid]=consolidated.get(pid,0)+qty
            request_hash=hashlib.sha256(json.dumps({
                'payment':payment,'cash':cash,**({'qr':qr} if qr else {}),'items':sorted(consolidated.items()),'customer_id':cid,
                'pharmacist_verified':True,'rx_verified':data.get('rx_verified') is True,
                'prescription_code':code
            },sort_keys=True,ensure_ascii=False).encode('utf-8')).hexdigest()
            with database() as c:
                def work():
                    if request_key:
                        existing=c.execute('SELECT id,total,request_hash,void_reason FROM sales WHERE pharmacy_id=? AND request_key=?',(ph,request_key)).fetchone()
                        if existing:
                            if existing['void_reason']:raise ApiError(409,'Đơn đã hủy.')
                            if existing['request_hash']!=request_hash:
                                raise ApiError(409,'Mã yêu cầu đã dùng cho đơn khác. Vui lòng tạo yêu cầu mới.')
                            return existing['id'],existing['total'],True
                    if cid and not c.execute('SELECT 1 FROM customers WHERE id=? AND pharmacy_id=?',(cid,ph)).fetchone():
                        raise ApiError(404,'Không tìm thấy khách hàng.')
                    plans=[];total=0;discount=0
                    percent=features.campaign(c,ph)['percent']
                    for pid,qty in consolidated.items():
                        p=c.execute('SELECT * FROM products WHERE id=? AND pharmacy_id=?',(pid,ph)).fetchone()
                        if not p:raise ApiError(404,'Sản phẩm không thuộc nhà thuốc.')
                        unit_price=features.price(p,percent)
                        discount+=(p['price']-unit_price)*qty
                        if pid in expected and unit_price!=expected[pid]:
                            raise ApiError(409,'Giá bán đã thay đổi. Kiểm tra đơn và xác nhận lại giá mới.')
                        if p['requires_rx'] and (data.get('rx_verified') is not True or not code):
                            raise ApiError(400,f'{p["name"]} là thuốc kê đơn. Cần xác minh đơn và nhập mã đơn hợp lệ (chưa tự kiểm tra với Bộ Y tế).')
                        eligible=c.execute('SELECT * FROM batches WHERE product_id=? AND pharmacy_id=? AND status="active" AND expires>=? AND qty>0 ORDER BY expires,id',(pid,ph,date.today().isoformat())).fetchall()
                        rem=qty
                        for b in eligible:
                            take=min(b['qty'],rem)
                            if take:plans.append((pid,b['id'],take,unit_price,p['name'],p['unit'],b['cost'] or None));rem-=take
                            if rem==0:break
                        if rem:raise ApiError(409,f'{p["name"]} chỉ còn {qty-rem} đơn vị đủ điều kiện bán.')
                        total+=qty*unit_price
                    if cash is not None and cash<total:raise ApiError(400,'Số tiền khách đưa chưa đủ.')
                    sid=c.execute('INSERT INTO sales(pharmacy_id,customer_id,total,created_at,verified_by,prescription_code,request_key,request_hash) VALUES(?,?,?,?,?,?,?,?)',
                                  (ph,cid,total,now(),uid,code,request_key,request_hash)).lastrowid
                    if qr and not c.execute('UPDATE transfers SET sale=? WHERE ph=? AND uid=? AND code=? AND amount=? AND txn IS NOT NULL AND sale IS NULL AND basket=?',
                            (sid,ph,uid,qr,total,features.basket_key(consolidated))).rowcount:raise ApiError(409,'Chưa khớp giao dịch QR hoặc mã đã sử dụng.')
                    shift_id=features.shift(c,uid).get('id')
                    c.execute('UPDATE sales SET payment=?,cash=?,shift_id=?,discount=? WHERE id=?',(payment,cash,shift_id,discount,sid))
                    for pid,bid,qty,price,label,unit,cost in plans:
                        c.execute('UPDATE batches SET qty=qty-? WHERE id=?',(qty,bid))
                        c.execute('INSERT INTO sale_lines(sale_id,product_id,batch_id,qty,unit_price,label,unit,cost_at_sale) VALUES(?,?,?,?,?,?,?,?)',(sid,pid,bid,qty,price,label,unit,cost))
                        c.execute('INSERT INTO stock_moves(pharmacy_id,batch_id,change_qty,kind,reason,actor_id,created_at) VALUES(?,?,?,?,?,?,?)',
                                  (ph,bid,-qty,'sale',f'Đơn bán #{sid}',uid,now()))
                    audit(c,ph,uid,'sale.create',{'sale_id':sid,'total':total,'items':consolidated})
                    return sid,total,False
                sid,total,replayed=self.transaction(c,work)
            return {'ok':True,'id':sid,'total':total,'replayed':replayed},None
        if path in ('/api/customers','/api/customers/edit'):
            edit=path.endswith('/edit')
            if edit:self.require(admin=True)
            name=require_text(data.get('name'),'Tên khách hàng',2,100)
            phone=require_text(data.get('phone',''),'Số điện thoại',0,30)
            consent=data.get('consent') is True
            allergies=require_text(data.get('allergies',''),'Dị ứng',0,500)
            meds=require_text(data.get('reported_meds',''),'Thuốc khai báo',0,500)
            notes=require_text(data.get('care_notes',''),'Ghi chú',0,600)
            if (allergies or meds or notes) and not consent:
                raise ApiError(400,'Cần có sự đồng ý của khách hàng trước khi lưu thông tin sức khỏe.')
            with database() as c:
                def work():
                    def digits(value):
                        return re.sub(r'^84(?=\d{9}$)','0',re.sub(r'\D','',value))
                    target=number(data.get('id'),'Khách hàng',1) if edit else 0
                    c.create_function('digits',1,digits)
                    if phone and not digits(phone):raise ApiError(400,'Số điện thoại không hợp lệ.')
                    if phone and c.execute('SELECT 1 FROM customers WHERE pharmacy_id=? AND id!=? AND digits(phone)=?',(ph,target,digits(phone))).fetchone():
                        raise ApiError(409,'Số điện thoại đã có hồ sơ tại nhà thuốc.')
                    if edit:
                        changed=c.execute('UPDATE customers SET name=?,phone=?,consent=?,consent_at=CASE WHEN ? THEN COALESCE(consent_at,?) ELSE NULL END,allergies=?,reported_meds=?,care_notes=? WHERE id=? AND pharmacy_id=?',
                                          (name,phone,int(consent),int(consent),now(),allergies,meds,notes,target,ph))
                        if not changed.rowcount:raise ApiError(404,'Không tìm thấy hồ sơ.')
                        audit(c,ph,uid,'customer.edit',{'customer_id':target,'consent':consent})
                        return target
                    cid=c.execute('INSERT INTO customers(pharmacy_id,name,phone,consent,consent_at,allergies,reported_meds,care_notes,created_at) VALUES(?,?,?,?,?,?,?,?,?)',
                                (ph,name,phone,int(consent),now() if consent else None,allergies,meds,notes,now())).lastrowid
                    audit(c,ph,uid,'customer.create',{'customer_id':cid,'consent':consent})
                    return cid
                cid=self.transaction(c,work)
            return {'ok':True,'id':cid},None
        if path=='/api/recalls':
            self.require(admin=True)
            lot=require_text(data.get('lot'),'Số lô',1,70)
            reason=require_text(data.get('reason'),'Lý do',5,500)
            source=require_text(data.get('source','Nhập thủ công'),'Nguồn',3,200)
            pid=data.get('product_id')
            pid=number(pid,'Sản phẩm',1) if pid not in (None,'') else None
            with database() as c:
                def work():
                    if pid and not c.execute('SELECT 1 FROM products WHERE id=? AND pharmacy_id=?',(pid,ph)).fetchone():
                        raise ApiError(404,'Sản phẩm không thuộc nhà thuốc.')
                    rid=c.execute('INSERT INTO recalls(pharmacy_id,product_id,lot,reason,source,created_at) VALUES(?,?,?,?,?,?)',
                                (ph,pid,lot,reason,source,now())).lastrowid
                    cursor=c.execute('UPDATE batches SET status="quarantine" WHERE pharmacy_id=? AND lot=? COLLATE NOCASE'+(' AND product_id=?' if pid else ''),
                                     (ph,lot,pid) if pid else (ph,lot))
                    audit(c,ph,uid,'recall.manual',{'recall_id':rid,'lot':lot,'matched':cursor.rowcount})
                    return rid,cursor.rowcount
                rid,matched=self.transaction(c,work)
            return {'ok':True,'id':rid,'matched':matched},None
        if path=='/api/copilot':
            question=require_text(data.get('question'),'Nội dung tra cứu',2,300)
            context=data.get('context','')
            follow=bool(isinstance(context,str) and 1<len(context)<=120 and re.fullmatch(r'(?:con |the )?(?:gia|gia ban|ton kho|con bao nhieu|han dung|lo nao|tai lieu)(?: thi sao)?[ ?!.]*',search_key(question)))
            use_ai=data.get('use_ai',True) is True and not follow
            if follow:question=context
            settings=copilot.config(uid) if use_ai else None
            task=None
            if settings:
                try:
                    self.rate_limit('ai:'+str(uid),8,60)
                    task,reason=copilot.plan(question,*settings)
                    if not task:print('Copilot:',reason,flush=True)
                except ApiError:
                    pass
            fallback=not follow and not task and (settings is not None or data.get('use_ai') is True)
            result={'sources':[],'matches':[],'mode':'ai' if task else 'local',
                    'notice':'AI tạm thời chưa khả dụng.' if fallback else '','message':'','answer':''}
            with database() as c:
                if follow:
                    task=dict(intent='references' if 'tai lieu' in search_key(data['question']) else 'lookup',term=question,days=1)
                if not task:
                    query=search_key(question).strip(' !?.')
                    if query in ('hello','hi','chao','chao ban','xin chao'):
                        result['answer']='Xin chào! Bạn có thể hỏi về tồn kho, hạn dùng, doanh thu hoặc tìm tài liệu.'
                        return result,None
                    task=copilot.local_plan(query)
                if task and task['intent']=='debt':
                    if user['role']!='admin':raise ApiError(403,'Cần quyền quản trị viên.')
                    n,amount,late=c.execute('SELECT count(*),coalesce(sum(amount-paid),0),coalesce(sum(due<?),0) FROM debts WHERE ph=? AND paid<amount',(date.today().isoformat(),ph)).fetchone()
                    result['answer']=f'Công nợ nhà cung cấp · {n} hóa đơn, {late} quá hạn · còn {amount:,} ₫'.replace(',','.')
                    return result,None
                if task and task['intent']=='forecast':
                    days=task['days']
                    rows=forecast(c,ph,7,days)['rows']
                    selected=[r for r in rows if r['suggested'] and search_key(task['term']) in search_key(r['name'])]
                    selected.sort(key=lambda r:-r['suggested'])
                    result['answer']=f'Đề xuất nhập · {days} ngày, giao hàng 7 ngày (tối đa 10 sản phẩm)\n'+('\n'.join(f"{r['name']} · {r['suggested']} {r['unit']} · {r['method']}" for r in selected[:10]) or 'Chưa có đề xuất phù hợp.')
                    return result,None
                if task and task['intent'] not in ('lookup','references'):
                    result['answer']=copilot.summary(c,ph,task,search_key)
                    return result,None
                term=(task and task['term'].strip()) or question
                result['sources']=reference_matches(c,ph,term)
                if result['sources'] and task and task['intent']=='references':
                    result['answer']=copilot.grounded(result['sources'],term,search_key)
                    return result,None
                if task and task['intent']=='references':
                    if not result['sources']:result['answer']='Không tìm thấy đoạn phù hợp trong tài liệu của nhà thuốc.'
                    return result,None
                query=search_key(term)
                tokens=[s for s in re.split(r'\W+',query) if len(s)>=3 and s not in ('thuoc','con','bao','nhieu','ton','kho','cho','toi','kiem','tra')]
                rows=c.execute('SELECT * FROM products WHERE pharmacy_id=? ORDER BY name,id',(ph,)).fetchall()
                lot_ids={x[0] for x in c.execute('SELECT product_id FROM batches WHERE pharmacy_id=? AND lot=? COLLATE NOCASE',(ph,term))}
                def catalog_key(r):
                    return search_key(' '.join(r[k] for k in ('name','active','sku','barcode','strength')))
                matches=[r for r in rows if query in catalog_key(r) or r['id'] in lot_ids]
                if not matches and not task:
                    matches=[r for r in rows if any(t in catalog_key(r) for t in tokens)]
                for r in matches[:4]:
                    lots=c.execute('SELECT lot,expires,qty,status FROM batches WHERE product_id=? AND pharmacy_id=? AND qty>0 ORDER BY expires,id',(r['id'],ph)).fetchall()
                    today=date.today().isoformat()
                    result['matches'].append({'name':r['name'],'active':r['active'],'strength':r['strength'],'form':r['form'],
                        'requires_rx':bool(r['requires_rx']),'price':features.price(r,features.campaign(c,ph)['percent']),'unit':r['unit'],
                        'lots':[{**dict(x),'expired':x['expires']<today} for x in lots],
                        'sellable':sum(x['qty'] for x in lots if x['expires']>=today and x['status']=='active')})
                if len(matches)>4:result['message']=f'Hiển thị 4/{len(matches)} sản phẩm. Hãy nhập tên hoặc mã cụ thể hơn.'
            return result,None
        if path=='/api/ocr':
            src=data.get('image_data','')
            if not isinstance(src,str) or not re.match(r'^data:image/(png|jpeg|webp);base64,',src,re.I):
                raise ApiError(400,'Chỉ nhận ảnh PNG, JPEG hoặc WEBP.')
            status=ocr_status()
            if not status['ready']:raise ApiError(503,status['message'])
            try: raw=base64.b64decode(src.split(',',1)[1],validate=True)
            except Exception:raise ApiError(400,'Ảnh không hợp lệ.')
            if len(raw)>3*1024*1024:raise ApiError(400,'Ảnh vượt quá 3 MB.')
            # Validate image signatures (do not trust MIME alone).
            if not (raw.startswith(b'\x89PNG\r\n\x1a\n') or raw.startswith(b'\xff\xd8\xff') or (raw.startswith(b'RIFF') and raw[8:12]==b'WEBP')):
                raise ApiError(400,'Tệp không đúng định dạng ảnh.')
            try:
                for layout in ('6','11'):
                    proc=subprocess.run(['tesseract','stdin','stdout','-l',status['language'],'--psm',layout],
                                        input=raw,capture_output=True,timeout=18)
                    txt=proc.stdout.decode('utf-8','replace').strip()[:6000]
                    if proc.returncode==0 and txt:break
                else:raise ApiError(422,'Không đọc được chữ. Cắt sát nhãn, chụp thẳng và tránh phản sáng.')
            except subprocess.TimeoutExpired:raise ApiError(408,'OCR quá thời gian. Hãy cắt sát phần nhãn.')
            except OSError:raise ApiError(503,'Không khởi chạy được Tesseract.')
            return {'text':txt,**label_fields(txt),
                    'notice':'OCR chỉ là bản nháp. Dược sĩ phải soát lại tên thuốc, số lượng, số lô, hạn dùng trước khi nhập kho.'},None
        raise ApiError(404,'API không tồn tại.')

    def do_DELETE(self):
        try:
            if not self.origin_ok():raise ApiError(403,'Nguồn yêu cầu không hợp lệ.')
            user=self.require(csrf=True,admin=True)
            path=urlsplit(self.path).path
            match=re.fullmatch(r'/api/customers/(\d+)',path)
            if not match:raise ApiError(404,'Đường dẫn API không tồn tại.')
            cid=int(match.group(1));ph=user['pharmacy_id']
            with database() as c:
                def work():
                    cur=c.execute('DELETE FROM customers WHERE id=? AND pharmacy_id=?',(cid,ph))
                    if not cur.rowcount:raise ApiError(404,'Không tìm thấy khách hàng.')
                    audit(c,ph,user['id'],'customer.delete',{'customer_id':cid})
                self.transaction(c,work)
            self.reply(200,{'ok':True})
        except (BrokenPipeError,ConnectionResetError):return
        except ApiError as e:self.reply(e.status,{'error':str(e)})
        except Exception:self.reply(500,{'error':'Lỗi máy chủ.'})


def report_dates(params):
    today=date.today()
    try:
        start=date.fromisoformat(params.get('start',[(today-timedelta(days=6)).isoformat()])[0])
        end=date.fromisoformat(params.get('end',[today.isoformat()])[0])
    except ValueError:
        raise ValueError('Ngày bắt đầu hoặc kết thúc không hợp lệ.')
    if start.year<1900 or not 0<=(end-start).days<366 or end>today:
        raise ValueError('Chọn từ 1 đến 366 ngày, kết thúc muộn nhất hôm nay.')
    return start.isoformat(),end.isoformat()


def analytics(c,ph,params):
    start,end=report_dates(params)
    key=(ph,start,end+'T23:59:59.999999')
    c.execute('BEGIN')
    days=c.execute("""SELECT substr(created_at,1,10) day,COUNT(*) orders,SUM(total) amount
        FROM posted_sales WHERE pharmacy_id=? AND created_at BETWEEN ? AND ?
        GROUP BY day ORDER BY day DESC""",key).fetchall()
    products=c.execute("""SELECT p.id,p.name,p.unit,SUM(l.qty) qty,
        SUM(l.qty*l.unit_price) amount,COUNT(DISTINCT l.sale_id) orders
        FROM posted_sales s JOIN sale_lines l ON s.id=l.sale_id JOIN products p ON p.id=l.product_id
        WHERE s.pharmacy_id=? AND s.created_at BETWEEN ? AND ?
        GROUP BY p.id ORDER BY amount DESC,p.id""",key).fetchall()
    length=(date.fromisoformat(end)-date.fromisoformat(start)).days+1
    before=date.fromisoformat(start)
    previous=c.execute("""SELECT COALESCE(SUM(total),0) FROM posted_sales
        WHERE pharmacy_id=? AND created_at>=? AND created_at<?""",
        (ph,(before-timedelta(days=length)).isoformat(),start)).fetchone()[0]
    return dict(start=start,end=end,days=list(map(dict,days)),products=list(map(dict,products)),
                previous=previous,orders=sum(x['orders'] for x in days),revenue=sum(x['amount'] for x in days))


def movements(c,ph,params):
    start,end=report_dates(params)
    kind=params.get('kind',[''])[0]
    q=search_key(params.get('q',[''])[0].strip())
    if kind not in ('','sale','adjust','import','initial','void') or len(q)>100:
        raise ValueError('Bộ lọc nhập xuất không hợp lệ.')
    c.create_function('fold',1,search_key)
    page=number(params.get('page',['1'])[0],'Trang',1)
    args=[ph,start,end+'T23:59:59.999999']
    source=""" FROM stock_moves m JOIN batches b ON m.batch_id=b.id
        JOIN products p ON p.id=b.product_id LEFT JOIN users u ON u.id=m.actor_id
        WHERE m.pharmacy_id=? AND m.created_at BETWEEN ? AND ?"""
    if kind:
        source+=' AND m.kind=?'
        args.append(kind)
    if q:
        source+=" AND (instr(fold(p.name),?) OR instr(fold(b.lot),?) OR instr(fold(m.reason),?))"
        args.extend([q]*3)
    c.execute('BEGIN')
    count=c.execute('SELECT COUNT(*)'+source,args).fetchone()[0]
    pages=max(1,(count+39)//40)
    page=min(page,pages)
    rows=c.execute("""SELECT m.created_at,m.purchase_price,m.supplier,p.name,p.unit,b.lot,m.change_qty,m.kind,m.reason,u.full_name actor"""+
                   source+' ORDER BY m.id DESC LIMIT 40 OFFSET ?',args+[(page-1)*40])
    return dict(start=start,end=end,count=count,page=page,pages=pages,rows=list(map(dict,rows)))


def receipt(c,ph,sid):
    order=c.execute("""SELECT s.id,s.created_at,s.total,s.payment,s.cash,s.discount,s.prescription_code,u.full_name operator,
        cu.name customer_name FROM posted_sales s JOIN users u ON u.id=s.verified_by
        LEFT JOIN customers cu ON s.customer_id=cu.id WHERE s.pharmacy_id=? AND s.id=?""",(ph,sid)).fetchone()
    if not order:raise ApiError(404,'Không tìm thấy đơn bán.')
    lines=c.execute("""SELECT COALESCE(l.label,p.name) product_name,l.qty,l.unit_price,
        COALESCE(l.unit,p.unit) unit,b.lot,b.expires FROM sale_lines l
        JOIN products p ON p.id=l.product_id JOIN batches b ON b.id=l.batch_id
        WHERE l.sale_id=? ORDER BY l.id""",(sid,))
    return {**dict(order),'lines':list(map(dict,lines))}


def stock_summary(c,ph):
    return c.execute('''SELECT p.id,p.name,p.unit,p.reorder_point,COALESCE(SUM(b.qty),0) physical,
        SUM(CASE WHEN b.status='active' AND b.expires>=? THEN b.qty ELSE 0 END) stock
        FROM products p LEFT JOIN batches b ON b.product_id=p.id AND b.pharmacy_id=p.pharmacy_id
        WHERE p.pharmacy_id=? GROUP BY p.id ORDER BY p.name,p.id''',(date.today().isoformat(),ph)).fetchall()


def make_alerts(c,ph):
    today=date.today();limit=(today+timedelta(days=60)).isoformat()
    result=[]
    for x in stock_summary(c,ph):
        if x['stock'] < x['reorder_point']:
            result.append({'type':'low','severity':'warning','title':'Tồn kho thấp · '+x['name'],
                           'detail':f'{x["stock"]} đơn vị có thể bán / ngưỡng {x["reorder_point"]}'})
    b=c.execute('''SELECT b.*,p.name FROM batches b JOIN products p ON p.id=b.product_id
             WHERE b.pharmacy_id=? AND b.qty>0 AND b.expires<=? ORDER BY b.expires,b.id''',(ph,limit)).fetchall()
    for x in b:
        expired=x['expires']<today.isoformat()
        result.append({'type':'expiry','severity':'danger' if expired else 'warning',
                       'title':('Đã hết hạn' if expired else 'Sắp hết hạn')+' · '+x['name'],
                       'detail':f'Lô {x["lot"]} · HSD {x["expires"]} · {x["qty"]} đơn vị'})
    held=c.execute('SELECT b.lot,p.name,b.qty FROM batches b JOIN products p ON b.product_id=p.id WHERE b.pharmacy_id=? AND b.status="quarantine" AND b.qty>0 ORDER BY b.id',(ph,)).fetchall()
    for x in held:result.append({'type':'hold','severity':'danger','title':'Lô đang cách ly · '+x['name'],'detail':f'Lô {x["lot"]} · {x["qty"]} đơn vị không được bán'})
    return result


def forecast(c,ph,lead,horizon):
    products=stock_summary(c,ph)
    totals=dict(c.execute('''SELECT sl.product_id,SUM(sl.qty)
        FROM posted_sales s JOIN sale_lines sl ON sl.sale_id=s.id
        WHERE s.pharmacy_id=? AND s.created_at>=? GROUP BY sl.product_id''',
        (ph,(date.today()-timedelta(days=29)).isoformat())))
    history={}
    today=date.today()
    for pid,day,qty in c.execute('''SELECT l.product_id,substr(s.created_at,1,10),sum(l.qty)
            FROM posted_sales s JOIN sale_lines l ON l.sale_id=s.id WHERE s.pharmacy_id=? AND s.created_at>=? AND s.created_at<?
            GROUP BY l.product_id,substr(s.created_at,1,10)''',(ph,(today-timedelta(days=84)).isoformat(),today.isoformat())):
        history.setdefault(pid,[0]*12)[12-((today-date.fromisoformat(day)).days+6)//7]+=qty
    rows=[]
    for p in products:
        total=totals.get(p['id'],0)
        # 30-day average is intentionally a transparent baseline, not a trained AI model.
        avg=total/30
        series=history.get(p['id'],[])
        estimate,ml=features.demand(series,avg,horizon)
        demand=round(estimate,1)
        target=max(p['reorder_point'],round(features.demand(series,avg,lead+horizon)[0]*1.2))
        suggested=max(0,target-p['stock'])
        rows.append({'product_id':p['id'],'name':p['name'],'unit':p['unit'],'stock':p['stock'],'sold_30d':total,
                     'avg_daily':round(avg,2),'demand':demand,'suggested':suggested,
                     'confidence':'Dữ liệu hạn chế' if total<8 else 'Tham khảo',
                     'method':'Hồi quy Ridge · 12 tuần' if ml else 'Bình quân 30 ngày + 20%, tối thiểu bằng ngưỡng tồn'})
    return {'rows':rows,'lead':lead,'days':horizon,'disclaimer':'Hồi quy Ridge chỉ áp dụng khi đủ lịch sử bán và sai số hai tuần kiểm tra thấp hơn bình quân 4 tuần. Nếu không, dùng bình quân 30 ngày. Đề xuất có dự phòng 20% và ngưỡng tồn. Cần được người phụ trách duyệt.'}


def main():
    parser=argparse.ArgumentParser(description='PharmaVision AI — local demo')
    parser.add_argument('--host',default='127.0.0.1')
    parser.add_argument('--port',type=int,default=8000)
    parser.add_argument('--reset-email',help='Đặt lại mật khẩu qua quyền truy cập máy chủ')
    args=parser.parse_args()
    init_database()
    if args.reset_email:
        from getpass import getpass
        p1=getpass('Mật khẩu mới (10–128 ký tự): ')
        p2=getpass('Nhập lại mật khẩu: ')
        if p1!=p2 or not 10<=len(p1)<=128:parser.error('Mật khẩu không hợp lệ hoặc không trùng khớp.')
        with database() as c:
            c.execute('BEGIN IMMEDIATE')
            user=c.execute('SELECT id FROM users WHERE email=? COLLATE NOCASE',(args.reset_email,)).fetchone()
            if not user:parser.error('Không tìm thấy tài khoản email này.')
            c.execute('UPDATE users SET pass_hash=? WHERE id=?',(hash_password(p1),user['id']))
            c.execute('DELETE FROM sessions WHERE user_id=?',(user['id'],))
            c.execute('COMMIT')
        print('Đã đặt lại mật khẩu và đăng xuất các phiên cũ.')
        return
    if args.host not in ('127.0.0.1','localhost','::1'):
        print('WARNING: demo server is NOT hardened for public Internet. Use localhost only.')
    srv=ThreadingHTTPServer((args.host,args.port),Handler)
    print(f'PharmaVision AI: http://{args.host}:{args.port}')
    try:srv.serve_forever()
    except KeyboardInterrupt:print('\nServer stopped.')
    finally:srv.server_close()


if __name__=='__main__':main()
