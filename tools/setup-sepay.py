"""Configure one pharmacy for incoming transfers. No keys in command history."""
from pathlib import Path
import getpass
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import warnings


def write(path,text):
    path.parent.mkdir(mode=0o750,parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile('w',dir=path.parent,delete=False) as f:
        f.write(text)
    os.replace(f.name,path)


def main():
    if os.geteuid() or not sys.stdin.isatty():sys.exit('Chạy bằng root trong SSH tương tác.')
    warnings.simplefilter('error',getpass.GetPassWarning)
    db=Path('/var/lib/pharmora/pharmavision.sqlite3')
    ident=input('ID nha thuoc (xem trang Van hanh): ').strip()
    with sqlite3.connect(db.as_uri()+'?mode=ro',uri=True) as c:
        row=c.execute('SELECT id,name FROM pharmacies WHERE id=?',(ident,)).fetchone()
    if not row:sys.exit('Không tìm thấy nhà thuốc.')
    bank=input('Ma ngan hang theo SePay: ').strip()
    account=input('So tai khoan: ').strip()
    if not re.fullmatch('[a-zA-Z0-9]{2,32}',bank) or not re.fullmatch('[a-zA-Z0-9]{4,32}',account):
        sys.exit('Kiểm tra ngân hàng và tài khoản.')
    print('Nhà thuốc',row[0],row[1],'·',bank,account)
    if input('Thay cau hinh SePay hien tai va khoi dong lai Pharmora? [y/N] ').lower()!='y':sys.exit('Đã hủy.')
    key=getpass.getpass('SePay webhook HMAC secret (an): ')
    if not re.fullmatch('[a-zA-Z0-9._+/=-]{16,256}',key):sys.exit('Kiểm tra định dạng khóa HMAC.')
    env=Path('/etc/pharmora/sepay.env')
    write(env,f'SEPAY_PHARMACY_ID={row[0]}\nSEPAY_BANK={bank}\nSEPAY_ACCOUNT={account}\nSEPAY_WEBHOOK_SECRET={key}\n')
    write(Path('/etc/systemd/system/pharmora.service.d/55-sepay.conf'),f'[Service]\nEnvironmentFile={env}\n')
    for args in (['daemon-reload'],['restart','pharmora'],['is-active','pharmora']):
        subprocess.run(['systemctl',*args],check=True)
    print('Đã lưu. Kiểm tra webhook và giao dịch thử trước khi dùng tại quầy.')


if __name__=='__main__':main()
