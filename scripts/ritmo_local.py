"""Executa a interface React sobre uma cópia local sem acessar a base da nuvem."""
import argparse
from pathlib import Path
import socket
import sys
import threading
import webbrowser

import uvicorn
from starlette.middleware.trustedhost import TrustedHostMiddleware

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from osler.run_web import Config, create_app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dados', type=Path)
    parser.add_argument('--gravar', action='store_true', help='Permitir lançamento de atividades nesta cópia.')
    parser.add_argument('--abrir', action='store_true')
    parser.add_argument('--porta', type=int, default=0)
    args = parser.parse_args()
    if not (args.dados / 'osler.sqlite3').is_file():
        parser.error('Restaure o histórico em uma nova pasta e indique essa pasta.')
    if not (ROOT / 'web/dist/index.html').is_file():
        parser.error('Compile o React com npm ci e npm run build na pasta web.')
    api = create_app(Config(local=args.dados.resolve(), allow_writes=args.gravar))
    api.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1'])
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', args.porta))
        url = 'http://127.0.0.1:' + str(sock.getsockname()[1]) + '/'
        print('Cópia local com gravação' if args.gravar else 'Consulta local', url, flush=True)
        if args.abrir:
            threading.Timer(1.0, webbrowser.open, args=[url]).start()
        server = uvicorn.Server(uvicorn.Config(api, access_log=False))
        server.run(sockets=[sock])


if __name__ == '__main__':
    main()
