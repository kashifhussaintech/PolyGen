"""Run only against a local preview with an empty disposable database."""
import os
import subprocess
import sys
from playwright.sync_api import sync_playwright

base = 'http://127.0.0.1:8080'
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.getenv('TEST_BROWSER'))
    probe = p.request.new_context()
    assert probe.get(base + '/healthz').json().get('preview'), 'Use site/preview.py for testing'
    probe.dispose()
    from getpass import getpass
    context = browser.new_context()
    login = context.new_page()
    login.goto(base)
    assert login.url.endswith('/owner/login')
    login.fill('[name=email]', input("Local preview email: "))
    login.fill('[name=password]', getpass("Local preview password: "))
    login.fill('[name=code]', getpass("Fresh local preview code: "))
    with login.expect_response(lambda r: r.url.endswith('/owner/login') and r.request.method == 'POST') as sign_in:
        login.click('button')
    assert sign_in.value.status == 303, sign_in.value.status
    login.locator('#contact').wait_for(timeout=30000)
    login.close()
    errors = []
    for width in [320,390,768,1440]:
        page = context.new_page()
        page.set_viewport_size({'width':width,'height':844})
        page.set_default_timeout(30000)
        page.on('pageerror', lambda error: errors.append(str(error)))
        for path in ['/privacy.html','/terms.html','/refunds.html','/missing','/']:
            response = page.goto(base+path)
            assert response.status == (404 if path == '/missing' else 200)
            assert page.locator('h1').count() == 1
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width,path)
        assert page.locator('[data-count=demo]').bounding_box()['y'] < 790
        page.get_by_text('Prediction',exact=True).click()
        assert 'sample row' in page.locator('#explain').inner_text()
        assert not page.locator('#analytics').is_checked()
        assert not page.locator('#sandbox').is_visible()
        page.locator('[data-count=demo]').click()
        page.fill('[name=name]', 'Local Test')
        page.fill('[name=email]', 'local@example.org')
        page.fill('[name=message]', 'This is a disposable test.')
        page.click('#contact button[type=submit]')
        assert not page.locator('#result').inner_text()
        page.check('[name=consent]')
        page.click('#contact button[type=submit]')
        page.get_by_text('Your demo request was saved.',exact=False).wait_for()
        print(width, 'passed')
        page.close()
    assert not errors, errors
    client = context.request
    for path in ['/api/assets','/api/jobs','/api/site/leads','/api/auth/me','/docs','/.env','/build.py']:
        assert client.get(base+path).status in (404,405)
    client.dispose()
    browser.close()
subprocess.run([sys.executable, "site/ops.py", "monitor", base], check=True)
