"""Set the per-account OpenRouter option for the Ubuntu pharmora service."""
import argparse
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


def prompt(label, *, secret=False):
    read = getpass.getpass if secret else input
    for _ in range(3):
        try:
            value = read(label).strip()
            value.encode('utf-8', errors='strict')
            return value
        except UnicodeError:
            print('Du lieu nhap khong hop le. Tat bo go tieng Viet va nhap lai.', file=sys.stderr)
        except getpass.GetPassWarning:
            sys.exit('Khong the an khoa. Hay dung SSH tuong tac.')
        except (EOFError, KeyboardInterrupt):
            sys.exit('Da huy. Chua thay doi cau hinh.')
    sys.exit('Khong doc duoc du lieu. Hay mo lai SSH va thu lai.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--email',help='Email of the existing Pharmora account')
    args=parser.parse_args()
    if os.geteuid()!=0 or not sys.stdin.isatty():
        sys.exit('Chạy bằng root trong cửa sổ SSH tương tác.')
    db=Path('/var/lib/pharmora/pharmavision.sqlite3')
    if not db.is_file():sys.exit('Không tìm thấy database Pharmora tại '+str(db))
    email=args.email.strip() if args.email is not None else prompt('Email Pharmora: ')
    try:
        email.encode('utf-8', errors='strict')
    except UnicodeError:
        sys.exit('Email khong hop le. Tat bo go tieng Viet va thu lai.')
    with sqlite3.connect(db.as_uri()+'?mode=ro',uri=True) as conn:
        row=conn.execute('SELECT u.id,u.full_name,p.name FROM users u JOIN pharmacies p ON p.id=u.pharmacy_id WHERE u.email=? COLLATE NOCASE AND u.enabled=1',(email,)).fetchone()
    if not row:sys.exit('Không tìm thấy tài khoản đang hoạt động. Kiểm tra email.')
    print(f'Tài khoản #{row[0]}: {row[1]} · {row[2]}')
    if prompt('Chi bat AI cho tai khoan nay, thay cau hinh OpenRouter truoc do? [y/N] ').lower()!='y':
        sys.exit('Đã hủy, chưa thay đổi cấu hình.')
    warnings.simplefilter('error',getpass.GetPassWarning)
    key=prompt('Dan khoa OpenRouter MOI (an ky tu), roi Enter: ', secret=True)
    if not re.fullmatch(r'sk-or-[A-Za-z0-9_-]{20,}',key):sys.exit('Sai định dạng khóa OpenRouter.')
    env=Path('/etc/pharmora/openrouter.env')
    unit=Path('/etc/systemd/system/pharmora.service.d/50-openrouter.conf')
    model=os.getenv('OPENROUTER_MODEL','').strip()
    if not model and env.exists():
        model=next((line.partition('=')[2].strip() for line in env.read_text().splitlines()
                    if line.startswith('OPENROUTER_MODEL=')),'')
    if not model:
        model=prompt('Ma mo hinh (nha-cung-cap/ten-mo-hinh): ')
    if not re.fullmatch(r'[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.:/-]+',model):
        sys.exit('Ma mo hinh khong hop le.')
    write_file(env,f'OPENROUTER_API_KEY={key}\nPHARMORA_AI_USER_IDS={row[0]}\nOPENROUTER_MODEL={model}\n')
    write_file(unit,'[Service]\nEnvironmentFile='+str(env)+'\n')
    for args in (['daemon-reload'],['restart','pharmora'],['is-active','pharmora']):
        subprocess.run(['systemctl',*args],check=True)
    print('Đã cấu hình. Mở Trợ lý dược sĩ, tích Hỗ trợ bằng AI và gửi câu hỏi để kiểm tra API.')


if __name__=='__main__':
    main()
