from pathlib import Path
import json
from playwright.sync_api import sync_playwright
from lcomfine.app.settings import get_settings
out=Path(__file__).parent
with sync_playwright() as p:
 b=p.chromium.launch()
 page=b.new_page(viewport={'width':1280,'height':900}); errors=[]
 page.on('pageerror',lambda e:errors.append(str(e)))
 page.goto('http://127.0.0.1:8021/login')
 page.fill('[name=login_id]','admin');page.fill('[name=password]',get_settings().seed_password)
 page.locator('#login-form button.btn-primary').click();page.wait_for_url('http://127.0.0.1:8021/')
 page.goto('http://127.0.0.1:8021/rpt/summary')
 toggle=page.locator('[data-menu-toggle]');sub=page.locator('[data-menu="RPT"] [data-submenu-toggle]')
 assert sub.get_attribute('aria-expanded')=='true'
 sub.click();page.wait_for_timeout(250);assert sub.get_attribute('aria-expanded')=='false'
 assert page.locator('#submenu-RPT').evaluate('(e)=>e.inert')
 sub.press('Enter');page.wait_for_timeout(250);assert sub.get_attribute('aria-expanded')=='true'
 assert not any(c in page.locator('#side-menu').inner_text() for c in '⓪①②③④⑤⑥⑦')
 before=page.locator('#main').bounding_box()['x'];toggle.click();page.wait_for_timeout(300)
 assert toggle.get_attribute('aria-expanded')=='false'
 assert page.locator('#side-menu').evaluate('(e)=>e.inert')
 assert page.locator('#main').bounding_box()['x']<before
 toggle.click();page.wait_for_timeout(300)
 page.screenshot(path=str(out/'desktop.png'))
 for width in [1000,390]:
  page.set_viewport_size({'width':width,'height':844});page.wait_for_timeout(300)
  assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
 assert toggle.get_attribute('aria-expanded')=='false'
 toggle.click();page.wait_for_timeout(300)
 assert page.locator('#side-menu').bounding_box()['x']==0
 page.screenshot(path=str(out/'mobile.png'))
 page.keyboard.press('Escape');page.wait_for_timeout(300)
 assert toggle.get_attribute('aria-expanded')=='false'
 assert toggle.evaluate('(e)=>e===document.activeElement')
 toggle.click();page.wait_for_timeout(250);page.mouse.click(375,400);page.wait_for_timeout(250)
 assert toggle.get_attribute('aria-expanded')=='false'
 toggle.click();page.locator('[data-menu-close]').click();assert toggle.get_attribute('aria-expanded')=='false'
 page.set_viewport_size({'width':1280,'height':900});page.wait_for_timeout(250)
 assert toggle.get_attribute('aria-expanded')=='true'
 assert not errors,errors
 result={'desktop_slide':'PASS','submenu_click_keyboard':'PASS','current_menu_open':'PASS','number_removal':'PASS','mobile_escape_outside_close':'PASS','responsive_widths':[1280,1000,390],'javascript_errors':errors}
 (out/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
 print(json.dumps(result,ensure_ascii=False))
 b.close()
