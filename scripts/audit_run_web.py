"""Exercita a interface React em um servidor local com dados descartáveis."""
from contextlib import suppress
from datetime import timedelta
import argparse
import json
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
from osler.adaptive_service import AdaptiveService
from osler.mock_exams import MockExam, MockExams
from osler.planner_service import today_local
from osler.storage import Repository
from osler.study_dashboard import date_label
from scripts.check_bento_tools import seed_cards
from scripts.seed_demo_data import seed_demo_data

SIZES = [(320, 740), (390, 844), (768, 1024), (1024, 768), (1440, 900)]


def fixture(folder):
    today = today_local()
    seed_demo_data(folder, today)
    seed_cards(folder)
    repo = Repository(folder)
    service = AdaptiveService(repo)
    theme = next(t['path'] for t in service.catalog(today.isoformat())[0] if t['path'][-1] == 'Insuficiência Cardíaca')
    for offset in (2, 4):
        MockExams(repo).save(MockExam((today-timedelta(days=offset)).isoformat(), 40, 26,
            name=f'Simulado de teste {offset}', topics=[{'path': theme, 'questions': 7, 'correct': 2}]))
    reservation = (today+timedelta(days=4)).isoformat()
    service.apply_mock_schedule(service.preview_mock_schedule(reservation, 7))
    return reservation


def server(folder, writes, log):
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    url = f'http://127.0.0.1:{port}'
    process = subprocess.Popen(
        [sys.executable, '-m', 'uvicorn', 'osler.run_web:app', '--host', '127.0.0.1', '--port', str(port), '--no-access-log'],
        cwd=ROOT, stdout=log, stderr=log, env={**os.environ, 'RITMO_LOCAL_DATA':str(folder),
                                              'RITMO_ENABLE_WRITES': '1' if writes else '0'},
    )
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline and process.poll() is None:
        with suppress(OSError):
            with urlopen(url+'/api/today', timeout=3) as response:
                if response.status == 200:
                    return process, url
        time.sleep(.25)
    process.terminate()
    process.wait(timeout=10)
    raise RuntimeError('O servidor de auditoria não respondeu.')


def accessibility(page, axe_source):
    if not page.evaluate('Boolean(window.axe)'):
        page.add_script_tag(path=axe_source)
    result = page.evaluate("""async()=>await axe.run({
      runOnly: {type:'tag', values:['wcag2a','wcag2aa','wcag21a','wcag21aa']}
    })""")
    return [{'id': v['id'], 'targets': [n['target'] for n in v['nodes']]} for v in result['violations']]


def contrast(page, selector, background=None):
    return page.locator(selector).first.evaluate(r"""(element, background) => {
      const rgb = c => (c.match(/[\d.]+/g)||[]).map(Number);
      const lum = c => rgb(c).slice(0,3).map(n=>n/255).map(n=>n<=.04045?n/12.92:((n+.055)/1.055)**2.4)
        .reduce((sum,n,i)=>sum+n*[.2126,.7152,.0722][i],0);
      let surface=element;
      while (surface && getComputedStyle(surface).backgroundColor==='rgba(0, 0, 0, 0)') surface=surface.parentElement;
      const shades=[lum(getComputedStyle(element).color),lum(background||getComputedStyle(surface).backgroundColor)].sort((a,b)=>b-a);
      return (shades[0]+.05)/(shades[1]+.05);
    }""", background)


def geometry(group):
    return group.evaluate("""e=>{
      const bounds = n => n.getBoundingClientRect();
      const left = bounds(e.querySelector('strong'));
      const label = bounds(e.querySelector('.disclosure'));
      const icon = bounds(e.querySelector('.chevron'));
      return [Math.abs(left.y+left.height/2-label.y-label.height/2),
        bounds(e).right-label.right, Math.abs(icon.y+icon.height/2-label.y-label.height/2)];
    }""")


def capture(browser, url, reservation, output, axe_source):
    from playwright.sync_api import expect

    results = []
    for width, height in SIZES:
        for theme in ('light', 'dark'):
            page = browser.new_page(viewport={'width':width,'height':height}, color_scheme=theme,
                                    is_mobile=width<500, has_touch=width<500)
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.set_default_timeout(8000)
            page.goto(url)
            expect(page.get_by_role('heading', name='Hoje', exact=True)).to_be_visible()
            expect(page.locator('.day.booked').first).to_be_visible()
            assert page.evaluate("async()=>{await document.fonts.ready;return [...document.fonts].some(f=>f.family==='Manrope'&&f.status==='loaded')}")
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            priorities = page.locator('.priorities')
            center, margin, arrow = geometry(priorities)
            assert center <= 1 and 12 <= margin <= 18 and arrow <= 3, (width, theme, center, margin, arrow)
            checks = {
                'texto no destaque': contrast(page, '.hero p', 'rgb(115, 88, 213)'),
                'rótulo da carga': contrast(page, '.dashboard aside small'),
                'título das prioridades': contrast(page, '.priorities strong'),
            }
            if width>=1024:
                sidebar = page.get_by_role('navigation')
                theme_switch = sidebar.get_by_role('button')
                assert theme_switch.bounding_box()['y']+theme_switch.bounding_box()['height'] >= height-18
                inactive = sidebar.get_by_role('link',name='Agenda',exact=True)
                background = inactive.evaluate('e=>getComputedStyle(e).backgroundColor')
                inactive.hover()
                assert inactive.evaluate('e=>getComputedStyle(e).backgroundColor') != background
                checks['navegação no hover'] = contrast(page, '#sidebar a[href="/agenda"]')
            assert min(checks.values()) >= 4.5, checks
            violations = accessibility(page, axe_source)
            assert not violations, (width, theme, violations)
            if width in (320,390,768,1440):
                page.screenshot(path=output/f'01-hoje-{width}-{theme}.png', full_page=True)
            priorities.locator('summary').click()
            expect(priorities.get_by_text('Mostrar menos')).to_be_visible()
            center, margin, arrow = geometry(priorities)
            assert center <= 1 and 12 <= margin <= 18 and arrow <= 3
            if width in (390,1440):
                page.screenshot(path=output/f'02-prioridades-{width}-{theme}.png')
            priorities.locator('summary').click()
            reserve = page.get_by_role('button', name=f'{date_label(reservation)} · com atividades', exact=True)
            if width < 500:
                reserve.tap()
            else:
                reserve.hover()
            expect(page.locator('.day-preview li').first).to_be_visible()
            assert contrast(page, '.day-preview li') >= 4.5
            if width in (390,1440):
                page.locator('.day-preview').scroll_into_view_if_needed()
                page.screenshot(path=output/f'03-calendario-{width}-{theme}.png')
            page.evaluate("window.auditNavigation='same-document'")
            page.get_by_role('link',name='Abrir agenda').click()
            expect(page.get_by_role('heading',name='Agenda',exact=True)).to_be_visible()
            assert page.evaluate('window.auditNavigation') == 'same-document'
            page.locator('.agenda [aria-current="date"]').click()
            page.get_by_text('Ver blocos do dia',exact=True).click()
            expect(page.locator('.agenda-blocks li').first).to_be_visible()
            page.locator('.day.booked').last.click()
            expect(page.locator('.day-preview li').first).to_be_visible()
            violations = accessibility(page, axe_source)
            assert not violations, (width, theme, violations)
            if width in (390,1440):
                page.screenshot(path=output/f'04-agenda-{width}-{theme}.png')
            if width==1440:
                current_label = page.locator('.month-label').inner_text()
                page.get_by_role('button',name='Próximo mês',exact=True).click()
                expect(page.locator('.month-label')).not_to_have_text(current_label)
                expect(page.get_by_role('button',name='Mês anterior',exact=True)).to_be_visible()
                assert page.evaluate('window.auditNavigation') == 'same-document'
                page.screenshot(path=output/f'04-agenda-mes-seguinte-{theme}.png')
                page.go_back()
                expect(page.locator('.month-label')).to_have_text(current_label)
            page.go_back()
            expect(page.get_by_role('heading',name='Hoje',exact=True)).to_be_visible()
            page.get_by_role('button',name='Registrar este bloco').first.click()
            dialog = page.get_by_role('dialog')
            expect(dialog.get_by_role('heading',name='Registrar resultado')).to_be_visible()
            fields = dialog.locator('.fields input')
            if width>390:
                tops = [field.bounding_box()['y'] for field in fields.all()]
                assert max(tops)-min(tops) <= 1, tops
            assert contrast(page, 'dialog input') >= 4.5
            page.locator('input[name=correct]').fill('1000000')
            dialog.get_by_role('button',name='Revisar registro').click()
            expect(dialog.get_by_role('alert')).to_contain_text('Informe os acertos')
            expect(page.locator('input[name=correct]')).to_be_focused()
            assert contrast(page, '.field-error') >= 4.5
            if width in (390,1440):
                dialog.screenshot(path=output/f'05-registro-validacao-{width}-{theme}.png')
            dialog.get_by_label('Questões feitas').fill('8')
            dialog.get_by_label('Acertos',exact=True).fill('6')
            dialog.get_by_label('Acertos com convicção').fill('5')
            dialog.get_by_text('Flashcards criados',exact=True).click()
            dialog.get_by_label('Quantidade').fill('2')
            dialog.get_by_role('button',name='Revisar registro').click()
            expect(dialog.get_by_role('heading',name='Conferir registro')).to_be_focused()
            violations = accessibility(page, axe_source)
            assert not violations, (width, theme, violations)
            if width in (390,1440):
                dialog.screenshot(path=output/f'06-confirmacao-{width}-{theme}.png')
            dialog.get_by_role('button',name='Voltar',exact=True).click()
            expect(dialog.get_by_label('Acertos',exact=True)).to_have_value('6')
            page.keyboard.press('Escape')
            expect(dialog).to_have_count(0)
            assert not errors, errors
            results.append({'width':width,'height':height,'theme':theme,
                            'contrast':{key:round(value,2) for key,value in checks.items()},
                            'priority_margin':round(margin,2),'axe_violations':0})
            page.close()
    page = browser.new_page(viewport={'width':1440,'height':900})
    page.goto(url)
    expect(page.get_by_role('heading',name='Hoje',exact=True)).to_be_visible()
    completed = page.get_by_role('button',name='Feitas',exact=False)
    before = int(completed.inner_text().split('(')[1].rstrip(')'))
    page.evaluate("window.auditNavigation='same-document'")
    page.get_by_role('button',name='Registrar este bloco').first.click()
    dialog = page.get_by_role('dialog')
    dialog.get_by_label('Questões feitas').fill('8')
    dialog.get_by_label('Acertos',exact=True).fill('6')
    dialog.get_by_label('Acertos com convicção').fill('5')
    dialog.get_by_role('button',name='Revisar registro').click()
    with page.expect_response(lambda r: r.url.endswith('/api/blocks') and r.status==200):
        dialog.get_by_role('button',name='Salvar resultado').click()
    expect(dialog.get_by_role('heading',name='Registro concluído')).to_be_visible()
    expect(dialog).to_contain_text('75% de acertos')
    dialog.screenshot(path=output/'07-resultado.png')
    dialog.get_by_role('button',name='Voltar ao plano').click()
    expect(completed).to_have_text(f'Feitas ({before+1})')
    completed.click()
    expect(page.get_by_text('6/8 acertos',exact=True)).to_be_visible()
    assert page.evaluate('window.auditNavigation') == 'same-document'
    page.screenshot(path=output/'08-blocos-feitos.png')
    correct_completed(page, before+1)
    page.screenshot(path=output/'08-blocos-corrigidos.png')
    page.close()
    return results


def correct_completed(page, completed_count):
    from playwright.sync_api import expect
    row = page.locator('.completed-row').filter(has_text='6/8 acertos')
    row.get_by_role('button',name='Corrigir registro de',exact=False).click()
    dialog = page.get_by_role('dialog')
    expect(dialog.get_by_role('heading',name='Corrigir registro')).to_be_visible()
    expect(dialog.get_by_label('Questões feitas')).to_have_value('8')
    expect(dialog.get_by_label('Acertos',exact=True)).to_have_value('6')
    expect(dialog.get_by_label('Acertos com convicção')).to_have_value('5')
    dialog.get_by_label('Questões feitas').fill('10')
    dialog.get_by_label('Acertos',exact=True).fill('9')
    dialog.get_by_label('Acertos com convicção').fill('8')
    dialog.get_by_role('button',name='Revisar registro').click()
    with page.expect_response(lambda r: r.url.endswith('/api/study/results') and r.status==200):
        dialog.get_by_role('button',name='Salvar resultado').click()
    expect(dialog.get_by_role('heading',name='Registro corrigido')).to_be_visible()
    dialog.get_by_role('button',name='Voltar ao plano').click()
    expect(page.get_by_role('button',name=f'Feitas ({completed_count})')).to_have_attribute('aria-pressed','true')
    expect(page.get_by_text('9/10 acertos',exact=True)).to_be_visible()
    expect(page.get_by_text('6/8 acertos',exact=True)).to_have_count(0)
    assert page.evaluate('window.auditNavigation') == 'same-document'


def run(output, axe_source, channel):
    from playwright.sync_api import expect, sync_playwright

    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='ritmo-run-audit-') as temp:
        stage = Path(temp)
        data = stage/'scenario'
        reservation = fixture(data)
        with (stage/'runtime.log').open('wb') as log, sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel=channel, headless=True)
            process, url = server(data, True, log)
            try:
                results = capture(browser, url, reservation, output, axe_source)
            finally:
                process.terminate()
                process.wait(timeout=10)
            process, url = server(data, False, log)
            try:
                page = browser.new_page(viewport={'width':1440,'height':900})
                page.goto(url)
                expect(page.get_by_role('link',name='Registrar no app completo')).to_be_visible()
                expect(page.get_by_role('button',name='Registrar este bloco')).to_have_count(0)
                page.screenshot(path=output/'09-modo-conferencia.png')
                page.route('**/api/today',lambda route: route.fulfill(status=503,json={'detail':'Sem resposta do armazenamento.'}))
                page.reload()
                expect(page.get_by_role('alert')).to_contain_text('Sem resposta do armazenamento.')
                page.screenshot(path=output/'10-indisponibilidade.png')
                page.unroute('**/api/today')
                page.get_by_role('button',name='Tentar novamente').click()
                expect(page.get_by_role('heading',name='Hoje',exact=True)).to_be_visible()
                page.close()
            finally:
                process.terminate()
                process.wait(timeout=10)
                browser.close()
    (output/'resultado.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
    print(f'{len(results)} combinações de tela e tema. Capturas em {output}.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--axe', type=Path, required=True)
    parser.add_argument('--channel', default='msedge')
    arguments = parser.parse_args()
    run(arguments.output, arguments.axe, arguments.channel)
