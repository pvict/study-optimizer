"""Exercita a interface React com um banco sintético e um servidor descartável."""
import argparse
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.audit_run_web import fixture, server


def verify(output, channel):
    from playwright.sync_api import expect, sync_playwright

    if output:
        output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='ritmo-react-audit-') as tmp:
        root = Path(tmp)
        data = root/'synthetic'
        fixture(data)
        with (root/'server.log').open('wb') as log, sync_playwright() as playwright:
            process, url = server(data, True, log)
            try:
                browser = playwright.chromium.launch(channel=channel, headless=True)
                for width, height, theme in ((1440,900,'light'), (390,844,'dark')):
                    page = browser.new_page(viewport={'width':width,'height':height}, color_scheme=theme)
                    errors = []
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    page.set_default_timeout(12000)
                    page.goto(url+'/')
                    expect(page.get_by_role('heading', name='Hoje', exact=True)).to_be_visible()
                    expect(page.locator('iframe')).to_have_count(0)
                    expect(page.get_by_test_id('stApp')).to_have_count(0)
                    page.evaluate("window.__documentLife = 'same-document'")

                    def nav(label):
                        menu = page.get_by_role('button', name='Menu', exact=True)
                        if menu.is_visible():
                            menu.click()
                        page.get_by_role('navigation').get_by_role('link', name=label, exact=True).click()
                        expect(page.get_by_role('heading', name=label, exact=True)).to_be_visible()
                        assert page.evaluate("window.__documentLife === 'same-document'")

                    def capture(name):
                        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                        assert not errors, errors
                        if output:
                            page.screenshot(path=output/f'{name}-{width}-{theme}.png')

                    page.get_by_role('button', name='Lista extra', exact=True).click()
                    dialog = page.get_by_role('dialog')
                    expect(dialog.get_by_label('Questões extras')).to_be_visible()
                    capture('lista-extra')
                    dialog.get_by_role('button', name='Registrar agrupamento', exact=True).click()
                    expect(dialog.get_by_role('combobox', name='Agrupamento', exact=True)).to_be_visible()
                    page.keyboard.press('Escape')
                    expect(dialog).to_have_count(0)

                    nav('Provas')
                    expect(page.get_by_role('heading', name='Resultados registrados')).to_be_visible()
                    capture('provas')
                    if width == 1440:
                        page.get_by_role('button',name='Registrar simulado',exact=True).click()
                        dialog.get_by_label('Nome do simulado').fill('Prova sintética React')
                        dialog.get_by_label('Questões',exact=True).fill('10')
                        dialog.get_by_label('Acertos',exact=True).fill('6')
                        dialog.get_by_role('button',name='Revisar registro',exact=True).click()
                        expect(dialog.get_by_role('heading',name='Confira antes de aplicar')).to_be_visible()
                        dialog.get_by_role('button',name='Salvar resultado',exact=True).click()
                        expect(page.get_by_role('heading',name='Temas errados e reforço')).to_be_visible()
                        expect(page.get_by_role('searchbox',name='Buscar tema errado')).to_be_visible()
                        capture('correcao')

                    nav('Flashcards')
                    expect(page.get_by_role('heading', name='Fila de hoje')).to_be_visible()
                    capture('flashcards')
                    page.get_by_role('button', name='Temas', exact=True).click()
                    expect(page.get_by_role('heading', name='Temas dos cards')).to_be_visible()
                    expect(page.get_by_label('Buscar deck')).to_be_visible()

                    nav('Progresso')
                    expect(page.get_by_role('heading', name='Sua evolução')).to_be_visible()
                    expect(page.get_by_role('img', name='Acerto ao longo do período', exact=True)).to_be_visible()
                    expect(page.get_by_label('Acertos por tipo de prática')).to_be_visible()
                    capture('evolucao')
                    page.get_by_role('button', name='Em atenção', exact=True).click()
                    expect(page.get_by_role('button', name='Lista completa', exact=True)).to_be_visible()
                    page.get_by_role('button', name='Lista completa', exact=True).click()
                    expect(page.get_by_role('article').first).to_be_visible()
                    capture('atencao')
                    page.get_by_role('button', name='Mais', exact=True).click()
                    page.get_by_role('button', name='Catálogo de temas', exact=True).click()
                    page.get_by_role('searchbox', name='Buscar tema').fill('Insuficiência Cardíaca')
                    expect(page.get_by_role('columnheader', name='Revisão indicada')).to_be_visible()
                    page.get_by_text('Filtros dos resultados', exact=True).click()
                    page.get_by_label('Consultar vagas previstas no calendário').check()
                    expect(page.get_by_role('columnheader', name='Vaga prevista')).to_be_visible()

                    nav('Configuração e dados')
                    expect(page.get_by_role('heading', name='Meta e rotina')).to_be_visible()
                    page.get_by_text('Roteiro simplificado', exact=True).click()
                    page.get_by_label('Tipo de dia').select_option('plantao')
                    page.get_by_label('Tempo disponível').select_option('90')
                    expect(page.get_by_text('Resolva questões e entenda a correção')).to_be_visible()
                    page.get_by_role('button', name='Atualizar dados', exact=True).click()
                    expect(page.get_by_label('Tabela do Planner (HTML ou TXT)')).to_be_visible()
                    page.get_by_role('button', name='Rotina', exact=True).click()
                    menu = page.get_by_role('button', name='Menu', exact=True)
                    if menu.is_visible():
                        menu.click()
                    nav_update = page.locator('#sidebar').get_by_role('link', name='Atualizar dados', exact=True, include_hidden=True)
                    nav_update.click()
                    expect(nav_update).to_have_attribute('aria-current', 'page')
                    expect(page.get_by_label('Tabela do Planner (HTML ou TXT)')).to_be_visible()
                    page.get_by_text('Colar HTML', exact=True).click()
                    expect(page.get_by_label('HTML completo')).to_be_visible()
                    page.get_by_role('button', name='Flashcards de erros', exact=True).click()
                    expect(page.get_by_label('Árvore de cards de erros')).to_be_visible()
                    page.get_by_text('Colar HTML', exact=True).click()
                    expect(page.get_by_label('HTML completo')).to_be_visible()
                    assert page.evaluate("window.__documentLife === 'same-document'")
                    capture('dados')

                    nav('Agenda')
                    expect(page.get_by_role('button', name='Próximo mês')).to_be_visible()
                    expect(page.get_by_role('heading', name='Reorganizar agenda')).to_be_visible()
                    page.get_by_role('button', name='Semana', exact=True).click()
                    expect(page.get_by_role('button', name='Ajustar este dia')).to_be_visible()
                    page.get_by_role('button', name='Ajustar este dia').click()
                    expect(dialog.get_by_label('Questões no dia')).to_be_visible()
                    page.keyboard.press('Escape')
                    page.get_by_role('button', name='Agenda', exact=True).click()
                    expect(page.get_by_label('Ir para uma data')).to_be_visible()
                    page.get_by_role('button', name='Mês', exact=True).click()
                    capture('agenda')
                    page.get_by_text('Simulação de tempo e capacidade', exact=True).click()
                    page.get_by_label('Período em dias').fill('5')
                    page.get_by_role('button', name='Simular rotina', exact=True).click()
                    expect(page.get_by_role('button', name='Baixar rotina CSV')).to_be_visible()
                    capture('simulacao')
                    page.close()
                browser.close()
            finally:
                process.terminate()
                process.wait(timeout=15)
    print('Telas React validadas sem navegação de documento, em desktop claro e celular escuro.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--channel', default='msedge')
    args = parser.parse_args()
    verify(args.output, args.channel)
