"""Code 128(B) 바코드 → 인라인 SVG. 외부 라이브러리 없이 그린다.

글자는 ASCII 32~126 만 담는다 — 한글이 든 코드는 None (화면이 「바코드로 만들 수 없는 코드」라고 보인다).
"""

from __future__ import annotations

from markupsafe import Markup, escape

#: 값 0~106 의 막대 · 빈칸 너비 (104 = 시작 B · 106 = 끝)
_WIDTHS = """
212222 222122 222221 121223 121322 131222 122213 122312 132212 221213 221312 231212 112232 122132 122231 113222 123122 123221
223211 221132 221231 213212 223112 312131 311222 321122 321221 312212 322112 322211 212123 212321 232121 111323 131123 131321
112313 132113 132311 211313 231113 231311 112133 112331 132131 113123 113321 133121 313121 211331 231131 213113 213311 213131
311123 311321 331121 312113 312311 332111 314111 221411 431111 111224 111422 121124 121421 141122 141221 112214 112412 122114
122411 142112 142211 241211 221114 413111 241112 134111 111242 121142 121241 114212 124112 124211 411212 421112 421211 212141
214121 412121 111143 111341 131141 114113 114311 411113 411311 113141 114131 311141 411131 211412 211214 211232 2331112
""".split()
_START_B, _STOP, _QUIET = 104, 106, 10


def svg(text: str, *, module_mm: float = 0.3, height_mm: float = 14) -> Markup | None:
    """text 의 바코드. 담을 수 없는 글자가 있거나 비었으면 None."""
    if not text or any(not 32 <= ord(c) <= 126 for c in text):
        return None
    values = [_START_B, *(ord(c) - 32 for c in text)]
    values += [(values[0] + sum(i * v for i, v in enumerate(values[1:], 1))) % 103, _STOP]
    x, bars = _QUIET, []
    for v in values:
        for n, w in enumerate(map(int, _WIDTHS[v])):
            if n % 2 == 0:
                bars.append(f"M{x} 0h{w}v1h-{w}z")
            x += w
    total = x + _QUIET
    return Markup(f'<svg class="barcode" role="img" aria-label="바코드 {escape(text)}" viewBox="0 0 {total} 1" preserveAspectRatio="none" '
                  f'shape-rendering="crispEdges" style="width:{total * module_mm:.1f}mm;height:{height_mm}mm">'
                  f'<rect width="{total}" height="1" fill="white"/><path fill="black" d="{"".join(bars)}"/></svg>')
