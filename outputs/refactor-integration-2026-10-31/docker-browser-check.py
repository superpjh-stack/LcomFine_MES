from pathlib import Path
import json
from playwright.sync_api import sync_playwright
from lcomfine.app.settings import get_settings
out=Path('outputs/refactor-integration-2026-10-31/docker-browser');out.mkdir(exist_ok=True)
results=[]
with sync_playwright() as p:
    browser=p.chromium.launch()
    for width in (1280,390):
        context=browser.new_context(viewport={'width':width,'height':900})
        page=context.new_page();errors=[]
        page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto('http://127.0.0.1:18020/login')
        page.fill('input[name=login_id]','admin')
        page.fill('input[name=password]',get_settings().seed_password)
        page.locator('#login-form button.btn-primary').click();page.wait_for_load_state('networkidle')
        assert '/login' not in page.url,'Docker login failed'
        for path in ('/mgt/targets','/mgt/thresholds','/mgt/issues','/mgt/financial-imports','/rpt/summary','/rpt/orders'):
            response=page.goto('http://127.0.0.1:18020'+path);page.wait_for_load_state('networkidle')
            sw,iw=page.evaluate('[document.documentElement.scrollWidth,window.innerWidth]')
            file=f'{width}-{path.strip("/").replace("/","-")}.png';page.screenshot(path=str(out/file),full_page=True)
            row={'width':width,'path':path,'status':response.status,'scroll_width':sw,'inner_width':iw,'page_errors':errors.copy(),'screenshot':file}
            row['ok']=row['status']==200 and sw<=iw and not errors
            results.append(row);print(f'{path} @{width}: {"PASS" if row["ok"] else "FAIL"}',flush=True)
        context.close()
    browser.close()
(out/'result.json').write_text(json.dumps(results,ensure_ascii=False,indent=2))
raise SystemExit(sum(not row['ok'] for row in results))
