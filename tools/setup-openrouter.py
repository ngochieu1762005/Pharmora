"""Set the per-account OpenRouter option for the Ubuntu pharmora service."""
import getpass
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile
import warnings


def write_file(path,text):
    path.parent.mkdir(mode=0o750,parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile('w',dir=path.parent,delete=False) as f:
        f.write(text)
    os.replace(f.name,path)


def main():
    if os.geteuid()!=0 or not sys.stdin.isatty():
        sys.exit('Chạy bằng root trong cửa sổ SSH tương tác.')
    db=Path('/var/lib/pharmora/pharmavision.sqlite3')
    if not db.is_file():sys.exit('Không tìm thấy database Pharmora tại '+str(db))
    email=input('Email tài khoản đã đăng ký trong Pharmora: ').strip()
    with sqlite3.connect(db.as_uri()+'?mode=ro',uri=True) as conn:
        row=conn.execute('SELECT u.id,u.full_name,p.name FROM users u JOIN pharmacies p ON p.id=u.pharmacy_id WHERE u.email=? COLLATE NOCASE AND u.enabled=1',(email,)).fetchone()
    if not row:sys.exit('Không tìm thấy tài khoản đang hoạt động. Kiểm tra email.')
    print(f'Tài khoản #{row[0]}: {row[1]} · {row[2]}')
    if input('Chỉ bật AI cho tài khoản này, thay cấu hình OpenRouter trước đó? [y/N] ').lower()!='y':
        sys.exit('Đã hủy, chưa thay đổi cấu hình.')
    warnings.simplefilter('error',getpass.GetPassWarning)
    key=getpass.getpass('Dán khóa OpenRouter MỚI (không hiện ký tự) rồi Enter: ').strip()
    if not re.fullmatch(r'sk-or-[A-Za-z0-9_-]{20,}',key):sys.exit('Sai định dạng khóa OpenRouter.')
    env=Path('/etc/pharmora/openrouter.env')
    unit=Path('/etc/systemd/system/pharmora.service.d/50-openrouter.conf')
    write_file(env,f'OPENROUTER_API_KEY={key}\nPHARMORA_AI_USER_IDS={row[0]}\nOPENROUTER_MODEL=openai/gpt-4.1-mini\n')
    write_file(unit,'[Service]\nEnvironmentFile='+str(env)+'\n')
    for args in (['daemon-reload'],['restart','pharmora'],['is-active','pharmora']):
        subprocess.run(['systemctl',*args],check=True)
    print('Đã cấu hình. Mở Trợ lý dược sĩ, tích Dùng AI qua OpenRouter và gửi câu hỏi để kiểm tra API.')


if __name__=='__main__':
    main()
