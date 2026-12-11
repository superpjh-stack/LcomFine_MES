from datetime import date
from test_dev3_prp import c, w, _daily  # noqa: F401


def test_stop_only_and_loss_only_remain_visible(c, w):
    _daily(w,w.wo_id,date(2002,2,10),w.tag+'EQ',10,0,10,0,60)
    utilization = c['pr'].get('/prp/utilization?year=2002&month=2')
    assert utilization.status_code == 200
    assert '0.0' in utilization.text and '2002년 2월' in utilization.text
    assert '표시할 가동·정지 시간이 없습니다' not in utilization.text
    machines = c['pr'].get('/prp/machines?date_from=2002-02-01&date_to=2002-02-28')
    assert machines.status_code == 200 and '막대 길이 = 양품 + 로스' in machines.text
    assert '표시할 양품·로스 수량이 없습니다' not in machines.text
    assert 'data-kpi="loss_qty"' in machines.text and '10.000' in machines.text


def test_report_empty_states_and_invalid_dates(c, w):
    empty = c['sh'].get('/prp/completion',params={'date_from':'2000-01-01','date_to':'2000-01-31','customer':w.customer_id})
    assert '0 <small>건</small>' in empty.text and '내역 없음' in empty.text
    assert '지시 전체 완료를 뜻하지 않습니다' in empty.text
    for path in ('machines','completion'):
        bad = c['admin'].get('/prp/'+path+'?date_from=2026-12-11&date_to=2026-01-01')
        assert bad.status_code == 422 and 'value="2026-12-11"' in bad.text
    utilization = c['pr'].get('/prp/utilization?year=2099&month=1')
    assert '선택한 월에 등록된 생산일보가 없습니다' in utilization.text
    assert '0 <small>대</small>' in utilization.text
