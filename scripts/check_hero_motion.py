"""Verifica a interação do destaque da página Hoje em um navegador real."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from scripts.audit_run_web import fixture, server


def check(page, url, *, motion, output=None):
    page.goto(url)
    page.set_default_timeout(8000)
    card = page.locator('.hero')
    expect(card).to_be_visible()
    bounds = card.bounding_box()
    assert card.evaluate("e => getComputedStyle(e).transform") == 'none'
    page.mouse.move(bounds['x']+bounds['width']*.8, bounds['y']+bounds['height']*.22)
    if motion:
        page.wait_for_function("getComputedStyle(document.querySelector('.hero')).transform !== 'none'")
        page.wait_for_function("Number(getComputedStyle(document.querySelector('.hero')).getPropertyValue('--hero-glint')) > .9")
        right = card.evaluate("e => getComputedStyle(e).transform")
        light = card.evaluate("e => getComputedStyle(e).getPropertyValue('--hero-light-x')")
        rings = card.locator('.hero-rings')
        ring_transform = rings.evaluate("e=>getComputedStyle(e, '::before').transform")
        if output:
            card.screenshot(path=output/'hero-hover.png')
        page.mouse.move(bounds['x']+bounds['width']*.2, bounds['y']+bounds['height']*.75)
        page.wait_for_function("light => getComputedStyle(document.querySelector('.hero')).getPropertyValue('--hero-light-x') !== light", arg=light)
        assert card.evaluate("e => getComputedStyle(e).transform") != right
        assert rings.evaluate("e=>getComputedStyle(e, '::before').transform") != ring_transform
        page.mouse.move(1, 1)
        page.wait_for_function("getComputedStyle(document.querySelector('.hero')).transform === 'none'")
        assert float(card.evaluate("e => getComputedStyle(e).getPropertyValue('--hero-glint')") or 0) == 0
        if output:
            card.screenshot(path=output/'hero-rest.png')
        options = card.locator('[data-block-tools] > summary')
        options.click()
        page.wait_for_function("getComputedStyle(document.querySelector('.hero')).transform === 'none'")
        page.mouse.move(bounds['x']+bounds['width']*.8, bounds['y']+bounds['height']*.5)
        page.wait_for_timeout(250)
        assert card.evaluate("e => getComputedStyle(e).transform") == 'none'
        options.click()
    else:
        page.wait_for_timeout(250)
        assert card.evaluate("e => getComputedStyle(e).transform") == 'none'
        assert float(card.evaluate("e => getComputedStyle(e).getPropertyValue('--hero-glint')") or 0) == 0
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    card.get_by_role('button', name='Registrar este bloco').click()
    expect(page.get_by_role('dialog')).to_be_visible()
    page.keyboard.press('Escape')
    expect(page.get_by_role('dialog')).not_to_be_visible()


def run(output=None):
    if output:
        output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='ritmo-hero-motion-') as temp:
        stage = Path(temp)
        data = stage/'scenario'
        fixture(data)
        with (stage/'runtime.log').open('wb') as log, sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel='msedge', headless=True)
            process, url = server(data, True, log)
            try:
                for mode, size, reduced, touch in (
                    ('light', (1440, 900), 'no-preference', False),
                    ('dark', (1440, 900), 'no-preference', False),
                    ('light', (1440, 900), 'reduce', False),
                    ('dark', (390, 844), 'no-preference', True),
                ):
                    page = browser.new_page(viewport={'width': size[0], 'height': size[1]},
                                            color_scheme=mode, reduced_motion=reduced,
                                            is_mobile=touch, has_touch=touch)
                    errors = []
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    check(page, url, motion=not touch and reduced == 'no-preference',
                          output=output if mode == 'light' and reduced == 'no-preference' else None)
                    assert not errors, errors
                    print(f'OK: {mode}, {size[0]}px, reduced motion: {reduced}', flush=True)
                    page.close()
            finally:
                process.terminate()
                process.wait(timeout=10)
                browser.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    run(parser.parse_args().output)
