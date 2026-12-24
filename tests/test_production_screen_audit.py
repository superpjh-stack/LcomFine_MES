"""생산부·출하실 전체 메뉴의 기본 화면과 본문 내 화면 이동 권한을 확인한다."""
from html.parser import HTMLParser
from urllib.parse import urlsplit

from lcomfine.app import nav, ontology
from test_dev1_common import client


class ScreenLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.main = False
        self.links = set()

    def handle_starttag(self, tag, attrs):
        if tag == "main":
            self.main = True
        if self.main and tag == "a":
            href = dict(attrs).get("href") or ""
            if href.startswith("/"):
                self.links.add(urlsplit(href).path)

    def handle_endtag(self, tag):
        if tag == "main":
            self.main = False


def test_production_menu_and_links():
    _check_menu("PR")


def test_shipping_menu_and_links():
    _check_menu("SH")


def _check_menu(role):
    user = client(role.lower())
    allowed = dict(ontology.role_screens(role))
    paths = {s.path: s.screen_id for s in nav.SCREENS}
    assert allowed
    failures = []
    for sid in allowed:
        page = user.get(nav.path_of(sid), headers={"accept": "text/html"}, follow_redirects=False)
        if page.status_code != 200 or 'id="main"' not in page.text:
            failures.append((sid, page.status_code))
            continue
        parser = ScreenLinks()
        parser.feed(page.text)
        destinations = {paths[url] for url in parser.links if url in paths} - {sid}
        for dest in destinations - allowed.keys():
            failures.append((sid, dest))
    assert not failures, failures
