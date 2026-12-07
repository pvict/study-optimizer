"""Regression: compact mock-error editor, with real writes to a disposable fixture."""
import argparse
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from osler.adaptive_service import AdaptiveService
from osler.mock_exams import MockExams
from osler.planner_service import today_local
from osler.storage import Repository
from scripts.audit_run_web import fixture, server, contrast


def verify(output, channel):
    from playwright.sync_api import expect, sync_playwright

    if output:
        output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='ritmo-exam-errors-') as tmp:
        root = Path(tmp)
        folder = root/'synthetic'
        fixture(folder)
        service = AdaptiveService(Repository(folder))
        catalog, _ = service.catalog(today_local().isoformat())
        exam = next(r for r in MockExams(service.repository).active() if r['exam']['name'] == 'Simulado sintético')
        key = exam['exam_key']
        paths = [r['path'] for r in catalog[:12]]
        service.save_mock_errors(key, exam['version'], [{'path': p, 'errors': None} for p in paths],
                                 service.mock_errors(key)['annotation_id'], service.agenda.token())
        with (root/'server.log').open('wb') as log, sync_playwright() as pw:
            process, url = server(folder, True, log)
            try:
                browser = pw.chromium.launch(channel=channel, headless=True)
                for width, height, theme in ((1440, 900, 'light'), (1440, 900, 'dark'),
                                              (768, 1024, 'light'), (390, 844, 'light'),
                                              (390, 844, 'dark'), (320, 740, 'dark')):
                    page = browser.new_page(viewport={'width': width, 'height': height}, color_scheme=theme,
                                            has_touch=width < 500)
                    errors = []
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    page.set_default_timeout(10000)
                    page.goto(url+'/provas')
                    page.get_by_role('button', name='Correção', exact=True).click()
                    page.get_by_label('Escolher simulado ou treino').select_option(key)
                    section = page.locator('section').filter(has=page.get_by_role('heading', name='Temas errados e reforço'))
                    inputs = section.locator('form').first.locator('input[type=number]')
                    expect(inputs).to_have_count(12)
                    # Dense desktop type without shrinking touch keyboards on mobile.
                    assert page.evaluate("getComputedStyle(document.documentElement).fontSize") == '14px'
                    assert inputs.first.evaluate('e=>getComputedStyle(e).fontSize') == ('16px' if width <= 600 else '14px')
                    for field in (section.get_by_label('Escolher simulado ou treino'),
                                  section.get_by_role('searchbox', name='Buscar tema errado'), inputs.first):
                        unfocused = field.evaluate('e=>getComputedStyle(e).borderColor')
                        focus = field.evaluate("""e=>{e.focus({preventScroll:true}); const s=getComputedStyle(e);
                          return [s.outlineStyle, s.borderColor, s.boxShadow]}""")
                        assert focus[0] == 'none' and focus[1] != unfocused, (width, theme, focus, unfocused)
                        assert focus[2] == 'none' or 'inset' in focus[2]
                        field.evaluate('e=>e.blur()')
                    metrics = inputs.evaluate_all('els => els.map(e => {const r=e.getBoundingClientRect(); return [r.x,r.width,r.height]})')
                    # Actual regression: the original flex rows changed width and x for every topic name.
                    assert max(r[0] for r in metrics)-min(r[0] for r in metrics) <= 1, (width, metrics)
                    assert max(r[1] for r in metrics)-min(r[1] for r in metrics) <= 1, (width, metrics)
                    assert all(56 <= r[1] <= 96 and 40 <= r[2] <= 48 for r in metrics), metrics
                    region = section.get_by_role('region', name='Temas selecionados')
                    assert region.evaluate('e=>e.scrollHeight > e.clientHeight && e.clientHeight <= 400')
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                    assert contrast(page, '.exam-error-table th') >= 4.5
                    assert contrast(page, '.exam-error-table input') >= 4.5
                    assert region.locator('tbody tr').evaluate_all("""rows=>rows.every(row=>{
                      const input=row.querySelector('input').getBoundingClientRect();
                      const action=row.querySelector('button').getBoundingClientRect();
                      return action.width===44 && action.height===44 && Math.abs(input.y-action.y)<=1;
                    })""")
                    # Full path remains on demand; removing uses a target with an accessible name.
                    first = region.locator('tbody tr').first
                    first.locator('summary').click()
                    expect(first.get_by_text(' › '.join(paths[0]))).to_be_visible()
                    first.locator('summary').click()
                    if output:
                        section.screenshot(path=output/f'correcao-{width}-{theme}.png')
                    if width == 1440 and theme == 'light':
                        inputs.first.fill('2')
                        region.locator('tbody tr').last.get_by_role('button', name='Retirar tema', exact=False).click()
                        candidate = next(r for r in catalog if r['path'] not in paths)
                        page.get_by_role('searchbox', name='Buscar tema errado').fill(candidate['path'][-1])
                        if output:
                            section.screenshot(path=output/'busca-1440-light.png')
                        page.get_by_role('button', name='Incluir '+ ' › '.join(candidate['path']), exact=True).click()
                        expect(inputs).to_have_count(12)
                        page.get_by_role('button', name='Conferir', exact=True).click()
                        expect(page.get_by_role('heading', name='Confira antes de aplicar')).to_be_visible()
                        page.get_by_role('button', name='Voltar', exact=True).click()
                        expect(inputs.first).to_have_value('2')
                        page.get_by_role('button', name='Conferir', exact=True).click()
                        with page.expect_response(lambda response: response.url.endswith('/api/study/exams/errors')
                                                  and response.request.method == 'POST') as posted:
                            page.get_by_role('button', name='Salvar temas errados').click()
                        assert posted.value.ok, posted.value.text()
                        expect(inputs.first).to_be_visible()
                        expect(inputs.first).to_have_value('2')
                        saved = service.mock_errors(key)['errors']
                        assert len(saved) == 12 and saved[0]['errors'] == 2
                        assert all(r['errors'] is None for r in saved[1:])
                        assert paths[-1] not in [r['path'] for r in saved]
                        assert candidate['path'] in [r['path'] for r in saved]
                        paths[-1] = candidate['path']
                    assert not errors, errors
                    page.close()
                browser.close()
            finally:
                process.terminate()
                process.wait(timeout=15)
    print('Correção: colunas, toque, altura, contraste, detalhes e gravação verificados (6 combinações).')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--channel', default='msedge')
    args = parser.parse_args()
    verify(args.output, args.channel)
