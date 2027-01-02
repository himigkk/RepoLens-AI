"""Open the generated walkthrough via file://, without app, network or model."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright,expect

ROOT=Path(__file__).resolve().parents[1]
with sync_playwright() as playwright:
    browser=playwright.chromium.launch(executable_path=os.environ.get('CHROMIUM_EXECUTABLE') or None,args=['--no-sandbox'])
    page=browser.new_page(viewport={'width':1280,'height':920},color_scheme='dark')
    external=[]
    page.on('request',lambda r: external.append(r.url) if r.url.startswith(('http://','https://')) else None)
    page.goto((ROOT/'docs/demo/index.html').as_uri())
    expect(page.get_by_role('heading',name='See what a code change could break.')).to_be_visible()
    page.get_by_role('link',name='Explore the regression').click()
    expect(page.get_by_text('service.py:4',exact=True)).to_be_visible()
    expect(page.locator('#broken .metric').nth(1)).to_have_text('1')
    expect(page.locator('#repair .metric').nth(1)).to_have_text('0')
    page.locator('#paths details').first.locator('summary').first.click()
    expect(page.locator('#paths .flow').first).to_be_visible()
    expect(page.locator('#paths').get_by_text('store.py:1 · add_task',exact=True).first).to_be_visible()
    page.locator('#paths details').first.locator('details').first.locator('summary').first.click()
    expect(page.locator('#paths details').first.locator('.code').first).to_be_visible()
    page.get_by_role('link',name='See the repair').click()
    expect(page.get_by_text('return add_task(title, priority="normal")',exact=False)).to_be_visible()
    if os.environ.get('DEMO_SHOT'):
        page.evaluate('window.scrollTo(0,0)')
        page.screenshot(path=os.environ['DEMO_SHOT'])
    page.get_by_role('link',name='Русский',exact=True).click()
    expect(page.get_by_role('heading',name='Посмотри, что может сломать изменение кода.')).to_be_visible()
    page.set_viewport_size({'width':390,'height':844})
    assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
    if os.environ.get('DEMO_MOBILE_SHOT'):
        page.screenshot(path=os.environ['DEMO_MOBILE_SHOT'])
    assert not external,external
    browser.close()
print('Offline demo browser passed: real report counts, paths, exact line evidence, repair, RU/mobile, no network.')
