from playwright.sync_api import sync_playwright
from lcomfine.app.settings import get_settings
from pathlib import Path
import json
with sync_playwright() as p:
 b=p.chromium.launch();page=b.new_page(viewport={'width':390,'height':900})
 page.goto('http://127.0.0.1:18020/login');page.fill('input[name=login_id]','admin');page.fill('input[name=password]',get_settings().seed_password);page.locator('#login-form button.btn-primary').click();page.wait_for_load_state('networkidle');page.goto('http://127.0.0.1:18020/rpt/summary')
 result=page.locator('.cockpit-flow ol').evaluate('e => {e.scrollLeft=e.scrollWidth; return {scrollLeft:e.scrollLeft,scrollWidth:e.scrollWidth,clientWidth:e.clientWidth,pageWidth:document.documentElement.scrollWidth,viewport:innerWidth,lastStage:e.lastElementChild.innerText,lastRight:e.lastElementChild.getBoundingClientRect().right,containerRight:e.getBoundingClientRect().right}}')
 assert result['pageWidth']==390 and result['scrollLeft']>0 and result['lastRight']<=result['containerRight']+1
 Path('outputs/refactor-integration-2026-10-31/mobile-flow-scroll.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
 print('PASS: 390px page width; internal flow scroll reaches final stage')
 b.close()
