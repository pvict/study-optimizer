"""Valida navegação recolhível, tema e responsividade em navegador real."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from scripts.audit_run_web import fixture, server


def check(page, url, output=None):
    page.set_default_timeout(8000)
    page.goto(url)
    expect(page.get_by_role('heading', name='Hoje', exact=True)).to_be_visible()
    sidebar = page.get_by_role('navigation', name='Navegação')
    main = page.locator('#main-content')
    theme = sidebar.get_by_role('button', name='Modo escuro')
    expect(theme.locator('svg[aria-hidden="true"]')).to_be_visible()
    icon = theme.locator('svg').inner_html()
    collapse = sidebar.get_by_role('button', name='Recolher menu')
    expect(collapse).to_have_attribute('aria-expanded', 'true')
    initial = sidebar.bounding_box()['width']
    page.wait_for_load_state('networkidle')
    page.evaluate("window.testSidebar='same-document'")
    calls = []
    page.on('request', lambda request: calls.append(request.url) if '/api/' in request.url else None)
    if output:
        sidebar.screenshot(path=output/'sidebar-expandida.png')
    collapse.click()
    expand = sidebar.get_by_role('button', name='Expandir menu')
    expect(expand).to_have_attribute('aria-expanded', 'false')
    page.wait_for_function("Math.abs(document.querySelector('#sidebar').getBoundingClientRect().width - 76) < .5")
    page.wait_for_function("Math.abs(document.querySelector('#main-content').getBoundingClientRect().left - document.querySelector('#sidebar').getBoundingClientRect().right) < 1")
    for link in ('Hoje', 'Agenda', 'Provas', 'Progresso', 'Flashcards', 'Configuração e dados'):
        expect(sidebar.get_by_role('link', name=link, exact=True)).to_be_visible()
        expect(sidebar.get_by_role('link', name=link, exact=True)).to_have_attribute('title', link)
    centers = sidebar.locator('svg').evaluate_all("(icons) => icons.map(e => {const r=e.getBoundingClientRect();return r.left+r.width/2})")
    assert max(centers)-min(centers) <= 1, centers
    theme.click()
    light = sidebar.get_by_role('button', name='Modo claro')
    expect(light.locator('svg[aria-hidden="true"]')).to_be_visible()
    assert light.locator('svg').inner_html() != icon
    expect(page.locator('html')).to_have_attribute('data-theme', 'dark')
    assert not calls, calls
    assert page.evaluate('window.testSidebar') == 'same-document'
    if output:
        sidebar.screenshot(path=output/'sidebar-recolhida-escura.png')
    sidebar.get_by_role('link',name='Agenda',exact=True).click()
    expect(page.get_by_role('heading',name='Agenda',exact=True)).to_be_visible()
    expect(sidebar.get_by_role('link',name='Agenda',exact=True)).to_have_attribute('aria-current','page')
    page.reload()
    expect(expand).to_be_visible()
    assert sidebar.bounding_box()['width'] < 100
    expect(light).to_be_visible()
    assert abs(main.bounding_box()['x'] - sidebar.bounding_box()['width']) < 1
    expand.click()
    expect(collapse).to_be_visible()
    page.wait_for_function("width => Math.abs(document.querySelector('#sidebar').getBoundingClientRect().width - width) < .5", arg=initial)
    collapse.click()
    page.wait_for_function("Math.abs(document.querySelector('#sidebar').getBoundingClientRect().width - 76) < .5")
    page.set_viewport_size({'width':768,'height':1024})
    expect(expand).to_be_visible()
    assert abs(main.bounding_box()['x'] - sidebar.bounding_box()['width']) < 1
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.set_viewport_size({'width':390,'height':844})
    expect(sidebar).not_to_be_visible()
    page.get_by_role('button',name='Menu',exact=True).click()
    expect(sidebar).to_be_visible()
    assert sidebar.bounding_box()['width'] >= 200
    expect(sidebar.get_by_role('link',name='Hoje',exact=True)).to_be_visible()
    expect(sidebar.locator('.nav-link .sidebar-text').first).to_be_visible()
    expect(expand).not_to_be_visible()
    if output:
        sidebar.screenshot(path=output/'sidebar-celular.png')
    sidebar.get_by_role('link',name='Hoje',exact=True).click()
    expect(sidebar).not_to_be_visible()
    expect(page.get_by_role('heading',name='Hoje',exact=True)).to_be_visible()
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')


def run(output=None):
    if output:
        output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='ritmo-sidebar-') as temp:
        root = Path(temp)
        folder = root/'scenario'
        fixture(folder)
        with (root/'runtime.log').open('wb') as log, sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel='msedge', headless=True)
            process, url = server(folder, True, log)
            try:
                for motion in ('no-preference','reduce'):
                    page = browser.new_page(viewport={'width':1440,'height':900}, color_scheme='light', reduced_motion=motion)
                    errors = []
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    check(page, url, output if motion == 'no-preference' else None)
                    assert not errors, errors
                    print(f'OK: desktop, mobile, theme, persistence, reduced motion={motion}', flush=True)
                    page.close()
            finally:
                process.terminate()
                process.wait(timeout=10)
                browser.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    run(parser.parse_args().output)
