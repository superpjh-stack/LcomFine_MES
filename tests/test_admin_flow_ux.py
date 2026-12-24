# tests/test_admin_flow_ux.py — 전산 관리자 흐름 사용성(D-539 · 전산 관리자 점검 2026-12-20):
# 사용자 등록 → 부서 권한 확인 → 문서관리 계정 연결 → 로그로 확인. 한 사용자(사번)를 들고 네 화면을 오간다.
import pytest

from lcomfine.db import conn
from test_dev1_common import cleanup, client, make_user, uniq


@pytest.fixture
def who():
    prefix = uniq("admux")
    login_id, _pw, uid = make_user(prefix, "SL")
    yield {"login": login_id, "id": uid}
    conn.x("delete from sso_token where user_id = %s", (uid,))
    conn.x("delete from doc_account_map where user_id = %s", (uid,))
    conn.x("delete from sys_user where user_id = %s", (uid,))
    cleanup(prefix)


@pytest.mark.fn("F-SYS-014")
def test_user_row_leads_to_role_map_and_logs(who):
    page = client("admin").get("/sys/users", params={"q": who["login"]})
    assert page.status_code == 200
    row = page.text.split(f"<code>{who['login']}</code>", 1)[1].split("</tr>", 1)[0]
    assert 'href="/sys/roles#role-SL"' in row
    assert f'href="/doc/account-map?q={who["login"]}"' in row
    assert f'href="/sys/logs?tab=change&amp;login={who["login"]}"' in row


@pytest.mark.fn("F-SYS-022")
def test_role_user_count_opens_those_users(who):
    page = client("admin").get("/sys/roles")
    assert page.status_code == 200
    assert 'id="role-SL"' in page.text and 'href="/sys/users?role=SL&amp;status=%EC%A0%95%EC%83%81"' in page.text
    users = client("admin").get("/sys/users", params={"role": "SL", "status": "정상"})
    assert users.status_code == 200 and who["login"] in users.text


@pytest.mark.fn("F-DOC-024")
def test_account_map_rows_lead_to_user_and_sso_log(who):
    c = client("admin")
    page = c.get("/doc/account-map")
    assert page.status_code == 200
    un = page.text.split("data-unmapped=", 1)[1]
    assert f'href="/sys/users?q={who["login"]}"' in un                       # 미연결 사용자 → 사용자 관리
    conn.x("insert into doc_account_map (user_id, account_id, created_by) values (%s, %s, 'test')", (who["id"], who["login"] + "-doc"))
    mapped = c.get("/doc/account-map", params={"q": who["login"]}).text.split("data-unmapped=", 1)[0]
    assert f'href="/sys/users?q={who["login"]}"' in mapped
    assert "/sys/logs?tab=sso" not in mapped                                  # 발급 기록 0 — 볼 기록이 없다
    conn.x("insert into sso_token (jti, user_id, account_id, expires_at) values (gen_random_uuid(), %s, %s, now() + interval '60 seconds')",
           (who["id"], who["login"] + "-doc"))
    mapped = c.get("/doc/account-map", params={"q": who["login"]}).text.split("data-unmapped=", 1)[0]
    assert f'href="/sys/logs?tab=sso&amp;login={who["login"]}"' in mapped     # 발급 기록 → SSO 로그


@pytest.mark.fn("F-SYS-041")
def test_logs_for_one_user_lead_back_and_erp_tab_to_uploads(who):
    c = client("admin")
    page = c.get("/sys/logs", params={"tab": "change", "login": who["login"]})
    assert page.status_code == 200
    nxt = page.text.split('aria-label="이 조건으로 다음 확인"', 1)[1].split("</nav>", 1)[0]
    assert f'href="/sys/users?q={who["login"]}"' in nxt and f'href="/doc/account-map?q={who["login"]}"' in nxt
    plain = c.get("/sys/logs", params={"tab": "change"}).text
    assert "/sys/users?q=" not in plain                                       # 사용자를 고르지 않았으면 없다
    erp = c.get("/sys/logs", params={"tab": "erp"})
    assert erp.status_code == 200 and 'href="/col/uploads"' in erp.text
