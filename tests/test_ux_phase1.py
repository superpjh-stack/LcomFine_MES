"""1차 UX: 목록 복귀 조건 및 부서 업무 링크의 권한 경계를 검증한다."""
from types import SimpleNamespace
from unittest.mock import patch

from starlette.requests import Request

from lcomfine.app.routers.home import pending_tasks
from lcomfine.app.util.http import saved


def request(referer):
    return Request({"type": "http", "method": "POST", "scheme": "http",
                    "server": ("testserver", 80), "path": "/wo/requests/1", "query_string": b"",
                    "headers": [(b"host", b"testserver"), (b"accept", b"text/html"),
                                (b"referer", referer.encode())], "session": {}})


def test_save_returns_to_filtered_list_without_edit_mode():
    response = saved(request("http://testserver/wo/requests?q=label&status=&edit=42"),
                     back="/wo/requests")
    assert response.headers["location"] == "/wo/requests?q=label&status="
    assert response.status_code == 303


def test_save_does_not_copy_foreign_filters_or_replace_explicit_destination():
    for ref in ("https://other.example/wo/requests?q=secret", "http://testserver/bas/items?q=other"):
        assert saved(request(ref), back="/wo/requests").headers["location"] == "/wo/requests"
    assert saved(request("http://testserver/wo/requests?q=old"),
                 back="/wo/requests?status=new").headers["location"] == "/wo/requests?status=new"


def test_pending_tasks_filters_permissions_and_external_links_before_prioritizing():
    rows = [
        {"link": "/wo/orders?request_no=A", "event_key": "request_created"},
        {"link": "/trk/due?bucket=D-3", "event_key": "due_d3_unshipped"},
        {"link": "/sys/users", "event_key": "request_created"},
        {"link": "https://other.example/wo/orders", "event_key": "request_created"},
        {"link": "//other.example/wo/orders", "event_key": "request_created"},
        {"link": "/missing", "event_key": "request_created"},
    ]
    with patch("lcomfine.app.routers.home.notify.unread", return_value=rows), \
         patch("lcomfine.app.routers.home.rbac.can", side_effect=lambda user, sid: sid in {"WO-020", "TRK-020"}):
        tasks = pending_tasks(SimpleNamespace(role_code="PR"))
    assert [task["link"] for task in tasks] == ["/trk/due?bucket=D-3", "/wo/orders?request_no=A"]
    assert tasks[0]["urgent"] and not tasks[1]["urgent"]
