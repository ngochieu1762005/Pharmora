"""Pharmacy-scoped operations. Mutations run in the caller's SQLite transaction."""
import base64
import hashlib
import hmac
import io
import os
import re
import secrets
import time
import zipfile
from datetime import datetime,date,timedelta
from urllib.parse import urlencode


def migrate(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS factors(uid INTEGER PRIMARY KEY, secret TEXT, active INTEGER, counter INTEGER, recovery TEXT, created INTEGER);
    CREATE TABLE IF NOT EXISTS shifts(id INTEGER PRIMARY KEY, ph INTEGER, uid INTEGER, started TEXT, opening INTEGER, ended TEXT, counted INTEGER, expected INTEGER);
    CREATE UNIQUE INDEX IF NOT EXISTS one_shift ON shifts(uid) WHERE ended IS NULL;
    CREATE TABLE IF NOT EXISTS campaigns(ph INTEGER PRIMARY KEY, percent INTEGER, until_day TEXT);
    CREATE TABLE IF NOT EXISTS debts(id INTEGER PRIMARY KEY, ph INTEGER, supplier TEXT, invoice TEXT COLLATE NOCASE, due TEXT, amount INTEGER, paid INTEGER DEFAULT 0, UNIQUE(ph,supplier,invoice));
    CREATE TABLE IF NOT EXISTS settlements(id INTEGER PRIMARY KEY, debt INTEGER, uid INTEGER, amount INTEGER, stamp TEXT);
    CREATE TABLE IF NOT EXISTS refunds(sale INTEGER PRIMARY KEY, ph INTEGER, uid INTEGER, stamp TEXT, amount INTEGER, reason TEXT, reference TEXT, shift INTEGER);
    CREATE TABLE IF NOT EXISTS transfers(code TEXT PRIMARY KEY, ph INTEGER, uid INTEGER, amount INTEGER, created INTEGER, txn TEXT UNIQUE, sale INTEGER UNIQUE);
    """)
    cols={r[1] for r in c.execute('PRAGMA table_info(sales)')}
    if 'basket' not in {r[1] for r in c.execute('PRAGMA table_info(transfers)')}:
        c.execute('ALTER TABLE transfers ADD COLUMN basket TEXT')
    for col in ('shift_id','discount'):
        if col not in cols:c.execute('ALTER TABLE sales ADD COLUMN '+col+' INTEGER')


def integer(value,minimum=0,maximum=10**12):
    if not re.fullmatch(r'[0-9]{1,15}',str(value)) or not minimum<=int(value)<=maximum:
        raise ValueError('Giá trị số không hợp lệ.')
    return int(value)


def field(data,key):
    value=data.get(key)
    if not isinstance(value,str) or not 1<=len(value.strip())<=150:raise ValueError('Kiểm tra trường '+key)
    return value.strip()


def otp(secret,counter):
    digest=hmac.digest(base64.b32decode(secret),counter.to_bytes(8,'big'),'sha1')
    i=digest[-1]&15
    return '%06d'%((int.from_bytes(digest[i:i+4],'big')&0x7fffffff)%1000000)


def challenge(c,uid,value,enroll=False):
    row=c.execute('SELECT * FROM factors WHERE uid=?',(uid,)).fetchone()
    if not row or not row['active']:
        if not enroll:return
        if not row or time.time()-row['created']>600:raise ValueError('Tạo lại khóa xác thực.')
    elif enroll:raise ValueError('Đã bật xác thực.')
    value=str(value or '').strip()
    step=int(time.time()//30)
    for counter in (step,step-1,step+1):
        if counter>row['counter'] and hmac.compare_digest(value.encode(),otp(row['secret'],counter).encode()):
            c.execute('UPDATE factors SET counter=? WHERE uid=?',(counter,uid))
            return
    if not enroll and row['recovery'] and hmac.compare_digest(hashlib.sha256(value.encode()).hexdigest(),row['recovery']):
        c.execute('UPDATE factors SET recovery=NULL WHERE uid=?',(uid,))
        return
    raise ValueError('Cần mã xác thực mới từ ứng dụng hoặc mã dự phòng.')


def bank(ph):
    if str(ph)!=os.getenv('SEPAY_PHARMACY_ID') or not os.getenv('SEPAY_WEBHOOK_SECRET'):return None
    account=os.getenv('SEPAY_ACCOUNT','')
    name=os.getenv('SEPAY_BANK','')
    return (account,name) if name and account else None


def basket_key(items):
    return ','.join(f'{id_}:{qty}' for id_,qty in sorted(items.items()))


def webhook(c,headers,raw,d):
    key=os.getenv('SEPAY_WEBHOOK_SECRET')
    ts=headers.get('X-SePay-Timestamp','')
    if not key or not re.fullmatch('[0-9]{10}',ts) or abs(time.time()-int(ts))>300:return False
    expected='sha256='+hmac.new(key.encode(),ts.encode()+b'.'+raw,'sha256').hexdigest()
    if not hmac.compare_digest(headers.get('X-SePay-Signature','').encode(),expected.encode()):return False
    code=str(d.get('code') or '').upper()
    if not code:
        found=re.findall(r'\bPV[0-9]{12}\b',str(d.get('content','')).upper())
        if len(found)!=1:return False
        code=found[0]
    row=c.execute('SELECT * FROM transfers WHERE code=?',(code,)).fetchone()
    if not row or not bank(row['ph']):return False
    txn=str(integer(d.get('id'),1,10**15-1))
    if (str(d.get('accountNumber'))!=bank(row['ph'])[0] or d.get('transferType')!='in'
        or d.get('transferAmount')!=row['amount']):return False
    if row['txn']:return row['txn']==txn
    return bool(c.execute('UPDATE OR IGNORE transfers SET txn=? WHERE code=? AND txn IS NULL',(txn,code)).rowcount)


def campaign(c,ph):
    r=c.execute('SELECT * FROM campaigns WHERE ph=? AND until_day>=?',(ph,date.today().isoformat())).fetchone()
    return dict(r) if r else {'percent':0,'until_day':''}


def price(p,percent):
    return p['price'] if p['requires_rx'] else (p['price']*(100-percent)+50)//100


def shift(c,uid):
    row=c.execute('SELECT * FROM shifts WHERE uid=? AND ended IS NULL',(uid,)).fetchone()
    if not row:return {}
    totals=c.execute("""SELECT COUNT(*) orders,coalesce(sum(total),0) revenue,
      coalesce(sum(CASE WHEN payment='cash' THEN total ELSE 0 END),0) cash FROM sales
      WHERE shift_id=? AND (void_reason IS NULL OR EXISTS(SELECT 1 FROM refunds WHERE sale=sales.id))""",(row['id'],)).fetchone()
    outgoing=c.execute("""SELECT coalesce(sum(r.amount),0) FROM refunds r JOIN sales s ON s.id=r.sale
      WHERE r.shift=? AND s.payment='cash'""",(row['id'],)).fetchone()[0]
    return {**dict(row),**dict(totals),'refund_cash':outgoing,'expected':row['opening']+totals['cash']-outgoing}


def status(c,u):
    uid,ph=u['id'],u['pharmacy_id']
    result=dict(ph=ph,shift=shift(c,uid),campaign=campaign(c,ph),qr=bool(bank(ph)),
        mfa=bool(c.execute('SELECT 1 FROM factors WHERE uid=? AND active=1',(uid,)).fetchone()))
    if u['role']=='admin':
        for key,query in {
            'shifts':'SELECT s.*,u.full_name FROM shifts s JOIN users u ON s.uid=u.id WHERE ph=? ORDER BY s.id DESC LIMIT 50',
            'debts':'SELECT * FROM debts WHERE ph=? ORDER BY paid=amount,due,id',
            'payments':'SELECT d.invoice,d.supplier,p.amount,p.stamp FROM settlements p JOIN debts d ON d.id=p.debt WHERE d.ph=? ORDER BY p.id DESC LIMIT 50',
            'refunds':"""SELECT r.*, (SELECT group_concat(l.label||' / '||b.lot||' × '||l.qty) FROM sale_lines l JOIN batches b ON b.id=l.batch_id WHERE l.sale_id=r.sale) items FROM refunds r WHERE r.ph=? ORDER BY stamp DESC LIMIT 100""",
            'unmatched':'SELECT code,txn,amount FROM transfers WHERE ph=? AND sale IS NULL AND txn IS NOT NULL'
        }.items():result[key]=list(map(dict,c.execute(query,(ph,))))
    return result


def operate(c,u,d,now,verify):
    uid,ph=u['id'],u['pharmacy_id']
    action=field(d,'action')
    current=shift(c,uid)
    if action=='open':
        if current:raise ValueError('Ca trước chưa đóng.')
        c.execute('INSERT INTO shifts(ph,uid,started,opening) VALUES(?,?,?,?)',(ph,uid,now,integer(d.get('amount'))))
    elif action=='close':
        if not current or current['id']!=d.get('id'):raise ValueError('Kiểm tra lại ca hiện tại.')
        c.execute('UPDATE shifts SET ended=?,counted=?,expected=? WHERE id=?',(now,integer(d.get('amount')),current['expected'],current['id']))
    elif action in ('setup','enable','disable'):
        if not isinstance(d.get("password"),str) or not verify(d["password"],c.execute('SELECT pass_hash FROM users WHERE id=?',(uid,)).fetchone()[0]):
            raise ValueError('Sai mật khẩu.')
        if action=='setup':
            if c.execute('SELECT 1 FROM factors WHERE uid=? AND active=1',(uid,)).fetchone():raise ValueError('Đã bật xác thực.')
            secret=base64.b32encode(secrets.token_bytes(20)).decode()
            c.execute('INSERT OR REPLACE INTO factors VALUES(?,?,0,-1,NULL,?)',(uid,secret,int(time.time())))
            return {'secret':secret}
        challenge(c,uid,d.get('otp'),action=='enable')
        if action=='disable':
            c.execute('DELETE FROM factors WHERE uid=?',(uid,))
        else:
            recovery=secrets.token_hex(12)
            c.execute('UPDATE factors SET active=1,recovery=? WHERE uid=?',(hashlib.sha256(recovery.encode()).hexdigest(),uid))
            c.execute('DELETE FROM sessions WHERE user_id=? AND csrf!=?',(uid,u['csrf']))
            return {'recovery':recovery}
    elif action=='qr':
        config=bank(ph)
        if not config:raise ValueError('Chưa cấu hình SePay cho nhà thuốc này.')
        amount=integer(d.get('amount'),1)
        items=d.get('items')
        if not isinstance(items,list) or not 1<=len(items)<=50:raise ValueError('Kiểm tra giỏ hàng.')
        percent=campaign(c,ph)['percent']
        total=0
        basket={}
        for item in items:
            if not isinstance(item,dict):raise ValueError('Lỗi giỏ hàng.')
            pid=integer(item.get('product_id'),1)
            qty=integer(item.get('qty'),1,100000)
            product=c.execute('SELECT * FROM products WHERE id=? AND pharmacy_id=?',(pid,ph)).fetchone()
            stock=c.execute("SELECT coalesce(sum(qty),0) FROM batches WHERE product_id=? AND pharmacy_id=? AND status='active' AND expires>=?",(pid,ph,date.today().isoformat())).fetchone()[0]
            if not product or pid in basket or stock<qty:raise ValueError('Kiểm tra tồn kho trước khi tạo mã.')
            total+=price(product,percent)*qty
            basket[pid]=qty
        if amount!=total:raise ValueError('Giá đã thay đổi. Tải lại quầy.')
        code='PV'+str(secrets.randbelow(10**12)).zfill(12)
        c.execute('INSERT INTO transfers(code,ph,uid,amount,created,basket) VALUES(?,?,?,?,?,?)',(code,ph,uid,amount,int(time.time()),basket_key(basket)))
        return dict(code=code,url='https://qr.sepay.vn/img?'+urlencode(dict(bank=config[1],acc=config[0],amount=amount,des=code)))
    elif action=='check':
        row=c.execute('SELECT txn FROM transfers WHERE code=? AND uid=? AND sale IS NULL',(field(d,'code'),uid)).fetchone()
        return {'paid':bool(row and row['txn'])}
    elif u['role']!='admin':raise ValueError('Chỉ dành cho quản trị viên.')
    elif action=='campaign':
        until=date.fromisoformat(field(d,'until_day'))
        if until<date.today():raise ValueError('Ngày kết thúc đã qua.')
        c.execute('INSERT OR REPLACE INTO campaigns VALUES(?,?,?)',(ph,integer(d.get('percent'),0,90),until.isoformat()))
    elif action=='debt':
        due=date.fromisoformat(field(d,'due'))
        c.execute('INSERT INTO debts(ph,supplier,invoice,due,amount) VALUES(?,?,?,?,?)',
            (ph,field(d,'supplier'),field(d,'invoice'),due.isoformat(),integer(d.get('amount'),1)))
    elif action=='pay':
        amount=integer(d.get('amount'),1)
        debt=integer(d.get('id'),1)
        if not c.execute('UPDATE debts SET paid=paid+? WHERE ph=? AND id=? AND paid=? AND paid+?<=amount',
            (amount,ph,debt,integer(d.get('paid')),amount)).rowcount:raise ValueError('Dư nợ thay đổi hoặc số tiền vượt dư nợ.')
        c.execute('INSERT INTO settlements(debt,uid,amount,stamp) VALUES(?,?,?,?)',(debt,uid,amount,now))
    elif action=='refund':
        sid=integer(d.get('id'),1)
        sale=c.execute('SELECT * FROM posted_sales WHERE id=? AND pharmacy_id=?',(sid,ph)).fetchone()
        if not sale or d.get('confirmed') is not True:raise ValueError('Kiểm tra đơn và xác nhận đã hoàn tiền.')
        reason=field(d,'reason')
        c.execute('INSERT INTO refunds VALUES(?,?,?,?,?,?,?,?)',(sid,ph,uid,now,sale['total'],reason,field(d,'reference'),current.get('id')))
        c.execute('UPDATE sales SET void_reason=?,void_at=? WHERE id=?',('Trả hàng: '+reason,now,sid))
    elif action=='import':
        products=workbook(d.get('file'))
        for i,p in enumerate(products,2):
            if c.execute('SELECT 1 FROM products WHERE pharmacy_id=? AND (sku=? COLLATE NOCASE OR (barcode!="" AND barcode=? COLLATE NOCASE))',(ph,p[0],p[4])).fetchone():
                raise ValueError(f'Dòng {i} trùng mã hoặc mã vạch. Chưa nhập dòng nào.')
            c.execute('INSERT INTO products(pharmacy_id,sku,name,unit,price,barcode,reorder_point,requires_rx,created_at) VALUES(?,?,?,?,?,?,?,?,?)',(ph,*p,now))
        return {'count':len(products)}
    else:raise ValueError('Thao tác không hợp lệ.')
    return {'ok':True}


def workbook(encoded):
    try:
        from openpyxl import load_workbook
    except ImportError:raise ValueError('Máy chủ cần python3-openpyxl và python3-defusedxml.')
    try:
        buf=io.BytesIO(base64.b64decode(encoded,validate=True))
        with zipfile.ZipFile(buf) as z:
            if len(z.infolist())>100 or sum(x.file_size for x in z.infolist())>8000000:raise ValueError()
            for x in z.infolist():
                if x.filename.endswith('.xml') and b'<!' in z.read(x).replace(b'\0',b''):raise ValueError()
        book=load_workbook(buf,read_only=True,keep_links=False)
        sheet=book.worksheets[0]
        sheet.reset_dimensions()
        rows=sheet.iter_rows(max_col=7)
        if [v.value for v in next(rows)]!='sku name unit price barcode reorder_point requires_rx'.split():raise ValueError()
        result=[]
        for i,row in enumerate(rows,2):
            if i>501:raise ValueError()
            if all(v.value is None for v in row):continue
            if any(v.data_type=='f' for v in row):raise ValueError()
            sku,name,unit,amount,barcode,reorder,rx=[v.value for v in row]
            if any(not isinstance(v,str) or not 0<len(v.strip())<=n for v,n in
                [(sku,40),(name,120),(unit,32)]) or (barcode is not None and (not isinstance(barcode,str) or len(barcode)>65)):raise ValueError()
            result.append((sku.strip(),name.strip(),unit.strip(),integer(amount,0,10**9),(barcode or '').strip(),integer(reorder,0,10**7),integer(rx,0,1)))
        book.close()
        if not result:raise ValueError()
        return result
    except Exception as e:
        raise ValueError('Kiểm tra mẫu Excel, tối đa 500 dòng. SKU và mã vạch phải ở dạng văn bản. Không dùng công thức.') from e


def demand(history,baseline,days):
    """Fit a ridge trend to weekly totals, evaluated on the last two full weeks."""
    if len(history)<12 or sum(x>0 for x in history)<8 or not any(history[:2]):
        return baseline*days,False
    def predict(series,h):
        center=(len(series)-1)/2
        mean=sum(series)/len(series)
        slope=sum((i-center)*v for i,v in enumerate(series))/(sum((i-center)**2 for i in range(len(series)))+8)
        return max(0,min(2*max(series),mean+slope*(center+h)))
    train=history[:-2]
    error=sum(abs(y-predict(train,i)) for i,y in enumerate(history[-2:],1))
    if error>=sum(abs(y-sum(train[-4:])/4) for y in history[-2:]):return baseline*days,False
    return sum(predict(history,i//7+1)/7 for i in range(days)),True


def template():
    try:from openpyxl import Workbook
    except ImportError:raise ValueError('Cần cài python3-openpyxl.')
    book=Workbook()
    sheet=book.active
    sheet.append('sku name unit price barcode reorder_point requires_rx'.split())
    for col in 'ABCDEFG':
        sheet.column_dimensions[col].width=28
        if col in 'AE':sheet.column_dimensions[col].number_format='@'
    sheet.freeze_panes='A2'
    buf=io.BytesIO()
    book.save(buf)
    return buf.getvalue()
