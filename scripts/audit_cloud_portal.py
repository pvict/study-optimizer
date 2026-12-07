"""Teste de navegador do app completo e do painel no mesmo servidor local."""
import argparse
from contextlib import suppress
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.audit_run_web import fixture
from scripts.capture_bento import _ready
from osler.adaptive_service import AdaptiveService
from osler.planner_service import today_local
from osler.storage import Repository


def verify(channel, output=None):
    from playwright.sync_api import expect, sync_playwright

    if output is not None:
        output.mkdir(parents=True, exist_ok=True)

    with TemporaryDirectory(prefix='ritmo-portal-audit-') as tmp:
        work = Path(tmp)
        data = work/'synthetic'
        fixture(data)
        service = AdaptiveService(Repository(data))
        before = len(service.store.events())
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]
        url = f'http://127.0.0.1:{port}'
        env = {**os.environ, 'RITMO_LOCAL_DATA': str(data), 'OSLER_DATA_DIR': str(data), 'RITMO_ENABLE_WRITES': '1'}
        with (work/'server.log').open('wb') as log, sync_playwright() as playwright:
            process = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'osler.run_cloud:app',
                                        '--host', '127.0.0.1', '--port', str(port), '--no-access-log'],
                                       cwd=ROOT, env=env, stdout=log, stderr=log)
            try:
                deadline = time.monotonic()+20
                while time.monotonic()<deadline and process.poll() is None:
                    with suppress(OSError):
                        with urlopen(url+'/_ritmo_health', timeout=2) as response:
                            if response.status==200:
                                break
                    time.sleep(.25)
                else:
                    raise RuntimeError((work/'server.log').read_text(encoding='utf-8', errors='replace'))
                browser = playwright.chromium.launch(channel=channel, headless=True)
                for width, height in ((1440,900),(390,844)):
                    page=browser.new_page(viewport={'width':width,'height':height}, color_scheme='light', reduced_motion='reduce')
                    sockets = []
                    page.on('websocket', lambda ws: sockets.append(ws.url))
                    page.goto(url+'/')
                    _ready(page, 'Hoje')
                    assert page.url == url+'/completo/'
                    assert any('/completo/_stcore/stream' in address for address in sockets)
                    assert page.request.get(url+'/completo/app/static/fonts/ManropeVariable.woff2').ok
                    expect(page.get_by_test_id('stException')).to_have_count(0)
                    for key, title in (
                        ('calendar','Calendário de estudos'), ('mocks','Seus simulados'), ('evolution','Sua evolução'),
                        ('flashcards','Seus cards de erros'), ('settings','Ajustes do plano'), ('today','Hoje'),
                    ):
                        opener = page.get_by_role('button', name='Expand sidebar',exact=True)
                        if opener.is_visible():
                            opener.click()
                        page.locator('.st-key-nav_'+key).get_by_role('button').click()
                        _ready(page,title)
                        expect(page.get_by_test_id('stException')).to_have_count(0)
                        if output is not None and key in {'mocks', 'flashcards', 'today'}:
                            page.screenshot(path=output/f'{key}-{width}.png')
                    collapse = page.get_by_role('button', name='Collapse sidebar', exact=True)
                    if width<800 and collapse.is_visible():
                        collapse.click()
                    page.get_by_role('button',name='Lista extra',exact=True).first.click()
                    dialog = page.get_by_role('dialog')
                    expect(dialog.get_by_role('heading',name='Adicionar lista extra')).to_be_visible()
                    if output is not None:
                        page.screenshot(path=output/f'lista-extra-{width}.png')
                    page.keyboard.press('Escape')
                    expect(dialog).to_have_count(0)
                    page.get_by_role('button',name='Registrar este bloco',exact=True).first.click()
                    expect(dialog.get_by_role('heading',name='Registrar resultado')).to_be_visible()
                    if width==1440:
                        fields = dialog.get_by_test_id('stNumberInput')
                        fields.nth(0).locator('input').fill('8')
                        fields.nth(1).locator('input').fill('6')
                        dialog.get_by_role('button',name='Revisar registro',exact=True).click()
                        expect(dialog.get_by_role('heading',name='Conferir registro')).to_be_visible()
                        dialog.get_by_role('button',name='Salvar resultado',exact=True).click()
                        expect(dialog.get_by_role('heading',name='Registro concluído')).to_be_visible()
                        assert len(service.store.events())==before+1
                    page.goto(url+'/painel/')
                    expect(page.get_by_role('heading', name='Hoje',exact=True)).to_be_visible()
                    page.get_by_role('link',name='Abrir agenda',exact=True).click()
                    expect(page.get_by_role('heading',name='Agenda',exact=True)).to_be_visible()
                    assert page.url == url+'/painel/agenda'
                    menu = page.get_by_role('button',name='Menu',exact=True)
                    if menu.is_visible():
                        menu.click()
                    page.get_by_role('link',name='Abrir app completo',exact=True).click()
                    _ready(page,'Hoje')
                    assert page.url == url+'/completo/'
                    page.close()
                browser.close()
                day=today_local().isoformat()
                assert any(event['entry']['questions']==8 and event['entry']['correct']==6
                           for event in service.store.active(day))
            finally:
                process.terminate()
                process.wait(timeout=10)
    print('Portal, WebSocket, menus, registro e painel validados em desktop e celular.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--channel',default='msedge')
    parser.add_argument('--output',type=Path,help='Pasta para capturas do cenário sintético.')
    args = parser.parse_args()
    verify(args.channel,args.output)
