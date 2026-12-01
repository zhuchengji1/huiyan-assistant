"""Import a folder into one owner's workspace using the same endpoint as the web uploader."""
import argparse
from http.cookiejar import CookieJar
import json
import mimetypes
from pathlib import Path
import time
from urllib.error import HTTPError
from urllib.request import build_opener, HTTPCookieProcessor, Request
from uuid import uuid4

ROOT = Path(__file__).resolve().parent.parent
FORMATS = {'.pdf', '.pptx', '.docx'}


def configuration():
    path = ROOT / '.env'
    if not path.exists():
        return {}
    return {key.strip(): value.strip().strip('"\'') for line in path.read_text(encoding='utf-8-sig').splitlines()
            if '=' in line and not line.lstrip().startswith('#') for key, value in [line.split('=', 1)]}


def api(opener, url, data=None, content_type='application/json'):
    with opener.open(Request(url, data=data, headers={'Content-Type': content_type}), timeout=180) as response:
        return json.load(response)


def upload(opener, base, file):
    boundary = uuid4().hex
    name = file.name.replace('"', '_').replace('\n', '_').replace('\r', '_')
    media = mimetypes.guess_type(file)[0] or 'application/octet-stream'
    if file.stat().st_size > 128 * 1024 * 1024:
        raise ValueError('文件大于 128 MiB')
    head = f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\nContent-Type: {media}\r\n\r\n'
    tail = f'\r\n--{boundary}--\r\n'
    data = api(opener, base+'/documents', head.encode()+file.read_bytes()+tail.encode(),
               'multipart/form-data; boundary='+boundary)
    deadline = time.monotonic()+1800
    while data['status'] in ('queued', 'processing', 'interrupted') and time.monotonic() < deadline:
        time.sleep(2)
        data = api(opener,base+'/documents/'+data['id'])
    if data['status'] != 'ready':
        raise RuntimeError(data['processing'].get('error') or data['status'])
    return data['processing'].get('course_module') or '未分科'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', required=True, type=Path)
    parser.add_argument('--base', help='Huiyan URL ending in /huiyan')
    args = parser.parse_args()
    config = configuration()
    code = config.get('HUIYAN_STUDENT_IDS', '').split(',')[0].strip()
    if not code:
        parser.error('先在本机 .env 配置 HUIYAN_STUDENT_IDS，默认导入给名单第一位。')
    base = (args.base or 'http://127.0.0.1:'+config.get('HUIYAN_WEB_PORT','8790')+'/huiyan').rstrip('/')+'/api'
    opener = build_opener(HTTPCookieProcessor(CookieJar()))
    api(opener,base+'/auth/login',json.dumps({'student_id':code}).encode())
    files = sorted(file for file in args.directory.rglob('*') if file.is_file() and file.suffix.lower() in FORMATS)
    if not files:
        parser.error('目录中未找到 PDF、PPTX 或 DOCX')
    failed=0
    for file in files:
        try:
            print(f"{file.name} · {upload(opener,base,file)}",flush=True)
        except (HTTPError, OSError, RuntimeError, ValueError) as exc:
            failed+=1
            print(f'{file.name} · 失败 · {exc}',flush=True)
    return int(bool(failed))


if __name__=='__main__':
    raise SystemExit(main())
