"""엑셀(.xlsx) 내려받기 한 곳 — 모든 글자 셀은 문자열(수식 셀 0 · DEF-QA3-004). COL-040 · SHP-030 이 쓴다."""
from __future__ import annotations

import io
from datetime import date, datetime
from urllib.parse import quote

from fastapi.responses import Response
from openpyxl import Workbook


def text_cell(ws, row_no: int, col_no: int, value) -> None:
    """글자는 **문자열 셀로 고정**한다 — 원문이 `=CMD|…`, `=HYPERLINK(…)`, `+`, `-`, `@` 로 시작해도 수식이 되지 않는다
    (openpyxl 은 `=` 로 시작하는 글자를 수식 셀(data_type f)로 쓴다). 날짜는 ISO 글자, 수는 그대로."""
    if isinstance(value, datetime):
        value = value.strftime("%Y-%m-%d %H:%M")
    elif isinstance(value, date):
        value = value.isoformat()
    cell = ws.cell(row=row_no, column=col_no, value=value)
    if isinstance(cell.value, str):
        cell.data_type = "s"


def download(headers: list[str], rows: list[list], filename: str, title: str) -> Response:
    wb = Workbook()
    ws = wb.active
    ws.title = title[:31]
    for j, h in enumerate(headers, start=1):
        text_cell(ws, 1, j, h)
    for i, r in enumerate(rows, start=2):
        for j, v in enumerate(r, start=1):
            text_cell(ws, i, j, v)
    buf = io.BytesIO()
    wb.save(buf)
    ascii_name = filename.encode("ascii", "ignore").decode() or "download.xlsx"
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{ascii_name}"; filename*=UTF-8\'\'{quote(filename)}'})
