"""Start a self-contained Huiyan instance, then verify its HTTP bootstrap."""
import os
from pathlib import Path
import secrets
import subprocess
import urllib.request

ROOT = Path(__file__).resolve().parent.parent


def run(*args):
    subprocess.run(args, cwd=ROOT, check=True)


def main():
    env = ROOT / '.env'
    if not env.exists():
        contents = (ROOT / '.env.example').read_text(encoding='utf-8')
        contents = contents.replace('HUIYAN_STUDENT_IDS=\n', 'HUIYAN_STUDENT_IDS=' + secrets.token_hex(16) + '\n')
        with os.fdopen(os.open(env, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w', encoding='utf-8') as output:
            output.write(contents)
        print('Created .env. The initial login code is stored there.')
    settings = dict(line.split('=', 1) for line in env.read_text(encoding='utf-8-sig').splitlines()
                    if '=' in line and not line.lstrip().startswith('#'))
    for name in ('materials', 'runtime-config'):
        (ROOT / name).mkdir(exist_ok=True)
    compose = ('docker', 'compose')
    local_embedding = settings.get('HUIYAN_EMBED_URL', '').strip(' "\'') in ('', 'http://embedding:11434/api/embed')
    if local_embedding:
        compose += ('--profile', 'embedding')
    run(*compose, 'up', '-d', '--build', '--wait', '--wait-timeout', '160')
    if local_embedding:
        run(*compose, 'exec', '-T', 'embedding', 'ollama', 'pull', 'qwen3-embedding:0.6b')
    port = int(os.getenv('HUIYAN_WEB_PORT', settings.get('HUIYAN_WEB_PORT', '8790')))
    base = f'http://127.0.0.1:{port}/huiyan'
    with urllib.request.urlopen(base+'/api/bootstrap', timeout=10) as response:
        if response.status != 200:
            raise RuntimeError('Bootstrap returned an unexpected status')
    print(f'Huiyan is ready at {base}')


if __name__ == '__main__':
    main()
