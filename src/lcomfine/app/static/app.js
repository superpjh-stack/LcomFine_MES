/* 공통 UI 동작 — 템플릿에는 스크립트가 없다. 이 파일 하나가 한다(외부 라이브러리 0).
   테마(라이트/다크 · localStorage) · 좌측 메뉴 슬라이드·하위 메뉴 접기 · 확인 대화(`data-confirm`) · 첫 입력 포커스 ·
   목록 정렬 · 쪽 넘김 · 수주 진행보드 자동 갱신 · 스캔칸 포커스 · 알림 팝업(`#popup-layer[data-flash]`).
   실패를 조용히 삼키지 않는다(콘솔에 남긴다). <head> 에서 읽힌다 — 테마는 곧바로, 나머지는 문서가 다 읽힌 뒤. */
(function () {
  "use strict";
  var THEME_KEY = "lcomfine-theme";
  var root = document.documentElement;
  function storedTheme() {
    try { return localStorage.getItem(THEME_KEY); } catch (e) { return null; }
  }
  var saved = storedTheme();
  if (saved === "light" || saved === "dark") root.setAttribute("data-theme", saved);

  function ready(fn) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", fn); else fn();
  }

  ready(function () {
  /* 테마 토글 — 지금 보이는 테마의 반대로 고정한다 */
  document.querySelectorAll("[data-theme-toggle]").forEach(function (b) {
    b.addEventListener("click", function () {
      var cur = root.getAttribute("data-theme") ||
        (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
      var next = cur === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", next);
      try { localStorage.setItem(THEME_KEY, next); } catch (e) { console.warn("테마 저장 실패", e); }
    });
  });

  /* 슬라이드 메뉴: 데스크톱은 본문 폭을 확장하고 모바일은 오버레이로 연다. */
  var menuBtn = document.querySelector("[data-menu-toggle]");
  var side = document.getElementById("side-menu");
  var narrow = window.matchMedia("(max-width: 900px)");
  if (menuBtn && side) {
    function setMenu(open, restoreFocus) {
      document.body.classList.toggle("menu-open", open);
      document.body.classList.toggle("menu-collapsed", !open);
      menuBtn.setAttribute("aria-expanded", String(open));
      side.inert = !open;
      if (restoreFocus) menuBtn.focus();
    }
    setMenu(!narrow.matches);
    narrow.addEventListener("change", function () { setMenu(!narrow.matches); });
    menuBtn.addEventListener("click", function () {
      var open = menuBtn.getAttribute("aria-expanded") !== "true";
      setMenu(open);
      if (open && narrow.matches) side.querySelector("[data-menu-close]").focus();
    });
    side.querySelector("[data-menu-close]").addEventListener("click", function () { setMenu(false, true); });
    document.addEventListener("click", function (e) {
      if (narrow.matches && document.body.classList.contains("menu-open") &&
          !side.contains(e.target) && !menuBtn.contains(e.target)) setMenu(false);
    });
    document.addEventListener("keydown", function (e) {
      if (!document.body.classList.contains("menu-open")) return;
      if (e.key === "Escape") { setMenu(false, true); return; }
      if (e.key === "Tab" && narrow.matches) {
        var items = Array.from(side.querySelectorAll('button, a[href]')).filter(function (el) {
          return !el.closest('[inert]') && el.getClientRects().length;
        });
        var first = items[0], last = items[items.length - 1];
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
      }
    });
  }
  // 좁은 화면에서는 같은 메뉴를 서랍으로 옮긴다. 계정·테마·로그아웃 동작과 권한은 그대로 둔다.
  if (side && document.querySelector(".hdr .topnav")) {
    var header = document.querySelector(".hdr");
    var mobileTools = document.createElement("div");
    mobileTools.className = "mobile-tools";
    side.querySelector("[data-menu-close]").after(mobileTools);
    var movable = Array.from(document.querySelectorAll(".hdr .topnav, .hdr [data-theme-toggle], .hdr .who, .hdr form[action='/logout']")).map(function (el) {
      var slot = document.createComment("header");
      el.before(slot);
      return {el:el, slot:slot};
    });
    function syncHeader() {
      movable.forEach(function (part) {
        if (narrow.matches) mobileTools.append(part.el);
        else part.slot.after(part.el);
      });
    }
    syncHeader();
    narrow.addEventListener("change", syncHeader);
    header.classList.add("compact-header");
    menuBtn.setAttribute("aria-label", "전체 메뉴");
    var shortcut = header.querySelector(".cmd-trigger__kbd");
    if (shortcut && !/Mac|iPhone|iPad/.test(navigator.platform)) shortcut.textContent = "Ctrl K";
  }

  // 메뉴별 선 아이콘은 장식용이며 버튼 이름은 기존 한글 메뉴명을 사용한다.
  var symbols = {
    HOME: "M3 10 12 3l9 7v11h-6v-7H9v7H3Z",
    BAS: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
    STD: "M6 9V3h12v6M6 18H3V9h18v9h-3M6 14h12v7H6zM17 11h1",
    WO: "M8 5H4v16h16V5h-4M8 3h8v4H8zM8 12h8M8 16h5",
    MAT: "M3 11v10h18V11M3 15h5l2 3h4l2-3h5M12 3v10M8 9l4 4 4-4",
    PRD: "M3 21V4h4v9l7-5v5l7-5v13zM7 17h2m3 0h2m3 0h1",
    INS: "M4 4h13v5M4 4v16h8M8 9l2 2 3-4M20 16a4 4 0 1 1-8 0 4 4 0 1 1 8 0m-1 3 3 3",
    QC: "M12 2 4 5v6q0 7 8 11 8-4 8-11V5zM8 11l3 3 5-6",
    INV: "m3 7 9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5M12 12v10M8 5l9 5",
    SHP: "M2 17V5h13v12H8m7-8h4l3 4v4h-2M6 15a2 2 0 1 1 0 4 2 2 0 1 1 0-4M18 15a2 2 0 1 1 0 4 2 2 0 1 1 0-4",
    COL: "M3 6h18v14H3zM3 6l14-4v4M21 11h-7v5h7M17 13.5h1",
    TRK: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0m-2 5 6 6",
    LOT: "M3 7V3h4m10 0h4v4m0 10v4h-4M7 21H3v-4M6 8v8m4-8v8m3-8v8m5-8v8",
    PRP: "M3 3v18h18M8 16v-5m5 5V5m5 11V8",
    RPT: "M3 4h18v13H3zM8 21h8m-4-4v4M6 13l4-4 3 2 5-5",
    MGT: "M20 12a8 8 0 1 1-8-8M16 12a4 4 0 1 1-4-4m0 4 9-9m-1 5h-4V4",
    DOC: "M3 5h7l2 3h9v12H3zM3 11h18",
    SYS: "M3 6h4m4 0h10M3 12h11m4 0h3M3 18h5m4 0h9M7 4h4v4H7zM14 10h4v4h-4zM8 16h4v4H8z"
  };
  document.querySelectorAll(".side__menu[data-menu]").forEach(function (group) {
    var path = symbols[group.dataset.menu];
    var title = group.querySelector("[data-submenu-toggle]");
    if (!path || !title) return;
    var icon = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    icon.setAttribute("viewBox", "0 0 24 24");
    icon.setAttribute("aria-hidden", "true");
    var line = document.createElementNS(icon.namespaceURI, "path");
    line.setAttribute("d", path);
    icon.append(line);
    title.prepend(icon);
  });
  document.querySelectorAll("[data-submenu-toggle]").forEach(function (button) {
    button.addEventListener("click", function () {
      var open = button.getAttribute("aria-expanded") !== "true";
      button.setAttribute("aria-expanded", String(open));
      button.closest(".side__menu").classList.toggle("is-open", open);
      document.getElementById(button.getAttribute("aria-controls")).inert = !open;
    });
  });

  /* 접힌 폼 열기 — 「＋ 등록」 처럼 `#id` 로 가는 링크가 접힌 <details> 안을 가리키면 그 <details> 를 연다(주소의 #id 로 열린 화면도) */
  function openTarget(hash) {
    if (!hash || hash.length < 2) return;
    var el = null;
    try { el = document.getElementById(decodeURIComponent(hash.slice(1))); } catch (e) { console.warn("앵커 해석 실패", e); return; }
    for (var d = el; d; d = d.parentElement) { if (d.tagName === "DETAILS") d.open = true; }
    if (el && el.tagName === "DETAILS") el.open = true;
  }
  openTarget(location.hash);
  document.addEventListener("click", function (e) {
    var a = e.target.closest ? e.target.closest('a[href^="#"]') : null;
    if (a) openTarget(a.getAttribute("href"));
  });

  /* 자동 제출 — `<form data-auto-submit>` 은 화면이 열리면 한 번 제출한다(문서관리 SSO 진입 · D-514 · F-DOC-011).
     토큰은 hidden 칸에만 있고 POST 로 넘어가 주소창에 남지 않는다. 막히면 사람이 단추를 누르면 된다(단추는 그대로 보인다). */
  document.querySelectorAll("form[data-auto-submit]").forEach(function (f) {
    if (f.getAttribute("data-auto-submitted")) return;
    f.setAttribute("data-auto-submitted", "1");
    try { f.submit(); } catch (e) { console.warn("자동 제출 실패 — 단추를 눌러 주세요", e); }
  });

  /* 확인 대화 — `<button data-confirm="정말 삭제할까요?">` · `<form data-confirm=…>` */
  document.addEventListener("click", function (e) {
    var el = e.target.closest ? e.target.closest("button[data-confirm], a[data-confirm], input[data-confirm]") : null;
    if (el && !window.confirm(el.getAttribute("data-confirm"))) { e.preventDefault(); e.stopPropagation(); }
  }, true);
  document.querySelectorAll("form[data-confirm]").forEach(function (f) {
    f.addEventListener("submit", function (e) { if (!window.confirm(f.getAttribute("data-confirm"))) e.preventDefault(); });
  });

  /* 조회 맥락은 탭·사용자별로 보관한다. 업무 입력은 제출 직전에만 임시 보관하며
     오류 복귀 한 번에 소비한다. 비밀번호·파일·hidden 값은 보관하지 않는다. */
  var uiPrefix = "lcomfine-ui:";
  var uiUser = document.body.dataset.uiUser;
  var uiKey = uiPrefix + uiUser;
  function readUI() {
    try {
      var value = JSON.parse(sessionStorage.getItem(uiKey) || "{}");
      return value && Date.now() - value.at < 1800000 ? value : {};
    } catch (e) { console.warn("화면 상태 읽기 실패", e); return {}; }
  }
  function writeUI(value) {
    if (!uiUser) return;
    value.at = Date.now();
    try { sessionStorage.setItem(uiKey, JSON.stringify(value)); }
    catch (e) { console.warn("화면 상태 저장 실패", e); }
  }
  function formAction(form) { return new URL(form.getAttribute("action") || location.href, document.baseURI).href; }
  function clearUI() {
    try { Object.keys(sessionStorage).filter(function (k) { return k.indexOf(uiPrefix) === 0; }).forEach(function (k) { sessionStorage.removeItem(k); }); }
    catch (e) { console.warn("화면 상태 삭제 실패", e); }
  }
  if (!uiUser) clearUI();
  var contextQuery = new URLSearchParams(location.search);
  // 주문 상세는 같은 목록의 선택 상태이므로 쪽·정렬을 목록과 공유한다.
  if (location.pathname === "/trk/orders") contextQuery.delete("detail");
  var pageKey = location.pathname + (contextQuery.size ? "?" + contextQuery.toString() : "");
  var uiState = readUI();
  var pendingForm = uiState.pending;
  if (pendingForm) { delete uiState.pending; writeUI(uiState); }
  var rememberedPage = (uiState.pages || {})[pageKey];
  var gridTables = Array.from(document.querySelectorAll("table.grid:not(.plain)")).filter(function (t) { return !t.closest(".data-table"); });
  function rowKey(row) { return row && row.cells[0] ? row.cells[0].textContent.trim() : ""; }
  function rememberPage() {
    if (!uiUser) return;
    var state = readUI();
    state.pages = state.pages || {};
    state.pages[pageKey] = { y: window.scrollY, tables: gridTables.map(function (t) {
      var heads = Array.from(t.querySelectorAll("thead th"));
      var sorted = heads.findIndex(function (th) { return !!th.dataset.sort; });
      return { page: t.dataset.page, sort: sorted, direction: sorted >= 0 ? heads[sorted].dataset.sort : "",
        selected: rowKey(t.querySelector("tr.is-selected")), x: t.parentElement.scrollLeft };
    }) };
    var keys = Object.keys(state.pages);
    while (keys.length > 20) delete state.pages[keys.shift()];
    writeUI(state);
  }
  document.addEventListener("click", function (e) {
    var row = e.target.closest && e.target.closest("table.grid tbody tr");
    if (row) {
      row.closest("table").querySelectorAll("tr.is-selected").forEach(function (r) { r.classList.remove("is-selected"); });
      row.classList.add("is-selected");
    }
  });
  window.addEventListener("pagehide", rememberPage);
  document.querySelectorAll('a[href]').forEach(function (a) {
    var url = new URL(a.href, location.href);
    if (url.origin !== location.origin || url.pathname !== location.pathname) return;
    if (url.searchParams.has("edit")) {
      new URLSearchParams(location.search).forEach(function (v, k) { if (k !== "edit" && !url.searchParams.has(k)) url.searchParams.append(k, v); });
      a.href = url.pathname + url.search + url.hash;
    } else if (!url.search && a.closest("form .actions") && new URLSearchParams(location.search).has("edit")) {
      var filters = new URLSearchParams(location.search); filters.delete("edit");
      a.href = url.pathname + (filters.size ? "?" + filters.toString() : "");
    }
  });
  document.addEventListener("submit", function (e) {
    var form = e.target;
    if (e.defaultPrevented || form.method.toLowerCase() !== "post") return;
    if (new URL(formAction(form)).pathname === "/logout") { clearUI(); uiUser = ""; return; }
    if (!uiUser || !form.closest("main") || form.hasAttribute("data-auto-submit") || form.querySelector('input[type="password"]')) return;
    var fields = Array.from(form.elements).filter(function (el) {
      return el.name && /^(INPUT|SELECT|TEXTAREA)$/.test(el.tagName) && !el.disabled && !/^(hidden|password|file|submit|button)$/.test(el.type);
    }).map(function (el) {
      return { name: el.name, value: el.value, checked: el.checked,
        selected: el.multiple ? Array.from(el.selectedOptions).map(function (o) { return o.value; }) : null };
    });
    var state = readUI();
    state.pending = { path: location.pathname, action: formAction(form), id: form.id, fields: fields, hasFile: !!form.querySelector('input[type="file"]') };
    writeUI(state);
    rememberPage();
  });
  function restoreGridState() {
    if (!rememberedPage) return;
    gridTables.forEach(function (table, i) {
      var st = rememberedPage.tables[i]; if (!st) return;
      var th = table.querySelectorAll("thead th")[st.sort];
      if (th) { th.dataset.sort = st.direction === "asc" ? "desc" : "asc"; th.click(); }
      table.dataset.page = st.page || "1"; applyPage(table);
      dataRows(table).forEach(function (r) { r.classList.toggle("is-selected", !!st.selected && rowKey(r) === st.selected); });
      table.parentElement.scrollLeft = st.x || 0;
    });
    if (!location.hash && !new URLSearchParams(location.search).has("edit")) {
      requestAnimationFrame(function () { window.scrollTo(0, rememberedPage.y || 0); });
    }
  }

  /* 목록 머리행 클릭 정렬 */
  function dataRows(table) {
    return Array.prototype.slice.call(table.tBodies[0] ? table.tBodies[0].rows : []).filter(function (r) {
      return !r.querySelector(".empty") && r.dataset.filtered !== "true";
    });
  }
  var collator = new Intl.Collator("ko", { numeric: true, sensitivity: "base" });
  function compareCells(x, y) {
    var number = /^[+-]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?%?$/;
    if (number.test(x) && number.test(y)) {
      return Number(x.replace(/[,%]/g, "")) - Number(y.replace(/[,%]/g, ""));
    }
    return collator.compare(x, y);
  }
  document.querySelectorAll("table.grid:not(.plain) thead th").forEach(function (th) {
    var table = th.closest("table"), tbody = table.tBodies[0];
    if (!tbody || table.tHead.rows.length !== 1 || th.colSpan !== 1 ||
        th.querySelector("input, button, a, select") || !th.textContent.trim()) return;
    var idx = th.cellIndex;
    if (/^(작업|관리|선택|수정|삭제)$/.test(th.textContent.trim()) ||
        (tbody.rows.length && tbody.rows[0].cells[idx] && tbody.rows[0].cells[idx].classList.contains("lr-bars"))) return;
    th.tabIndex = 0;
    th.title = th.title || "클릭 또는 Enter로 정렬";
    th.addEventListener("keydown", function (event) {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        th.click();
      }
    });
    th.addEventListener("click", function () {
      var asc = th.dataset.sort !== "asc";
      table.querySelectorAll("thead th").forEach(function (o) {
        delete o.dataset.sort;
        o.removeAttribute("aria-sort");
      });
      th.dataset.sort = asc ? "asc" : "desc";
      th.setAttribute("aria-sort", asc ? "ascending" : "descending");
      var rows = dataRows(table).map(function (row) {
        var cell = row.cells[idx];
        var primary = cell && cell.classList.contains("num") && cell.firstChild;
        var value = primary && primary.nodeType === 3 && primary.textContent.trim() ?
          primary.textContent : cell ? cell.textContent : "";
        return { row: row, value: value.trim() };
      });
      rows.sort(function (a, b) {
        return (asc ? 1 : -1) * compareCells(a.value, b.value);
      });
      rows.forEach(function (item) { tbody.appendChild(item.row); });
      table.dataset.page = "1";
      if (!table.closest(".data-table")) applyPage(table);
    });
  });

  /* 목록 쪽 넘김 — 서버는 상한만 걸고 화면이 한 쪽씩 보인다 */
  var PAGE = parseInt(document.body.dataset.gridPageSize || "10", 10) || 10;
  function applyPage(table) {
    if (table.hasAttribute("data-server-page")) return;
    var rows = dataRows(table), total = rows.length;
    var pages = Math.max(1, Math.ceil(total / PAGE));
    var cur = Math.min(Math.max(1, parseInt(table.dataset.page || "1", 10) || 1), pages);
    table.dataset.page = String(cur);
    rows.forEach(function (r, i) { r.hidden = (i < (cur - 1) * PAGE || i >= cur * PAGE); });
    var bar = table.nextElementSibling;
    if (!bar || !bar.classList.contains("pager")) {
      bar = document.createElement("div"); bar.className = "pager";
      table.parentNode.insertBefore(bar, table.nextSibling);
      bar.innerHTML = '<button type="button" class="btn btn-sm" data-pg="first" aria-label="첫 페이지">«</button>' +
        '<button type="button" class="btn btn-sm" data-pg="prev">이전</button>' +
        '<span class="pg-info" aria-live="polite"></span>' +
        '<button type="button" class="btn btn-sm" data-pg="next">다음</button>' +
        '<button type="button" class="btn btn-sm" data-pg="last" aria-label="마지막 페이지">»</button>';
    }
    bar.hidden = total <= PAGE;
    var first = bar.querySelector('[data-pg="first"]'), last = bar.querySelector('[data-pg="last"]');
    if (first && last) {
      first.disabled = cur <= 1;
      last.disabled = cur >= pages;
      first.onclick = function () { table.dataset.page = "1"; applyPage(table); };
      last.onclick = function () { table.dataset.page = String(pages); applyPage(table); };
    }
    bar.querySelector(".pg-info").textContent = total ? (cur + " / " + pages + " 쪽 · " + total + "행") : "";
    bar.querySelector('[data-pg="prev"]').disabled = cur <= 1;
    bar.querySelector('[data-pg="next"]').disabled = cur >= pages;
    bar.querySelector('[data-pg="prev"]').onclick = function () { table.dataset.page = String(cur - 1); applyPage(table); };
    bar.querySelector('[data-pg="next"]').onclick = function () { table.dataset.page = String(cur + 1); applyPage(table); };
  }
  /* 대시보드의 접힌 데이터 표(`details.data-table`)는 쪽 넘김 없이 표 전체 — 차트와 같은 숫자를 한눈에 */
  document.querySelectorAll("table.grid:not(.plain)").forEach(function (t) { if (!t.closest(".data-table")) applyPage(t); });

  restoreGridState();

  // 표 바깥에 이동 버튼을 두어 오른쪽 끝에서도 왼쪽으로 돌아올 수 있다.
  if (window.ResizeObserver) {
    document.querySelectorAll("main .grid-wrap").forEach(function (wrap) {
      var table = wrap.querySelector(":scope > table.grid");
      if (!table) return;
      var nav = document.createElement("div");
      nav.className = "grid-shift";
      nav.hidden = true;
      nav.innerHTML = '<button type="button" aria-label="표 왼쪽으로 이동">←</button>' +
        '<span>가로 이동</span><button type="button" aria-label="표 오른쪽으로 이동">→</button>';
      var left = nav.firstChild, right = nav.lastChild;
      function update() {
        var max = wrap.scrollWidth - wrap.clientWidth;
        nav.hidden = !wrap.clientWidth || max <= 2;
        left.disabled = wrap.scrollLeft <= 1;
        right.disabled = wrap.scrollLeft >= max - 1;
      }
      left.onclick = function () { wrap.scrollLeft -= wrap.clientWidth * 0.75; };
      right.onclick = function () { wrap.scrollLeft += wrap.clientWidth * 0.75; };
      wrap.before(nav);
      wrap.addEventListener("scroll", update, { passive: true });
      var observer = new ResizeObserver(update);
      observer.observe(wrap);
      observer.observe(table);
    });
  }

  // SVG 원본 제목을 그대로 읽어 작은 조각과 0인 값도 키보드로 확인한다.
  document.querySelectorAll("main .viz-panel").forEach(function (panel) {
    var titles = Array.from(panel.querySelectorAll("svg title"));
    if (!titles.length) return;
    var readout = document.createElement("div");
    readout.className = "chart-reader";
    readout.innerHTML = '<button type="button" aria-label="이전 데이터">‹</button>' +
      '<span role="status"></span><button type="button" aria-label="다음 데이터">›</button>';
    var index = -1;
    function show(next) {
      if (index >= 0) titles[index].parentElement.classList.remove("chart-current");
      index = (next + titles.length) % titles.length;
      titles[index].parentElement.classList.add("chart-current");
      readout.querySelector("span").textContent = (index + 1) + " / " + titles.length + "　" + titles[index].textContent;
    }
    titles.forEach(function (title, i) {
      title.parentElement.addEventListener("click", function () { show(i); });
    });
    readout.firstChild.onclick = function () { show(index < 0 ? titles.length - 1 : index - 1); };
    readout.lastChild.onclick = function () { show(index + 1); };
    readout.querySelector("span").textContent = titles.length + "개 값 · 차트나 화살표를 눌러 확인";
    var details = panel.querySelector(":scope > .data-table");
    panel.insertBefore(readout, details);
  });

  // 홈 검색 결과에서 일치한 문자열만 강조하고 원래 링크와 마크업은 유지한다.
  var workQuery = document.querySelector('.work-search input[name="q"]');
  if (workQuery && workQuery.value.trim()) {
    var query = workQuery.value.trim();
    document.querySelectorAll(".todo__main strong, .todo__main .muted").forEach(function (el) {
      if (el.childElementCount) return;
      var value = el.textContent;
      var pos = value.toLowerCase().indexOf(query.toLowerCase());
      if (pos < 0) return;
      var mark = document.createElement("mark");
      mark.textContent = value.slice(pos, pos + query.length);
      el.replaceChildren(value.slice(0, pos), mark, value.slice(pos + query.length));
    });
  }



  /* 홈 수주 진행보드 — 전체 페이지를 흔들지 않고 보드 조각만 30초마다 갱신한다.
     탭이 백그라운드일 때는 요청을 멈추고, 다시 돌아오면 즉시 한 번 확인한다. */
  (function initOrderProgressRefresh() {
    var board = document.querySelector("[data-order-progress]");
    if (!board || !window.fetch || !window.DOMParser) return;
    var seconds = Math.max(10, parseInt(board.getAttribute("data-progress-refresh") || "30", 10) || 30);
    var timer = null, busy = false, live = board.querySelector("[data-progress-live]");
    function clock() {
      try { return new Date().toLocaleTimeString("ko-KR", { hour: "2-digit", minute: "2-digit", second: "2-digit" }); }
      catch (e) { return "방금"; }
    }
    function setLive(text, state) {
      if (!live) return;
      live.textContent = text;
      live.classList.toggle("is-refreshing", state === "refreshing");
      live.classList.toggle("is-error", state === "error");
    }
    function schedule() {
      window.clearTimeout(timer);
      if (document.hidden) return;
      timer = window.setTimeout(function () {
        refresh().then(schedule);
      }, seconds * 1000);
    }
    function refresh() {
      if (busy || document.hidden) return Promise.resolve();
      busy = true;
      setLive("갱신 중…", "refreshing");
      return fetch(window.location.href, {
        credentials: "same-origin",
        cache: "no-store",
        headers: { "Accept": "text/html", "X-Requested-With": "progress-refresh" }
      }).then(function (response) {
        if (response.redirected && new URL(response.url).pathname === "/login") {
          window.location.replace(response.url);
          return "";
        }
        if (!response.ok) throw new Error("HTTP " + response.status);
        return response.text();
      }).then(function (html) {
        var parsed = new DOMParser().parseFromString(html, "text/html");
        var next = parsed.querySelector("[data-order-progress]");
        if (!next) throw new Error("진행보드 응답이 없습니다");
        board.replaceWith(next);
        board = next;
        live = board.querySelector("[data-progress-live]");
        setLive("자동 갱신 " + seconds + "초 · " + clock(), "ok");
      }).catch(function (error) {
        console.warn("수주 진행보드 자동 갱신 실패", error);
        setLive("갱신 실패 · " + seconds + "초 후 재시도", "error");
      }).then(function () { busy = false; });
    }
    setLive("자동 갱신 " + seconds + "초 · " + clock(), "ok");
    document.addEventListener("visibilitychange", function () {
      if (!document.hidden) { refresh().then(schedule); }
      else window.clearTimeout(timer);
    });
    schedule();
  }());

  /* 스캔칸 · 알림 팝업 (G-13 · D-04: 스캐너 = 키보드 입력 + Enter)
     스캔칸(`[data-scan]`)이 있는 화면에서는 **스캔칸이 포커스의 주인**이다:
       · 화면이 열리면 포커스를 잡고, 빈 곳을 눌렀다 놓아도 다시 잡는다. 다른 입력칸·선택칸·버튼을 쓰는 동안에는 빼앗지 않는다.
       · 알림이 떠도 포커스를 「확인」 버튼에 주지 않는다 — 알림이 떠 있는 채로 쏜 바코드의 글자가 스캔칸에 들어가고 Enter 가 그 스캔을 보낸다
         (버려지지 않는다). 첫 글자가 오면 알림은 닫힌다.
       · 알림을 「확인」·바깥 누르기·Esc·(빈 스캔칸에서) Enter 로 닫으면 포커스가 스캔칸으로 돌아온다.
     템플릿이 따로 할 일은 없다. 스캔칸이 없는 화면의 알림은 「확인」 버튼이 포커스를 가진다(Enter 로 닫힌다). */
  var scan = document.querySelector("[data-scan]");
  var layer = document.getElementById("popup-layer");
  var cmdLayer = document.getElementById("cmd-palette");
  function popupOpen() { return (!!layer && !layer.hidden) || (!!cmdLayer && !cmdLayer.hidden); }
  function idle(a) {   /* 포커스가 아무 데도 없거나(본문) 알림 안(「확인」)에 있다 = 사용자가 다른 칸을 쓰고 있지 않다 */
    if (cmdLayer && !cmdLayer.hidden) return false;
    return !a || a === document.body || a === scan || (!!layer && layer.contains(a)) || !/^(INPUT|SELECT|TEXTAREA|BUTTON)$/.test(a.tagName);
  }
  function focusScan() {
    if (scan && document.activeElement !== scan && idle(document.activeElement)) scan.focus();
  }
  if (scan) {
    focusScan();
    document.addEventListener("click", function () { setTimeout(focusScan, 0); });
    window.addEventListener("focus", focusScan);
  }

  /* 현장 스캔 파일럿 — BarcodeDetector가 있는 브라우저에서만 카메라를 연다.
     인식 결과는 기존 검색 폼으로만 넘기며, 저장·재고 변경은 하지 않는다. */
  document.querySelectorAll("[data-camera-open]").forEach(function (open) {
    var form = open.closest("[data-barcode-form]");
    if (!form) return;
    var panel = form.querySelector("[data-camera-panel]");
    var video = form.querySelector("[data-camera-video]");
    var status = form.querySelector("[data-camera-status]");
    var input = form.querySelector("[data-barcode-input]");
    var stream = null;
    var running = false;
    function message(text) { if (status) status.textContent = text; }
    function stop() {
      running = false;
      if (stream) stream.getTracks().forEach(function (track) { track.stop(); });
      stream = null;
      if (video) video.srcObject = null;
      if (panel) panel.hidden = true;
    }
    form.querySelectorAll("[data-camera-close]").forEach(function (close) { close.addEventListener("click", stop); });
    open.addEventListener("click", function () {
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || !window.BarcodeDetector) {
        if (panel) panel.hidden = false;
        message("이 브라우저는 카메라 스캔을 지원하지 않습니다. 상단 입력창에 직접 입력해 주세요.");
        return;
      }
      if (panel) panel.hidden = false;
      message("카메라 권한을 확인하고 있습니다.");
      navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: "environment" } }, audio: false })
        .then(function (got) {
          stream = got;
          video.srcObject = stream;
          return video.play();
        })
        .then(function () {
          var detector = new BarcodeDetector({ formats: ["qr_code", "code_128", "code_39", "ean_13", "ean_8"] });
          running = true;
          message("코드를 화면 안에 맞춰 주세요.");
          function scanFrame() {
            if (!running) return;
            detector.detect(video).then(function (codes) {
              if (codes && codes.length && codes[0].rawValue) {
                input.value = codes[0].rawValue;
                stop();
                if (form.requestSubmit) form.requestSubmit(); else form.submit();
                return;
              }
              window.requestAnimationFrame(scanFrame);
            }).catch(function () { window.requestAnimationFrame(scanFrame); });
          }
          scanFrame();
        })
        .catch(function () { message("카메라를 열 수 없습니다. 권한을 허용하거나 상단 입력창을 사용해 주세요."); stop(); });
    });
  });

  /* 알림 팝업 — 쓰기 결과·입력 검증 실패(422). 다음 스캔을 막지 않는다 */
  function popup(title, body, kind) {
    if (!layer) { console.warn("popup layer 없음:", title, body); return; }
    layer.querySelector(".popup").classList.toggle("warn", kind === "warn");
    document.getElementById("popup-title").textContent = title || "알림";
    var box = document.getElementById("popup-body");
    box.innerHTML = "";
    var p = document.createElement("p");
    p.textContent = body || "";
    box.appendChild(p);
    layer.hidden = false;
    if (scan) { focusScan(); return; }
    var ok = layer.querySelector("[data-popup-close]");
    if (ok) ok.focus();
  }
  function closePopup() {
    if (!layer) return;
    layer.hidden = true;
    focusScan();   /* 방금 누른 「확인」 이 아직 포커스를 쥐고 있어도 스캔칸으로 돌려준다 */
  }
  if (layer) {
    layer.querySelectorAll("[data-popup-close]").forEach(function (b) { b.addEventListener("click", closePopup); });
    layer.addEventListener("click", function (e) { if (e.target === layer) closePopup(); });
    document.addEventListener("keydown", function (e) {
      if (!popupOpen()) return;
      if (e.key === "Escape") { closePopup(); return; }
      if (!scan) return;
      var a = document.activeElement;
      if (e.key === "Enter") {
        /* 스캔칸에 글자가 있으면 그 스캔을 보낸다(브라우저 기본 동작). 스캔칸이 비었거나 포커스가 없으면 알림만 닫는다.
           「확인」 버튼의 Enter 는 클릭이고, 다른 입력칸의 Enter 는 그 폼의 것이다 — 건드리지 않는다 */
        if ((a === scan && scan.value === "") || !a || a === document.body) { e.preventDefault(); closePopup(); }
        return;
      }
      if (e.key && e.key.length === 1 && e.key !== " " && !e.ctrlKey && !e.metaKey && !e.altKey && idle(a)) {
        closePopup();   /* 글자 키 = 다음 스캔의 시작. 알림을 닫고 포커스를 스캔칸에 두면 이 글자가 그대로 들어간다 */
      }
    }, true);
  }
  window.lcomfinePopup = popup;

  function successNotice(message) {
    var notice = document.createElement("div");
    notice.className = "save-notice";
    notice.setAttribute("role", "status");
    notice.setAttribute("aria-live", "polite");
    var text = document.createElement("span"); text.textContent = message;
    var close = document.createElement("button"); close.type = "button"; close.className = "btn btn-sm";
    close.textContent = "닫기"; close.setAttribute("aria-label", "저장 안내 닫기");
    close.addEventListener("click", function () { notice.remove(); });
    notice.append(text, close); document.body.appendChild(notice);
    // 자동으로 사라지지 않아 읽는 시간이 부족한 사용자도 결과를 확인할 수 있다.
  }
  function showFormErrors(flash) {
    var form = pendingForm && pendingForm.path === location.pathname && Array.from(document.querySelectorAll("main form")).find(function (f) {
      return formAction(f) === pendingForm.action && (!pendingForm.id || f.id === pendingForm.id);
    });
    if (!form) return false;
    var used = {};
    pendingForm.fields.forEach(function (field) {
      var inputs = Array.from(form.elements).filter(function (el) { return el.name === field.name && !/^(hidden|password|file|submit|button)$/.test(el.type); });
      var index = used[field.name] || 0; used[field.name] = index + 1;
      var input = inputs[index]; if (!input) return;
      if (input.multiple && field.selected) Array.from(input.options).forEach(function (o) { o.selected = field.selected.indexOf(o.value) >= 0; });
      else if (/^(checkbox|radio)$/.test(input.type)) input.checked = field.checked;
      else input.value = field.value;
    });
    for (var parent = form.parentElement; parent; parent = parent.parentElement) { if (parent.tagName === "DETAILS") parent.open = true; }
    var summary = document.createElement("div"); summary.className = "form-errors"; summary.setAttribute("role", "alert"); summary.tabIndex = -1;
    var title = document.createElement("strong"); title.textContent = flash.message || "입력값을 확인해 주세요"; summary.appendChild(title);
    var hint = document.createElement("p"); hint.textContent = "입력한 내용을 유지했습니다. 아래 항목을 확인해 주세요." + (pendingForm.hasFile ? " 첨부 파일은 다시 선택해 주세요." : ""); summary.appendChild(hint);
    function clean(text) { return (text || "").replace(/\([^)]*\)/g, "").replace(/[\s*]/g, ""); }
    (flash.fields || []).forEach(function (field, i) {
      var label = (field.name || "입력") + ": " + (field.reason || "확인해 주세요");
      var matches = Array.from(form.elements).filter(function (el) {
        if (!el.name || /^(hidden|submit|button)$/.test(el.type)) return false;
        var labels = Array.from(el.labels || []);
        return el.name === field.name || el.dataset.errorName === field.name || labels.some(function (l) {
          var text = l.querySelector("span");
          return clean(text ? text.textContent : l.textContent) === clean(field.name);
        });
      });
      var line = document.createElement("p");
      if (matches.length === 1) {
        var input = matches[0];
        var id = "field-error-" + i;
        var error = document.createElement("span"); error.className = "field-error"; error.id = id; error.textContent = field.reason || "확인해 주세요";
        input.insertAdjacentElement("afterend", error); input.setAttribute("aria-invalid", "true");
        input.setAttribute("aria-describedby", [input.getAttribute("aria-describedby"), id].filter(Boolean).join(" "));
        var jump = document.createElement("button"); jump.type = "button"; jump.className = "field-error-link"; jump.textContent = label;
        jump.addEventListener("click", function () { input.focus(); }); line.appendChild(jump);
        input.addEventListener("input", function () {
          input.removeAttribute("aria-invalid"); error.remove();
          var refs = (input.getAttribute("aria-describedby") || "").split(" ").filter(function (x) { return x !== id; });
          if (refs.length) input.setAttribute("aria-describedby", refs.join(" ")); else input.removeAttribute("aria-describedby");
        }, { once: true });
      } else line.textContent = label;
      summary.appendChild(line);
    });
    form.prepend(summary);
    requestAnimationFrame(function () { if (!scan) summary.focus(); });
    return true;
  }
  /* 성공은 작업을 막지 않는 안내, 입력 오류는 해당 폼에서 수정한다. */
  if (layer && layer.dataset.flash) {
    try {
      var f = JSON.parse(layer.dataset.flash);
      var body = f.message || "";
      if (f.kind === "ok") successNotice(body);
      else if (f.kind !== "warn" || !showFormErrors(f)) {
        if (f.fields && f.fields.length) body += "\n" + f.fields.map(function (x) { return "· " + (x.name || "입력") + ": " + (x.reason || ""); }).join("\n");
        if (body) popup(f.title || "알림", body, f.kind);
      }
    } catch (e) { console.warn("알림 파싱 실패", e); }
  }

  // 서버가 내려준 권한별 링크만 사용하고 브라우저에는 화면 코드만 저장한다.
  var firstBundle = document.querySelector("#side-menu .side__bundle");
  if (firstBundle && document.body.dataset.uiUser) {
    var pinKey = "mes-pins:" + document.body.dataset.uiUser;
    var pins = new Set();
    try {
      var storedPins = JSON.parse(localStorage.getItem(pinKey));
      if (Array.isArray(storedPins)) pins = new Set(storedPins);
    } catch (err) { console.warn("즐겨찾기 읽기 실패", err); }
    var pinned = document.createElement("section");
    pinned.className = "side-pins";
    pinned.innerHTML = '<h2 class="side__bundle-title">즐겨찾기</h2><ul></ul>';
    firstBundle.before(pinned);
    var pinList = pinned.querySelector("ul");
    var links = document.querySelectorAll("#side-menu a[data-screen]");
    function renderPins() {
      pinList.replaceChildren();
      links.forEach(function (link) {
        var active = pins.has(link.dataset.screen);
        var button = link.nextElementSibling;
        button.setAttribute("aria-pressed", String(active));
        button.textContent = active ? "★" : "☆";
        button.title = active ? "즐겨찾기 해제" : "즐겨찾기 추가";
        if (!active) return;
        var copy = link.cloneNode(true);
        copy.removeAttribute("data-screen");
        var item = document.createElement("li");
        item.append(copy);
        pinList.append(item);
      });
      pinned.hidden = !pinList.childElementCount;
    }
    links.forEach(function (link) {
      var button = document.createElement("button");
      button.type = "button";
      button.className = "side-pin";
      button.setAttribute("aria-label", link.textContent.trim() + " 즐겨찾기");
      link.parentElement.classList.add("side-entry");
      link.after(button);
      button.addEventListener("click", function () {
        var code = link.dataset.screen;
        if (pins.has(code)) pins.delete(code);
        else pins.add(code);
        var before = button.getBoundingClientRect().top;
        renderPins();
        side.scrollTop += button.getBoundingClientRect().top - before;
        try { localStorage.setItem(pinKey, JSON.stringify(Array.from(pins))); }
        catch (err) { button.title = "현재 화면에서만 적용됩니다"; }
      });
    });
    renderPins();
  }

  // 좁은 화면에서 선택한 탭을 보이게 하되 본문 스크롤 위치는 유지한다.
  function revealCurrentTab() {
    var tab = document.querySelector('.dash-tabs a[aria-current="page"]');
    if (!tab) return;
    var rail = tab.parentElement;
    var offset = tab.getBoundingClientRect().left - rail.getBoundingClientRect().left;
    if (offset < 0 || offset + tab.offsetWidth > rail.clientWidth) {
      rail.scrollLeft += offset - Math.max(0, (rail.clientWidth - tab.offsetWidth) / 2);
    }
  }
  revealCurrentTab();
  window.addEventListener("resize", revealCurrentTab);

  /* 빠른 화면 이동 (Command Palette · Ctrl+K / ⌘K) — 현재 사용자의 좌측 메뉴(#side-menu)와 상단 주 메뉴에서 항목을 읽어 즉시 검색·이동 */
  if (cmdLayer) {
    var cmdInput = document.getElementById("cmd-input");
    var cmdList = document.getElementById("cmd-list");
    var cmdItems = [];
    var cmdIdx = 0;

    // 화면 정식 명칭 외에 작업자가 사용하는 업무 용어도 검색한다.
    var keywords = {
      "HOME-010": "할일 업무함 대기", "HOME-020": "미확인 읽지않음", "HOME-030": "알림수신 구독",
      "BAS-010": "상품 제품 자재코드", "BAS-020": "고객사 공급처 업체", "BAS-030": "보관장소 로케이션",
      "STD-010": "스펙 규격", "STD-020": "인쇄표준", "STD-030": "인쇄판", "STD-040": "디자인",
      "STD-050": "샘플 견본출력", "STD-060": "예외품목",
      "WO-010": "수주 주문접수", "WO-020": "작업지시서 출력", "WO-030": "작업순서 일정", "WO-040": "진척 진행률",
      "MAT-010": "원료 자재입고", "MAT-020": "자재출고", "MAT-030": "완제품입고", "MAT-040": "수불내역",
      "PRD-010": "생산실적 입력", "PRD-020": "생산인쇄", "PRD-030": "생산실적 조회", "PRD-040": "생산손실 loss",
      "INS-010": "검사실적 입력", "INS-020": "검사인쇄", "INS-030": "검사실적 조회", "INS-040": "검사손실 loss",
      "QC-010": "수입검사", "QC-020": "합격 불합격", "QC-030": "판정내역",
      "INV-010": "로트 잔량 가용재고", "INV-020": "창고이동 이고", "INV-030": "재고조사 차이",
      "SHP-010": "출고요청", "SHP-020": "출고처리", "SHP-030": "출고내역",
      "COL-010": "입금자료 등록", "COL-020": "업로드내역", "COL-030": "고객사연결", "COL-040": "입금조회",
      "COL-050": "외상 매출채권", "COL-060": "연체 aging", "COL-070": "출하대금",
      "TRK-010": "수주진척", "TRK-020": "지연 납품일", "TRK-030": "고객사조회",
      "LOT-010": "로트 원자재부터 출하처", "LOT-020": "로트 제품부터 원자재찾기",
      "PRP-010": "설비가동", "PRP-020": "설비통계", "PRP-030": "완료실적",
      "RPT-080": "종합지표 kpi", "RPT-010": "주문통계", "RPT-020": "생산통계", "RPT-030": "불량통계",
      "RPT-040": "재고통계", "RPT-050": "출고통계", "RPT-060": "입금통계", "RPT-070": "수주진척",
      "MGT-010": "kpi 목표치", "MGT-020": "임계값", "MGT-030": "리스크 대응", "MGT-040": "재무자료등록",
      "DOC-010": "sso 문서함 새창", "DOC-020": "계정연결",
      "SYS-010": "계정관리", "SYS-020": "접근권한", "SYS-030": "코드관리", "SYS-040": "기록 감사"
    };
    function searchKey(value) {
      return value.toLowerCase().replace(/[\s·-]/g, "");
    }

    function collectCmdItems() {
      var list = [];
      var seenHref = {};
      document.querySelectorAll(".topnav a[href]").forEach(function (a) {
        var href = a.getAttribute("href");
        if (!href || seenHref[href]) return;
        seenHref[href] = true;
        list.push({ title: a.textContent.trim(), group: "주요 바로가기", code: "TOP", href: href, external: false });
      });
      document.querySelectorAll("#side-menu .side__menu").forEach(function (m) {
        var mTitle = m.querySelector(".side__menu-title button");
        var gName = mTitle ? mTitle.textContent.replace("›", "").trim() : "메뉴";
        m.querySelectorAll("a[data-screen]").forEach(function (a) {
          var href = a.getAttribute("href");
          var code = a.getAttribute("data-screen") || "";
          var name = a.textContent.replace("(새 창)", "").trim();
          list.push({ title: name, group: gName, code: code, href: href, external: a.hasAttribute("data-external") });
        });
      });
      return list;
    }

    function renderCmdList(q) {
      if (!cmdItems.length) cmdItems = collectCmdItems();
      var terms = (q || "").trim().toLowerCase().split(/\s+/).map(searchKey);
      var filtered = cmdItems.filter(function (it) {
        var key = searchKey(it.group + it.title + it.code + (keywords[it.code] || ""));
        return terms.every(function (term) { return key.includes(term); });
      });
      cmdList.scrollTop = 0;
      cmdList.innerHTML = "";
      if (!filtered.length) {
        var emptyLi = document.createElement("li");
        emptyLi.className = "cmd-empty";
        emptyLi.textContent = "일치하는 화면이 없습니다.";
        cmdList.appendChild(emptyLi);
        return;
      }
      cmdIdx = Math.min(cmdIdx, filtered.length - 1);
      filtered.forEach(function (it, idx) {
        var li = document.createElement("li");
        li.className = "cmd-item" + (idx === cmdIdx ? " is-active" : "");
        li.setAttribute("role", "option");
        li.setAttribute("aria-selected", idx === cmdIdx ? "true" : "false");
        li.innerHTML = '<span class="cmd-item__group">' + it.group + '</span>' +
          '<strong class="cmd-item__title">' + it.title + (it.external ? ' ↗ (새 창)' : '') + '</strong>' +
          (it.code ? '<code class="cmd-item__code">' + it.code + '</code>' : "");
        li.addEventListener("mouseenter", function () {
          cmdIdx = idx;
          updateCmdActive();
        });
        li.addEventListener("click", function () {
          if (it.external) window.open(it.href, "_blank", "noopener");
          else window.location.href = it.href;
          closeCmd();
        });
        cmdList.appendChild(li);
      });
    }

    function updateCmdActive() {
      var rows = cmdList.querySelectorAll(".cmd-item");
      rows.forEach(function (r, i) {
        var active = i === cmdIdx;
        r.classList.toggle("is-active", active);
        r.setAttribute("aria-selected", active ? "true" : "false");
        if (active && r.scrollIntoView) r.scrollIntoView({ block: "nearest" });
      });
    }

    function openCmd() {
      cmdLayer.hidden = false;
      cmdIdx = 0;
      if (cmdInput) {
        cmdInput.value = "";
        renderCmdList("");
        cmdInput.focus();
      }
    }

    function closeCmd() {
      cmdLayer.hidden = true;
      focusScan();
    }

    document.querySelectorAll("[data-cmd-open]").forEach(function (b) { b.addEventListener("click", openCmd); });
    cmdLayer.querySelectorAll("[data-cmd-close]").forEach(function (b) { b.addEventListener("click", closeCmd); });
    cmdLayer.addEventListener("click", function (e) { if (e.target === cmdLayer) closeCmd(); });
    if (cmdInput) {
      cmdInput.addEventListener("input", function () {
        cmdIdx = 0;
        renderCmdList(cmdInput.value);
      });
    }
    document.addEventListener("keydown", function (e) {
      if (document.querySelector("dialog[open]")) return;
      if ((e.metaKey || e.ctrlKey) && (e.key === "k" || e.key === "K")) {
        e.preventDefault();
        if (cmdLayer.hidden) openCmd(); else closeCmd();
        return;
      }
      if (cmdLayer.hidden || e.isComposing || e.keyCode === 229) return;
      if (e.key === "Escape") { e.preventDefault(); closeCmd(); return; }
      var rows = cmdList.querySelectorAll(".cmd-item");
      if (!rows.length) return;
      if (e.key === "ArrowDown") {
        e.preventDefault();
        cmdIdx = (cmdIdx + 1) % rows.length;
        updateCmdActive();
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        cmdIdx = (cmdIdx - 1 + rows.length) % rows.length;
        updateCmdActive();
      } else if (e.key === "Enter") {
        e.preventDefault();
        if (rows[cmdIdx]) rows[cmdIdx].click();
      }
    });
  }

  // 긴 목록도 기존 select를 단일 입력값으로 유지한다.
  function openPicker(select, label) {
    var dialog = document.createElement("dialog");
    dialog.className = "option-picker";
    dialog.setAttribute("aria-label", label + " 선택");
    dialog.innerHTML = '<header><strong></strong><button type="button" class="btn btn-sm">닫기</button></header>' +
      '<input type="search" aria-label="선택 항목 검색" placeholder="이름이나 코드로 검색" autofocus>' +
      '<small role="status"></small><div class="option-results"></div>';
    dialog.querySelector("strong").textContent = label;
    dialog.querySelector("button").onclick = function () { dialog.close(); };
    var input = dialog.querySelector("input");
    var results = dialog.querySelector(".option-results");
    function filterOptions() {
      var terms = input.value.trim().toLowerCase().split(/\s+/);
      results.replaceChildren();
      var count = 0;
      Array.from(select.options).forEach(function (option) {
        if (option.matches(":disabled, [hidden]") || option.closest("optgroup[hidden]")) return;
        var group = option.closest("optgroup");
        var name = (group ? group.label + " · " : "") + option.label;
        if (!terms.every(function (term) { return name.toLowerCase().includes(term); })) return;
        count++;
        if (count > 100) return;
        var choice = document.createElement("button");
        choice.type = "button";
        choice.textContent = name || "선택 해제";
        if (option.selected) choice.setAttribute("aria-current", "true");
        choice.onclick = function () {
          dialog.close();
          if (option.selected || select.disabled || !select.contains(option)) return;
          select.selectedIndex = option.index;
          select.dispatchEvent(new Event("input", { bubbles: true }));
          select.dispatchEvent(new Event("change", { bubbles: true }));
        };
        results.append(choice);
      });
      results.scrollTop = 0;
      dialog.querySelector("small").textContent = count ? count + "건" +
        (count > 100 ? " · 처음 100건 표시, 검색어를 더 입력하세요" : "") : "일치하는 항목이 없습니다";
    }
    input.oninput = filterOptions;
    input.onkeydown = function (event) {
      if (event.isComposing || event.keyCode === 229 || !results.firstChild) return;
      if (event.key === "ArrowDown") results.firstChild.focus();
      if (event.key === "Enter" && results.childElementCount === 1) {
        event.preventDefault();
        results.firstChild.click();
      }
    };
    results.onkeydown = function (event) {
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        var next = event.key === "ArrowDown" ? event.target.nextElementSibling : event.target.previousElementSibling || input;
        if (next) next.focus();
      }
    };
    dialog.onclose = function () { dialog.remove(); };
    document.body.append(dialog);
    filterOptions();
    dialog.showModal();
  }
  document.querySelectorAll("main label.field > select:not([multiple])").forEach(function (select, index) {
    if (select.closest("[data-manual-receipt]")) return;
    var caption = select.parentElement.querySelector(":scope > span");
    if (!caption || select.options.length < 12 || select.disabled || select.hidden || !window.HTMLDialogElement) return;
    var label = caption.textContent.replace(/\*/g, "").trim();
    var button = document.createElement("button");
    button.type = "button";
    button.className = "field-find";
    button.textContent = "목록 검색";
    button.setAttribute("aria-label", label + " 목록 검색");
    button.setAttribute("aria-haspopup", "dialog");
    button.onclick = function () { if (!select.disabled) openPicker(select, label); };
    if (!select.id) select.id = "field-options-" + index;
    select.parentElement.htmlFor = select.id;
    caption.append(button);
  });

  document.querySelectorAll("main textarea[maxlength]:not([readonly],[hidden],[data-kv-editor])").forEach(function (area) {
    var counter = document.createElement("small");
    counter.className = "field-count";
    function count() {
      counter.textContent = area.value.length + " / " + area.maxLength + "자";
      counter.classList.toggle("at-limit", area.value.length >= area.maxLength);
    }
    area.after(counter);
    area.addEventListener("input", count);
    if (area.form) area.form.addEventListener("reset", function () { requestAnimationFrame(count); });
    count();
  });

  // 일보 수량은 사용자가 작성한 값을 덮어쓰지 않고 차이를 알린다.
  function quantityHint(total, part, title, remainder) {
    if (!total || !part) return;
    var hint = document.createElement("small");
    hint.className = "quantity-hint";
    hint.setAttribute("role", "status");
    part.after(hint);
    function update() {
      var a = total.value.trim().replace(/,/g, ""), b = part.value.trim().replace(/,/g, "");
      var diff = Math.round((Number(a) - Number(b)) * 1000) / 1000;
      hint.hidden = !a || !b || !Number.isFinite(diff) || Number(a) < 0 || Number(b) < 0;
      hint.classList.toggle("over", diff < 0);
      hint.textContent = hint.hidden ? "" : diff < 0 ? title + "보다 " + (-diff).toLocaleString("ko-KR") + " 많습니다" :
        remainder + " " + diff.toLocaleString("ko-KR");
    }
    total.form.addEventListener("input", update);
    update();
  }

  /* 현장·실무 사용성 도우미 (Usability Helpers)
     1. 1클릭 전량 입력 (`button[data-fill-qty="120.000"]`) — 자재 불출(MAT-020) 등에서 가용 수량을 한 번에 채운다.
     2. 출하 지시(SHP-010) 제품 LOT 선택 시 수량 칸이 비어 있으면 선택한 LOT의 가용 수량을 자동으로 채운다.
     3. 생산일보(PRD-010) 생산·양품 수량 입력 시 로스 수량(`생산 - 양품`, 0 이상)을 자동 계산한다.
     4. 검사일보(INS-010) 불량유형별 수량 입력 시 불량 합계를 자동으로 채운다.
     5. 검색 필터(`form.filters`)에 시작일·종료일(`date_from`/`date_to` 또는 `due_from`/`due_to`)이 있으면
        「오늘 · 이번 달 · 최근 3개월」 1클릭 기간 선택 단추를 붙여 날짜 입력 수고를 줄인다. */
  document.addEventListener("click", function (e) {
    var fillBtn = e.target.closest ? e.target.closest("[data-fill-qty]") : null;
    if (!fillBtn) return;
    var val = fillBtn.getAttribute("data-fill-qty");
    var form = fillBtn.closest("tr") || fillBtn.closest("form");
    if (!form) return;
    var input = form.querySelector('input[name="qty"]');
    if (input) {
      input.value = val;
      input.dispatchEvent(new Event("input", { bubbles: true }));
      input.focus();
    }
  });

  document.querySelectorAll('select[name="stock_id"]').forEach(function (sel) {
    if (sel.closest('[data-shipment-allocation]')) return;
    sel.addEventListener("change", function () {
      var row = sel.closest(".form-grid") || sel.closest("form");
      if (!row) return;
      var qtyInput = row.querySelector('input[name="qty"]');
      if (!qtyInput || qtyInput.value.trim() !== "") return;
      var opt = sel.options[sel.selectedIndex];
      if (!opt) return;
      var m = opt.text.match(/가용\s*([0-9.,]+)/);
      if (m && m[1]) qtyInput.value = m[1].replace(/,/g, "");
    });
  });

  document.querySelectorAll("form").forEach(function (form) {
    var prod = form.querySelector('input[name="produced_qty"]');
    var good = form.querySelector('input[name="good_qty"]');
    var loss = form.querySelector('input[name="loss_qty"]');
    quantityHint(prod, good, "생산 수량", "예상 로스");
    if (prod && good && loss) {
      var review = form.querySelector("[data-daily-review]");
      function milli(field) {
        var raw = field.value.trim();
        var valid = /^(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{0,3})?|\.\d{1,3})$/.test(raw);
        var value = valid ? Math.round(Number(raw.replace(/,/g, "")) * 1000) : NaN;
        field.setCustomValidity(!raw || value < 1e14 ? "" : "0 이상, 정수 11자리와 소수 3자리 이내로 입력하세요.");
        return value;
      }
      function displayQty(value) { return (value / 1000).toLocaleString("ko-KR"); }
      function syncLoss(event) {
        var p = milli(prod), g = milli(good);
        var complete = Number.isFinite(p) && Number.isFinite(g);
        if (complete && p < g) good.setCustomValidity("양품 수량이 생산 수량보다 많습니다. 두 수량을 확인하세요.");
        if (event && (event.target === prod || event.target === good) && complete && p >= g) {
          loss.value = String((p - g) / 1000);
        }
        var l = milli(loss);
        if (!review) return;
        var note = "생산과 양품을 입력하면 로스가 자동 계산됩니다.";
        var warning = false;
        if (complete && g > p) {
          note = "양품이 생산보다 " + displayQty(g - p) + " 많습니다. 수량을 확인하세요.";
          warning = true;
        } else if (complete) {
          var after = Math.round(Number(review.dataset.before) * 1000) + g;
          var left = Math.round(Number(review.dataset.target) * 1000) - after;
          note = "저장 후 양품 누계 " + displayQty(after) + " · " +
            (left < 0 ? "목표 초과 " + displayQty(-left) : "남은 목표 " + displayQty(left));
          warning = left < 0 || l !== p - g;
          if (l !== p - g) note += " · 계산한 로스는 " + displayQty(p - g) + "입니다. 입력값을 확인하세요.";
        }
        review.classList.toggle("is-warning", warning);
        review.textContent = note;
      }
      [prod, good, loss].forEach(function (field) { field.addEventListener("input", syncLoss); });
      syncLoss();
    }
    var defectTotal = form.querySelector('input[name="defect_qty"]');
    quantityHint(form.querySelector('input[name="inspected_qty"]'), defectTotal, "검사 수량", "검사 − 불량");
    var defectCodes = form.querySelectorAll('input[name="defect_code_qty"]');
    if (defectTotal && (defectCodes.length || form.id === "ins-daily-form")) {
      var reviewBox = form.querySelector("[data-ins-review]");
      var inspected = form.querySelector('input[name="inspected_qty"]');
      function validateInspectionQuantity(field) {
        var raw = field.value.trim();
        var valid = !raw || /^(?:(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:[.][0-9]{0,3})?|[.][0-9]{1,3})$/.test(raw);
        field.setCustomValidity(valid ? "" : "검사·불량 수량은 0 이상, 소수점 세 자리까지 입력하세요.");
      }
      function validateDefects(event) {
        var sum = 0;
        defectCodes.forEach(function (input) {
          var raw = input.value.trim().replace(/,/g, "");
          var valid = !raw || /^(?:[0-9]+(?:[.][0-9]{0,3})?|[.][0-9]{1,3})$/.test(raw);
          input.setCustomValidity(valid ? "" : "0 이상의 수량을 소수점 세 자리까지 입력하세요.");
          if (valid && raw) sum += Math.round(Number(raw) * 1000);
        });
        if (event && event.target.name === "defect_code_qty") defectTotal.value = String(sum / 1000);
        var rawQty = defectTotal.value.trim().replace(/,/g, "");
        var qty = rawQty ? Number(rawQty) : sum / 1000;
        var limit = inspected && inspected.value.trim().replace(/,/g, "");
        var error = "";
        if (sum && qty !== sum / 1000) error = "불량유형 합계 " + (sum / 1000) + "와 불량 수량이 다릅니다.";
        else if (limit && qty > Number(limit)) error = "불량 수량은 검사 수량을 넘을 수 없습니다.";
        if (reviewBox) {
          validateInspectionQuantity(inspected);
          defectCodes.forEach(validateInspectionQuantity);
          validateInspectionQuantity(defectTotal);
          var left = Math.round(Number(reviewBox.dataset.good) * 1000) -
            Math.round(Number(reviewBox.dataset.before) * 1000) - Math.round(Number(limit) * 1000);
          var invalid = [inspected, defectTotal].concat(Array.from(defectCodes)).find(function (field) {
            return field.value && !field.validity.valid;
          });
          var warning = invalid ? invalid.validationMessage : error;
          reviewBox.classList.toggle("is-warning", Boolean(warning || (limit && left < 0)));
          reviewBox.textContent = warning || (!limit ? "검사 수량을 입력하세요." :
            "검사 후 정상 수량 " + (Math.round((Number(limit) - qty) * 1000) / 1000).toLocaleString("ko-KR") +
            (left < 0 ? " · 생산 양품보다 누적 검사가 많습니다. 초과 " : " · 검사 남음 ") +
            (Math.abs(left) / 1000).toLocaleString("ko-KR"));
          if (!error && !defectTotal.validity.valid) return;
        }
        defectTotal.setCustomValidity(error);
      }
      form.addEventListener("input", validateDefects, true);
      form.addEventListener("reset", function () { requestAnimationFrame(function () { validateDefects(); }); });
      validateDefects();
    }
  });

  function fmtDate(d) {
    var y = d.getFullYear();
    var m = String(d.getMonth() + 1).padStart(2, "0");
    var day = String(d.getDate()).padStart(2, "0");
    return y + "-" + m + "-" + day;
  }
  document.querySelectorAll("form.filters").forEach(function (f) {
    if (f.method !== "get") return;
    var fromEl = f.querySelector('input[type="date"][name="date_from"], input[type="date"][name="due_from"], input[type="date"][name="from"]');
    var toEl = f.querySelector('input[type="date"][name="date_to"], input[type="date"][name="due_to"], input[type="date"][name="to"]');
    if (!fromEl || !toEl) return;
    var box = document.createElement("div");
    box.className = "date-presets";
    box.setAttribute("aria-label", "기간 빠른 선택");
    function checkRange() {
      var reversed = fromEl.value && toEl.value && fromEl.value > toEl.value;
      toEl.setCustomValidity(reversed ? "종료일은 시작일과 같거나 늦어야 합니다." : "");
    }
    fromEl.addEventListener("input", checkRange);
    toEl.addEventListener("input", checkRange);
    f.addEventListener("reset", function () { requestAnimationFrame(checkRange); });
    checkRange();
    var presets = [
      { label: "오늘", fn: function () { var t = new Date(); return [fmtDate(t), fmtDate(t)]; } },
      { label: "지난달", fn: function () { var t = new Date(); return [fmtDate(new Date(t.getFullYear(), t.getMonth() - 1, 1)), fmtDate(new Date(t.getFullYear(), t.getMonth(), 0))]; } },
      { label: "이번 달", fn: function () { var t = new Date(); return [fmtDate(new Date(t.getFullYear(), t.getMonth(), 1)), fmtDate(t)]; } },
      { label: "최근 3개월", fn: function () { var t = new Date(); return [fmtDate(new Date(t.getFullYear(), t.getMonth() - 2, 1)), fmtDate(t)]; } }
    ];
    presets.forEach(function (p) {
      var b = document.createElement("button");
      b.type = "button";
      b.className = "btn btn-sm";
      b.textContent = p.label;
      b.addEventListener("click", function () {
        var r = p.fn();
        fromEl.value = r[0];
        toEl.value = r[1];
        checkRange();
        if (f.requestSubmit) f.requestSubmit(); else f.submit();
      });
      box.appendChild(b);
    });
    var toField = toEl.closest(".field");
    if (toField && toField.parentNode === f) {
      f.insertBefore(box, toField.nextSibling);
    }
  });

  /* 작업 변경·새로고침 전에 아직 저장하지 않은 생산 입력을 확인한다. */
  document.querySelectorAll('form[data-unsaved-guard], main form[method="post"]:not([data-auto-submit]):has(textarea, input[type="file"], input[type="password"], .form-grid), #roles-form').forEach(function (form) {
    var dirty = !!form.querySelector(".form-errors");
    function markChanged(event) {
      if (event.target.type !== "search" && event.target.name) dirty = true;
    }
    form.addEventListener("input", markChanged);
    form.addEventListener("change", markChanged);
    form.addEventListener("reset", function () { dirty = false; });
    window.addEventListener("submit", function (e) {
      if (e.target === form && !e.defaultPrevented && !form.target) dirty = false;
    });
    window.addEventListener("beforeunload", function (e) {
      if (dirty) { e.preventDefault(); e.returnValue = ""; }
    });
  });

  document.querySelectorAll("[data-assignee-form]").forEach(function (form) {
    var role = form.querySelector("[data-assignee-role]"), person = form.querySelector("[data-assignee-user]");
    if (!role || !person) return;
    if (form.hasAttribute("data-handover-form")) { person.required = true; person.options[0].textContent = "받을 담당자를 선택하세요"; }
    function filterPeople() {
      Array.from(person.options).forEach(function (opt) {
        var unavailable = !!opt.value && opt.dataset.role !== role.value;
        opt.hidden = unavailable; opt.disabled = unavailable;
        if (unavailable && opt.selected) person.value = "";
      });
    }
    role.addEventListener("change", filterPeople); filterPeople();
  });
  document.querySelectorAll("[data-exception-table]").forEach(function (box) {
    var table = box.querySelector("table"), rows = Array.from(table.tBodies[0].rows);
    box.querySelectorAll("[data-exception-kind]").forEach(function (button) {
      button.addEventListener("click", function () {
        var kind = button.dataset.exceptionKind, count = 0;
        rows.forEach(function (row) {
          var excluded = kind !== "all" && row.dataset.exception !== kind;
          row.dataset.filtered = String(excluded); row.hidden = excluded;
          if (!excluded) count++;
        });
        box.querySelectorAll("[data-exception-kind]").forEach(function (b) { b.setAttribute("aria-pressed", String(b === button)); });
        box.querySelector("[data-exception-count]").textContent = "표시된 행 중 " + count + "행";
        table.dataset.page = "1"; applyPage(table);
      });
    });
  });
  document.querySelectorAll("[data-artwork-zoom]").forEach(function (button) {
    button.addEventListener("click", function () {
      var dialog = document.createElement("dialog"); dialog.className = "artwork-lightbox"; dialog.setAttribute("aria-label", "시안 이미지 확대");
      var close = document.createElement("button"); close.type = "button"; close.className = "btn"; close.textContent = "확대 닫기";
      close.addEventListener("click", function () { dialog.close(); });
      dialog.append(close, button.querySelector("img").cloneNode(true)); document.body.appendChild(dialog);
      dialog.addEventListener("close", function () { dialog.remove(); button.focus(); });
      dialog.showModal(); close.focus();
    });
  });

  /* 항목·값 입력 — `<textarea data-kv-editor>`(한 줄에 항목=값)를 두 칸짜리 줄로 보인다. 서버로 가는 값은 textarea 그대로다. */
  document.querySelectorAll("textarea[data-kv-editor]").forEach(function (area) {
    var box = document.createElement("div"); box.className = "kv-editor";
    var list = document.createElement("div"); box.appendChild(list);
    function sync() {
      area.value = Array.from(list.children).map(function (row) {
        var k = row.querySelector("[data-k]").value.trim(), v = row.querySelector("[data-v]").value.trim();
        return k || v ? k + "=" + v : "";
      }).filter(Boolean).join("\n");
    }
    function add(k, v) {
      var row = document.createElement("div"); row.className = "kv-editor__row";
      function field(tag, attr, label, value) {
        var el = document.createElement(tag); el.setAttribute(attr, ""); el.setAttribute("aria-label", label); el.placeholder = label; el.value = value;
        if (tag === "input" && area.dataset.kvEditor) el.setAttribute("list", area.dataset.kvEditor);   // 전에 쓴 항목 이름 추천
        if (tag === "textarea") el.rows = 1 + Math.min(4, Math.floor(value.length / 60));
        el.addEventListener("input", sync);
        el.addEventListener("keydown", function (e) {
          if (e.key !== "Enter" || e.isComposing) return;
          e.preventDefault();
          if (attr === "data-k") row.querySelector("[data-v]").focus();
          else (row.nextElementSibling || add("", "")).querySelector("[data-k]").focus();
        });
        row.appendChild(el);
      }
      field("input", "data-k", "항목", k); field("textarea", "data-v", "값", v);
      // 항목 이름에는 = 를 쓸 수 없다(값과 나누는 글자)
      row.querySelector("[data-k]").addEventListener("input", function (e) { if (e.target.value.indexOf("=") >= 0) { e.target.value = e.target.value.replace(/=/g, ""); sync(); } });
      var del = document.createElement("button"); del.type = "button"; del.className = "btn btn-sm"; del.textContent = "빼기";
      del.addEventListener("click", function () { row.remove(); sync(); if (!list.children.length) add("", ""); });
      row.appendChild(del); list.appendChild(row); return row;
    }
    area.value.split("\n").filter(function (l) { return l.trim(); }).forEach(function (l) {
      var i = l.indexOf("="); add(i < 0 ? l : l.slice(0, i), i < 0 ? "" : l.slice(i + 1));
    });
    if (!list.children.length) add("", "");
    var more = document.createElement("button"); more.type = "button"; more.className = "btn btn-sm"; more.textContent = "＋ 항목 추가";
    more.addEventListener("click", function () { add("", "").querySelector("[data-k]").focus(); });
    box.appendChild(more); area.hidden = true;
    var label = area.closest("label"); (label || area).insertAdjacentElement("afterend", box);
  });

  /* 이미지 올리기 — `[data-image-drop]` 안의 파일칸: 끌어다 놓기 · 미리보기 · 형식과 크기를 올리기 전에 알린다(서버도 검사한다). */
  document.querySelectorAll("[data-image-drop]").forEach(function (box) {
    var input = box.querySelector('input[type="file"]'), img = box.querySelector("[data-image-preview]"), msg = box.querySelector("[data-image-error]");
    var original = img.getAttribute("src"), max = Number(box.dataset.maxBytes);
    function show(src) { img.hidden = !src; if (src) img.src = src; else img.removeAttribute("src"); }
    function check() {
      var file = input.files[0], error = "";
      if (file && input.accept.split(",").indexOf(file.type) < 0) error = "PNG · JPEG · GIF · WEBP 이미지만 올릴 수 있습니다.";
      else if (file && file.size > max) error = "파일이 너무 큽니다. " + Math.floor(max / 1048576) + "MB 이하로 줄여 주세요.";
      msg.textContent = error; msg.hidden = !error; input.setCustomValidity(error);
      if (!file || error) { show(original); return; }
      var reader = new FileReader();
      reader.onload = function () { if (input.files[0] === file) show(reader.result); };
      reader.readAsDataURL(file);
    }
    input.addEventListener("change", check);
    ["dragover", "dragleave", "drop"].forEach(function (type) {
      box.addEventListener(type, function (e) {
        e.preventDefault();
        box.classList.toggle("is-over", type === "dragover");
        if (type === "drop" && e.dataTransfer.files.length) {
          var one = new DataTransfer(); one.items.add(e.dataTransfer.files[0]); input.files = one.files; check();
        }
      });
    });
  });

  /* 순서 끌어 옮기기 — `<tbody data-seq-list>` 의 줄을 `[data-seq-handle]` 로 끌면 놓은 자리 번호를 `[data-seq-form]` 으로 보낸다. */
  document.querySelectorAll("[data-seq-list]").forEach(function (body) {
    var row = null, start = -1, dropped = false, form = document.querySelector("[data-seq-form]");
    body.addEventListener("mousedown", function (e) {
      var h = e.target.closest("[data-seq-handle]"); if (h) h.closest("tr").draggable = true;
    });
    body.addEventListener("mouseup", function (e) { var tr = e.target.closest("tr"); if (tr) tr.draggable = false; });
    body.addEventListener("dragstart", function (e) {
      var tr = e.target.closest ? e.target.closest("tr") : null; if (!tr || !tr.draggable) return;
      row = tr; start = Array.prototype.indexOf.call(body.children, row); dropped = false;
      e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", ""); row.classList.add("is-dragging");
    });
    body.addEventListener("dragover", function (e) {
      if (!row) return; e.preventDefault();
      var over = e.target.closest("tr"); if (!over || over === row) return;
      var r = over.getBoundingClientRect(); body.insertBefore(row, e.clientY < r.top + r.height / 2 ? over : over.nextSibling);
    });
    body.addEventListener("drop", function (e) { if (row) { e.preventDefault(); dropped = true; } });
    body.addEventListener("dragend", function () {
      if (!row) return;
      var moved = row, now = Array.prototype.indexOf.call(body.children, moved);
      row = null; moved.draggable = false; moved.classList.remove("is-dragging");
      if (now === start) return;
      if (!dropped) { body.removeChild(moved); body.insertBefore(moved, body.children[start] || null); return; }   // 밖에 놓으면 되돌린다
      form.action = moved.dataset.seqUrl; form.elements.position.value = now + 1; form.submit();
    });
  });

  /* 한글 상태에서 찍힌 바코드(예: ㅁ → a)를 두벌식 자판의 영문 글쇠로 되돌린다 */
  var CHO = "r R s e E f a q Q t T d w W c z x v g".split(" "), JUNG = "k o i O j p u P h hk ho hl y n nj np nl b m ml l".split(" ");
  var JONG = ["", "r", "R", "rt", "s", "sw", "sg", "e", "f", "fr", "fa", "fq", "ft", "fx", "fv", "fg", "a", "q", "qt", "t", "T", "d", "w", "c", "z", "x", "v", "g"];
  var JAMO = "r R rt s sw sg e E f fr fa fq ft fx fv fg a q Q qt t T d w W c z x v g".split(" ").concat(JUNG);
  function keys(text) {
    return Array.prototype.map.call(text.normalize("NFC"), function (ch) {
      var c = ch.charCodeAt(0), n = c - 0xAC00;
      if (n >= 0 && n < 11172) return CHO[Math.floor(n / 588)] + JUNG[Math.floor(n % 588 / 28)] + JONG[n % 28];
      return c >= 0x3131 && c <= 0x3163 ? JAMO[c - 0x3131] : ch;
    }).join("");
  }
  // 부자재·소모품·외주가공은 스캔 없이 거래명세서 순서대로 입력한다.
  var itemType = document.querySelector('#item-form select[name="item_type"]');
  if (itemType) {
    var policySelect = itemType.form.elements.inspection;
    function showPolicy() {
      if (!policySelect) return;
      var optional = ["부자재", "소모품"].includes(itemType.value);
      policySelect.closest("label").hidden = !optional;
      policySelect.disabled = !optional;
      if (!optional) policySelect.value = "required";
    }
    itemType.addEventListener("change", showPolicy);
    showPolicy();
  }
  var receiptForm = document.getElementById("receipt-new");
  if (receiptForm) {
    var submitReceipt = receiptForm.querySelector('button[type="submit"], [data-receipt-save]');
    receiptForm.addEventListener("submit", function (event) {
      if (submitReceipt.disabled) event.preventDefault();
      queueMicrotask(function () { if (!event.defaultPrevented) submitReceipt.disabled = true; });
    });
    window.addEventListener("pageshow", function () { submitReceipt.disabled = false; });
  }

  (function manualReceipt() {
    var form = document.querySelector("form[data-manual-receipt]");
    if (!form) return;
    var lines = form.querySelector("[data-manual-lines]");
    var template = lines.firstElementChild.cloneNode(true);
    var header = ["supplier_name", "received_on", "note"];
    // 이전 스캔 화면의 임시 저장 순서를 유지한다.
    var columns = ["item_id", "qty", "supplier_lot_no", "location_id", "unit_price"];
    var key = uiPrefix + "receipt:" + uiUser + ":" + form.elements.receipt_kind.value;
    if (form.elements.outsource_ref) {
      header.push("outsource_ref", "outsource_process");
      columns.push("requested_qty");
    }
    var defaultKey = key + ":location";
    function defaultPlace(row) {
      var select = field(row, "location_id");
      try {
        var id = localStorage.getItem(defaultKey);
        if (id && Array.from(select.options).some(function (o) { return o.value === id; })) select.value = id;
      } catch (error) { console.warn("기본 위치 확인 실패", error); }
    }
    defaultPlace(lines.firstElementChild);
    var status = form.querySelector("[data-draft-status]");
    var total = form.querySelector("[data-manual-total]");
    function field(row, name) { return row.querySelector('[name="' + name + '"]'); }
    function add(values) {
      var row = template.cloneNode(true);
      if (values) columns.forEach(function (name, i) { field(row, name).value = values[i] || ""; });
      if (!values) defaultPlace(row);
      lines.append(row);
      return row;
    }
    function decimal(input) {
      var text = input.value.trim();
      var value = Number(text.replace(/,/g, ""));
      var error = "";
      if (text && (!/^(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d{1,3})?$/.test(text) || value > 99999999999)) {
        error = "숫자를 99,999,999,999 이하, 소수점 셋째 자리까지 입력하세요.";
      } else if (text && input.name !== "unit_price" && !value) error = "수량은 0보다 커야 합니다.";
      input.setCustomValidity(error);
      return text && !error ? value : null;
    }
    function won(value) { return Math.round(value).toLocaleString("ko-KR") + "원"; }
    function refresh() {
      var amount = 0, priced = 0;
      form.elements.supplier_name.setCustomValidity(form.elements.supplier_name.value.trim() ? "" : "업체명을 입력하세요.");
      Array.from(lines.children).forEach(function (row, index) {
        var selected = field(row, "item_id").selectedOptions[0];
        row.querySelector("[data-line-no]").textContent = index + 1;
        row.querySelector("[data-unit-label]").textContent = selected && selected.dataset.unit || "";
        row.querySelector("[data-remove-line]").hidden = lines.children.length === 1;
        var q = decimal(field(row, "qty")), p = decimal(field(row, "unit_price"));
        row.querySelector("[data-policy-label]").textContent = selected && selected.dataset.policy || "";
        var requested = field(row, "requested_qty");
        var ordered = requested && decimal(requested);
        if (ordered && q !== null) {
          var diff = Math.round((ordered - q) * 1000) / 1000;
          row.querySelector("[data-policy-label]").textContent += diff < 0 ? " · 초과 회수 " + (-diff) : " · 미회수 " + diff;
        }
        var ready = q !== null && p !== null;
        if (ready) { amount += q * p; priced++; }
        row.querySelector("[data-line-amount]").textContent = ready ? "예상 금액 " + won(q * p) : "수량과 단가를 입력하면 금액이 표시됩니다.";
      });
      total.textContent = "품목 " + lines.children.length + "줄" + (priced ?
        " · 예상 합계 " + won(amount) + (priced < lines.children.length ? " (금액 계산 " + priced + "줄)" : "") : "");
    }
    function save() {
      refresh();
      var draft = {
        head: header.map(function (name) { return form.elements[name].value; }),
        rows: Array.from(lines.children, function (row) {
          return columns.map(function (name) { return field(row, name).value; });
        })
      };
      try {
        sessionStorage.setItem(key, JSON.stringify(draft));
        status.textContent = "이 탭에 임시 저장됨";
      } catch (error) { status.textContent = "임시 저장을 사용할 수 없습니다."; }
    }
    form.addEventListener("input", save);
    form.addEventListener("change", save);
    form.addEventListener("keydown", function (event) {
      if (event.key !== "Enter" || event.isComposing || event.keyCode === 229 || event.target.tagName !== "INPUT") return;
      event.preventDefault();
      if (!event.target.reportValidity()) return;
      var inputs = Array.from(form.querySelectorAll("input:not([type=hidden]),select,[data-add-line]"));
      var next = inputs[inputs.indexOf(event.target) + 1];
      if (next) next.focus();
    });
    form.addEventListener("click", function (event) {
      var btn = event.target.closest("button[type=button]");
      if (!btn) return;
      var row = btn.closest(".manual-line");
      if (btn.hasAttribute("data-find-item")) {
        openPicker(field(row, "item_id"), "품목");
        return;
      }
      if (btn.hasAttribute("data-default-place")) {
        var select = field(row, "location_id");
        if (!select.reportValidity()) return;
        try {
          localStorage.setItem(defaultKey, select.value);
          status.textContent = "다음 품목부터 기본 위치 적용 · " + select.selectedOptions[0].textContent;
        } catch (error) { status.textContent = "기본 위치를 저장할 수 없습니다."; }
        return;
      }
      if (btn.hasAttribute("data-add-line")) {
        field(add(), "item_id").focus();
      } else if (btn.hasAttribute("data-copy-line")) {
        var copy = add();
        ["item_id", "unit_price", "location_id"].forEach(function (name) {
          field(copy, name).value = field(row, name).value;
        });
        row.after(copy);
        field(copy, "qty").focus();
      } else if (btn.hasAttribute("data-remove-line")) {
        if (lines.children.length === 1 || !window.confirm("이 품목 줄을 삭제할까요?")) return;
        var sibling = row.nextElementSibling || row.previousElementSibling;
        row.remove();
        field(sibling, "item_id").focus();
      } else if (btn.hasAttribute("data-reset-lines")) {
        if (!window.confirm("이 입고 화면의 거래 정보와 입력한 품목을 모두 지울까요?")) return;
        form.reset();
        lines.replaceChildren();
        add();
        refresh();
        try { sessionStorage.removeItem(key); status.textContent = ""; }
        catch (error) { status.textContent = "임시 저장 내용을 지울 수 없습니다."; }
        form.elements.supplier_name.focus();
        return;
      } else return;
      save();
    });
    try {
      var done = document.querySelector("[data-receipt-done]");
      if (done && sessionStorage.getItem(key + ":done") !== done.dataset.receiptDone) {
        sessionStorage.removeItem(key);
        sessionStorage.setItem(key + ":done", done.dataset.receiptDone);
      }
      var draft = JSON.parse(sessionStorage.getItem(key) || "null");
      if (draft && Array.isArray(draft.head) && Array.isArray(draft.rows) && draft.rows.length) {
        header.forEach(function (name, i) { form.elements[name].value = draft.head[i] || ""; });
        lines.replaceChildren();
        draft.rows.forEach(add);
        status.textContent = "등록 전 입력 내용을 불러왔습니다.";
      }
    } catch (error) { status.textContent = "임시 저장 내용을 불러올 수 없습니다."; }
    refresh();
  }());

  /* 바코드 입고(MAT-010) — `form[data-receipt]` 의 줄을 스캔으로 만든다. 저장은 사람이 「입고 등록」을 눌러야 한다.
     찍은 값 = 품목 코드 → 새 줄 · 위치 코드 → 그 줄(과 다음 줄)의 위치 · 그 밖 → 그 줄의 공급사 LOT(비어 있을 때만). */
  (function () {
    var form = document.querySelector("form[data-receipt]"); if (!form) return;
    var bar = document.querySelector("form[data-receipt-scan]"), input = bar.querySelector("[data-scan]"), msg = bar.querySelector("[data-receipt-msg]");
    var body = form.querySelector("[data-receipt-rows]"), tpl = form.querySelector("[data-receipt-template]");
    var kind = form.elements.receipt_kind.value;
    var key = uiPrefix + "receipt:" + uiUser + (kind === "raw" ? "" : ":" + kind), current = null, place = "";
    var head = ["supplier_name", "received_on", "note"], cells = ["item_id", "qty", "supplier_lot_no", "location_id", "unit_price"];
    function field(row, name) { return row.querySelector("[name=" + name + "]"); }
    function say(text, kind) { msg.textContent = text; msg.className = "receipt-msg" + (kind ? " is-" + kind : ""); }
    function pick(row) { current = row; Array.prototype.forEach.call(body.children, function (r) { r.classList.toggle("is-current", r === row); }); }
    var sum = form.querySelector("[data-receipt-sum]");
    function num(v) { v = (v || "").replace(/,/g, "").trim(); return /^\d+(\.\d+)?$/.test(v) ? parseFloat(v) : null; }
    function total() {      // 줄 수 · 단가를 넣은 줄의 수량 × 단가 합계 — 보여 주기만 한다(저장 값은 서버가 다시 계산)
      if (!sum) return;
      var n = body.children.length, priced = 0, amount = 0;
      Array.prototype.forEach.call(body.children, function (r) {
        var q = num(field(r, "qty").value), p = num(field(r, "unit_price").value);
        if (q !== null && p !== null) { priced += 1; amount += q * p; }
      });
      sum.textContent = "품목 " + n + "줄" + (priced ? " · 금액 합계 " + Math.round(amount).toLocaleString("ko-KR") + "원" + (priced < n ? " (단가 입력 " + priced + "줄)" : "") : "");
    }
    function save() {
      total();
      var rows = Array.prototype.map.call(body.children, function (r) { return cells.map(function (c) { return field(r, c).value; }); });
      var draft = { rows: rows, head: head.map(function (n) { return form.elements[n].value; }) };
      try { if (uiUser && rows.length) sessionStorage.setItem(key, JSON.stringify(draft)); else sessionStorage.removeItem(key); }
      catch (e) { console.warn("입고 임시 보관 실패", e); }
    }
    function add(values) {
      var row = tpl.content.firstElementChild.cloneNode(true); body.appendChild(row);
      cells.forEach(function (c, i) { if (values[i]) field(row, c).value = values[i]; });
      pick(row); save(); return row;
    }
    function match(name, code) {
      return Array.prototype.filter.call(tpl.content.querySelectorAll("[name=" + name + "] option[data-code]"), function (o) { return o.dataset.code.toLowerCase() === code.toLowerCase(); });
    }
    function take(raw) {
      var code = raw.trim(), typed = keys(code); if (!code) return;
      var item = match("item_id", code)[0] || match("item_id", typed)[0];
      if (item) {
        var row = add([item.value, "", "", place]);
        say(item.textContent + " — 수량을 적고 Enter 를 누르세요.", "ok"); field(row, "qty").focus(); return;
      }
      var spots = match("location_id", code); if (!spots.length) spots = match("location_id", typed);
      if (spots.length > 1) { say("같은 위치 코드가 여러 창고에 있습니다. 줄에서 직접 골라 주세요: " + code, "bad"); return; }
      if (spots.length) {
        place = spots[0].value; if (current) field(current, "location_id").value = place;
        save(); say("입고 위치를 " + spots[0].textContent + " (으)로 정했습니다.", "ok"); return;
      }
      if (current && !field(current, "supplier_lot_no").value) {
        var lot = /[ㄱ-ㅣ]/.test(code) ? typed.toUpperCase() : code, itemId = field(current, "item_id").value;
        var twice = Array.prototype.some.call(body.children, function (r) { return r !== current && field(r, "item_id").value === itemId && field(r, "supplier_lot_no").value === lot; });
        if (twice) { say("같은 품목 · 같은 공급사 LOT 이 이미 목록에 있습니다: " + lot, "bad"); return; }
        field(current, "supplier_lot_no").value = lot; save();
        if (!field(current, "qty").value) field(current, "qty").focus();
        say("공급사 LOT 으로 넣었습니다: " + lot + " (품목 바코드였다면 등록되지 않은 품목입니다)", "ok"); return;
      }
      say("등록되지 않은 바코드입니다: " + code, "bad");
    }
    function flush() { var v = input.value; input.value = ""; take(v); }
    bar.addEventListener("submit", function (e) { e.preventDefault(); flush(); });
    input.addEventListener("keydown", function (e) { if (e.key === "Enter" && e.isComposing) setTimeout(flush, 0); });   // 한글 조합 중의 Enter
    body.addEventListener("focusin", function (e) { var r = e.target.closest("tr"); if (r) pick(r); });
    body.addEventListener("click", function (e) {
      if (!e.target.closest("[data-receipt-del]")) return;
      e.target.closest("tr").remove(); pick(body.lastElementChild); save(); input.focus();
    });
    form.addEventListener("input", save); form.addEventListener("change", save);
    head.forEach(function (n) {     // 거래 정보 칸은 폼 밖(form= 속성)에 있어 이벤트가 폼으로 올라오지 않는다
      var el = form.elements[n]; if (!el || form.contains(el)) return;
      el.addEventListener("input", save); el.addEventListener("change", save);
      el.addEventListener("keydown", function (e) { if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); input.focus(); } });
    });
    form.addEventListener("keydown", function (e) {     // 스캐너의 Enter 가 저장을 누르지 않게
      if (e.key !== "Enter" || e.target.tagName !== "INPUT") return;
      e.preventDefault();
      if (e.target.name === "qty") {
        var v = e.target.value.trim();
        if (v && !/^[\d,]{1,9}(\.\d{1,3})?$/.test(v)) { e.target.value = ""; save(); take(v); return; }   // 수량칸에 찍힌 바코드
        if (!v) return;
      }
      input.focus();
      if (e.target.name === "qty") say("다음 바코드를 찍으세요. (공급사 LOT · 위치 · 다음 품목)", "");
    });
    form.querySelector("[data-receipt-add]").addEventListener("click", function () { field(add(["", "", "", place]), "item_id").focus(); });
    form.querySelector("[data-receipt-clear]").addEventListener("click", function () {
      if (body.children.length && !window.confirm("찍은 줄을 모두 지울까요?")) return;
      body.textContent = ""; current = null; save(); say("품목 바코드부터 찍어 주세요.", ""); input.focus();
    });
    form.addEventListener("submit", function (e) { if (!body.children.length) { e.preventDefault(); say("입고할 품목을 먼저 찍어 주세요.", "bad"); input.focus(); } });
    try {
      var done = document.querySelector("[data-receipt-done]");      // 막 저장된 입고를 처음 볼 때만 비운다 — 그 화면에서 이어 찍은 줄은 남긴다
      if (done && sessionStorage.getItem(key + ":done") !== done.dataset.receiptDone) { sessionStorage.removeItem(key); sessionStorage.setItem(key + ":done", done.dataset.receiptDone); }
      var draft = JSON.parse(sessionStorage.getItem(key) || "null");
      if (draft) {
        draft.rows.forEach(add); head.forEach(function (n, i) { form.elements[n].value = draft.head[i]; }); save();
        say("저장하지 않은 줄 " + draft.rows.length + "개를 다시 불러왔습니다.", "");
      }
    } catch (e) { console.warn("입고 임시 보관 읽기 실패", e); }
    total();
  }());

  /* 바코드 불출(MAT-020) — LOT 라벨을 찍으면 그 LOT 줄에 가용 수량 전량을 넣고 맨 위로 올린다. 저장은 「불출 등록」 단추로만.
     목록에 없는 값이고 아직 고른 LOT 이 없으면 지시번호로 보고 그 지시를 연다. */
  (function () {
    var form = document.querySelector("form[data-issue]"); if (!form) return;
    var bar = document.querySelector("form[data-issue-scan]"), input = bar.querySelector("[data-scan]"), msg = bar.querySelector("[data-receipt-msg]");
    var body = form.querySelector("[data-issue-rows]"), sum = form.querySelector("[data-issue-sum]"), filter = form.querySelector("[data-issue-filter]");
    function say(text, kind) { msg.textContent = text; msg.className = "receipt-msg" + (kind ? " is-" + kind : ""); }
    function rows() { return Array.prototype.slice.call(form.querySelectorAll("tr[data-lot]")); }
    function qty(r) { return r.querySelector("input[name=qty]:not([type=hidden])"); }
    function chosen() { return rows().filter(function (r) { var q = qty(r); return q && Number(q.value.replace(/,/g, "")) > 0; }); }
    function update() {
      var c = chosen(); rows().forEach(function (r) { r.classList.toggle("is-current", c.indexOf(r) >= 0); });
      sum.textContent = c.length ? "고른 LOT " + c.length + "개" : "고른 LOT 없음";
    }
    function take(raw) {
      var code = raw.trim(); if (!code) return;
      var alt = keys(code).toLowerCase(), want = code.toLowerCase();
      var hit = rows().filter(function (r) { var l = r.dataset.lot.toLowerCase(); return l === want || l === alt; });
      if (!hit.length) {
        if (form.hasAttribute("data-issue-source")) {
          say("선택한 재고와 다른 바코드입니다. LOT와 위치를 확인하세요.", "bad"); return;
        }
        if (!chosen().length) { location.href = bar.action + "?wo=" + encodeURIComponent(/[ㄱ-ㅣ가-힣]/.test(code) ? keys(code).toUpperCase() : code); return; }
        say("이 화면에 없는 LOT 입니다: " + code + " (재고가 없거나 취소된 LOT)", "bad"); return;
      }
      var ok = hit.filter(function (r) { return !!qty(r); });
      if (!ok.length) {
        var st = hit[0].dataset.status;
        if (st === "가용") { say("이 LOT은 불출 가능한 잔량이 없습니다.", "bad"); return; }
        say(hit[0].dataset.lot + " 은(는) " + st + " LOT 이라 불출할 수 없습니다" + (st === "보류" ? " (입고검사 불합격)" : " — 입고검사 합격 뒤 불출합니다"), "bad"); return;
      }
      filter.value = ""; rows().forEach(function (r) { r.hidden = false; });
      ok.forEach(function (r) { body.insertBefore(r, body.firstChild); });
      var q = qty(ok[0]);
      if (ok.length > 1) { q.focus(); say(ok[0].dataset.lot + " 이(가) 여러 위치에 있습니다. 꺼낸 위치의 수량을 적으세요.", ""); update(); return; }
      if (!q.value) q.value = ok[0].dataset.avail;
      q.focus(); q.select(); update();
      say(ok[0].dataset.lot + " — 전량 " + ok[0].dataset.avail + " 을(를) 넣었습니다. 일부만 쓰면 고치고 Enter 를 누르세요.", "ok");
    }
    function flush() { var v = input.value; input.value = ""; take(v); }
    bar.addEventListener("submit", function (e) { e.preventDefault(); flush(); });
    input.addEventListener("keydown", function (e) { if (e.key === "Enter" && e.isComposing) setTimeout(flush, 0); });
    form.addEventListener("input", function (e) { if (e.target !== filter) update(); });
    filter.addEventListener("input", function () {
      var w = filter.value.trim().toLowerCase();
      rows().forEach(function (r) { r.hidden = !!w && r.textContent.toLowerCase().indexOf(w) < 0 && chosen().indexOf(r) < 0; });
    });
    form.addEventListener("keydown", function (e) {
      if (e.key !== "Enter" || e.target.tagName !== "INPUT") return;
      e.preventDefault();
      if (e.target.name === "qty") {
        var v = e.target.value.trim();
        if (v && !/^[\d,]{1,9}(\.\d{1,3})?$/.test(v)) { e.target.value = ""; update(); take(v); return; }   // 수량칸에 찍힌 바코드
      }
      if (e.target !== filter) { input.focus(); say("다음 LOT 을 찍거나 「불출 등록」을 누르세요.", ""); }
    });
    form.addEventListener("submit", function (e) { if (!chosen().length) { e.preventDefault(); say("불출할 LOT 을 먼저 찍어 주세요.", "bad"); input.focus(); } });
    update();
  }());

  /* 바꾸면 바로 조회 — `<input|select data-autosubmit>` 은 값을 바꾸면 그 GET 폼을 제출한다(생산일보 일자 · 설비).
     입력 중인 POST 폼에는 쓰지 않는다. 스크립트가 없으면 <noscript> 단추로 제출한다. */
  document.addEventListener("change", function (e) {
    var el = e.target.closest ? e.target.closest("[data-autosubmit]") : null;
    if (!el || !el.form || (el.form.method || "get").toLowerCase() !== "get" || !el.value) return;
    if (el.form.requestSubmit) el.form.requestSubmit(); else el.form.submit();
  });

  /* 인쇄 단추 — `<button data-print>` */
  document.querySelectorAll("[data-print]").forEach(function (b) { b.addEventListener("click", function () { window.print(); }); });

  /* 첫 입력 포커스 — 스캔칸이 없고 다른 것이 포커스를 갖지 않았을 때 본문의 첫 입력칸 */
  if (!scan && (!document.activeElement || document.activeElement === document.body) && !popupOpen()) {
    var first = document.querySelector("main input:not([type=hidden]):not([disabled]), main select:not([disabled]), main textarea:not([disabled])");
    if (first && !narrow.matches) first.focus({ preventScroll: true });
  }
  /* 현재 권한으로 렌더된 내용만 대상으로 이동한다. 미리보기와 저장은 실행하지 않는다. */
  (function workNavigation() {
    var guide = document.querySelector("[data-work-guide]");
    if (!guide) return;
    var main = guide.closest("main"), tools = guide.querySelector(".work-guide__tools");
    var heading = main.querySelector("header.screen-head");
    var tabs = main.querySelector(":scope > .dash-tabs");
    if (heading && !heading.closest("form")) {
      heading.after(guide);
      if (tabs) guide.after(tabs);
      var lead = heading.querySelector("a.btn-primary");
      if (lead && lead.hash) {
        var id = lead.hash.slice(1);
        var target = document.getElementById(id);
        var panel = target && target.closest("details.panel--form");
        if (panel && !panel.open && lead.pathname === location.pathname &&
            (lead.getAttribute("href").startsWith("#") || new URL(lead.href).searchParams.get("edit") === "new")) {
          panel.classList.add("has-opener");
          if (lead.getAttribute("href").startsWith("#")) {
            lead.setAttribute("aria-controls", id);
            function reflectPanel() { lead.setAttribute("aria-expanded", String(panel.open)); }
            panel.addEventListener("toggle", reflectPanel);
            reflectPanel();
          }
        }
      }
    }
    function alignActiveTabs() {
      document.querySelectorAll("nav.flow, .dash-tabs, .receipt-tabs").forEach(function (bar) {
        var active = bar.querySelector('[aria-current="step"], [aria-current="page"]');
        if (!active || bar.scrollWidth <= bar.clientWidth) return;
        var item = active.getBoundingClientRect(), frame = bar.getBoundingClientRect();
        if (item.right > frame.right || item.left < frame.left) {
          bar.scrollLeft += item.left - frame.left - (bar.clientWidth - item.width) / 2;
        }
      });
    }
    requestAnimationFrame(alignActiveTabs);
    narrow.addEventListener("change", alignActiveTabs);
    var hint = guide.querySelector(":scope > span");
    if (hint) {
      hint.id = "work-hint";
      var helpButton = document.createElement("button");
      helpButton.type = "button";
      helpButton.className = "btn btn-sm work-help";
      helpButton.textContent = "작업 안내";
      helpButton.setAttribute("aria-controls", hint.id);
      helpButton.setAttribute("aria-expanded", "false");
      helpButton.addEventListener("click", function () {
        helpButton.setAttribute("aria-expanded", String(guide.classList.toggle("show-hint")));
      });
      tools.prepend(helpButton);
    }
    function reveal(el) {
      for (var node = el; node && node !== main; node = node.parentElement) {
        if (node.tagName === "DETAILS") node.open = true;
      }
      el.classList.add("work-target");
      if (el.tabIndex < 0) el.tabIndex = -1;
      el.focus({preventScroll: true});
      el.scrollIntoView({block: "center"});
    }
    function button(label, handler) {
      var b = document.createElement("button");
      b.type = "button";
      b.className = "btn btn-sm";
      b.textContent = label;
      b.addEventListener("click", handler);
      tools.appendChild(b);
      return b;
    }
    function available(el) {
      return !el.disabled && !el.closest("[hidden], [inert], dialog, template, .sr-only");
    }
    /* 저장 대상의 식별값을 버튼 옆에도 노출한다. 비밀번호 값은 요약에 넣지 않는다. */
    main.querySelectorAll("#map-form, #user-form, #item-form, #cust-form, #loc-form, #wh-form").forEach(function (form) {
      if (!(form instanceof HTMLFormElement) || form.method !== "post") return;
      var fields = ["user_id", "login_id", "account_id", "user_name", "role_code", "status",
        "customer_code", "customer_name", "item_code", "item_name", "item_type", "unit",
        "warehouse_id", "warehouse_code", "warehouse_name", "location_code", "location_name", "use_yn"]
        .map(function (key) { return form.elements.namedItem(key); })
        .filter(function (field) { return field && field.type && field.type !== "hidden"; });
      var actions = form.querySelector(".actions");
      if (!fields.length || !actions) return;
      var summary = document.createElement("p");
      summary.className = "prd-review";
      summary.setAttribute("role", "status");
      actions.before(summary);
      function review() {
        var parts = fields.map(function (field) {
          if (!field.value.trim()) return "";
          return field.tagName === "SELECT" ? field.selectedOptions[0].textContent.trim() : field.value.trim();
        }).filter(Boolean);
        var password = form.querySelector('input[type=password]:not([required])');
        if (password && password.value) parts.push("비밀번호 초기화 예정");
        summary.hidden = !parts.length;
        summary.textContent = "저장 대상 · " + parts.join(form.id === "map-form" ? " → " : " · ");
        summary.classList.toggle("is-warning", Boolean(password && password.value));
      }
      form.addEventListener("input", review);
      form.addEventListener("change", review);
      review();
    });

    var closing = main.querySelector(".month-close__form");
    if (closing) {
      var closeButton = closing.querySelector("[data-confirm]");
      var promptText = closeButton.dataset.confirm;
      function updateClosingMonth() {
        var month = closing.elements.month.value;
        closeButton.dataset.confirm = month ? promptText.replace("선택한 월", month) : promptText;
      }
      closing.addEventListener("input", updateClosingMonth);
      updateClosingMonth();
    }
    var months = main.querySelector('input[name="ym_from"]');
    if (months && months.form && months.form.elements.ym_to) {
      var endMonth = months.form.elements.ym_to;
      function verifyMonths() {
        endMonth.setCustomValidity(months.value && endMonth.value && months.value > endMonth.value ?
          "끝 월은 시작 월과 같거나 이후여야 합니다." : "");
      }
      months.form.addEventListener("input", verifyMonths);
      verifyMonths();
    }
    var xlsx = main.querySelector('form[action="/doc/account-map"] input[type=file]');
    if (xlsx) xlsx.addEventListener("change", function () {
      var file = xlsx.files[0];
      xlsx.setCustomValidity(file && (!/\.xlsx$/i.test(file.name) || !file.size) ?
        "내용이 있는 .xlsx 파일을 선택하세요." : "");
      if (!xlsx.validity.valid) xlsx.reportValidity();
    });
    var upload = main.querySelector("[data-erp-upload]");
    if (upload) {
      var apply = upload.querySelector('button[value="apply"]');
      if (apply) {
        var original = apply.dataset.confirm;
        function reviewUpload() {
          var file = upload.elements.file.files[0];
          apply.dataset.confirm = file ? file.name + " · " + upload.elements.period_from.value +
            " ~ " + upload.elements.period_to.value + "\n" + original : original;
        }
        upload.addEventListener("change", reviewUpload);
      }
    }
    var search = Array.from(main.querySelectorAll('input[type=search], form[role=search] input:not([type=hidden])')).find(available);
    if (search && search.getBoundingClientRect().top > window.innerHeight * 0.7) button("검색으로", function () { reveal(search); });
    var editor = Array.from(main.querySelectorAll('form[method=post]')).find(function (form) {
      return available(form) && !form.closest("tr") && !form.matches("[data-auto-submit]") &&
        Array.from(form.querySelectorAll('input:not([type=hidden]):not([readonly]), textarea, select')).some(available);
    });
    if (editor && !editor.closest(".has-opener")) button("입력으로", function () {
      var field = Array.from(editor.elements).find(function (el) {
        return el.willValidate && !el.validity.valid && available(el);
      });
      reveal(field || editor.querySelector("fieldset, .field, .form-grid") || editor);
    });
    var sections = Array.from(main.querySelectorAll("h2, details > summary")).filter(function (el) {
      return available(el) && !el.closest("tr, .print-sheet, .sheet, .grid-wrap") &&
        !(el.tagName === "H2" && el.closest("summary"));
    });
    if (sections.length > 1) {
      var picker = document.createElement("select");
      picker.setAttribute("aria-label", "화면 내 이동");
      picker.add(new Option("항목 바로가기", ""));
      sections.forEach(function (el, i) {
        var copy = el.cloneNode(true);
        copy.querySelectorAll("button, small, form, .btn, .sr-only").forEach(function (n) { n.remove(); });
        var text = copy.textContent.trim().replace(/\s+/g, " ");
        if (text) picker.add(new Option(text.slice(0, 56), String(i)));
      });
      picker.addEventListener("change", function () {
        if (!picker.value) return;
        reveal(sections[Number(picker.value)]);
        picker.value = "";
      });
      if (picker.options.length > 2) tools.appendChild(picker);
    }
    var tables = main.querySelectorAll("details[data-table]");
    if (tables.length) {
      var toggle = button("", function () {
        var open = Array.from(tables).some(function (table) { return !table.open; });
        tables.forEach(function (table) { table.open = open; });
        label();
      });
      function label() {
        toggle.textContent = Array.from(tables).every(function (table) { return table.open; }) ? "수치표 접기" : "수치표 펼치기";
      }
      tables.forEach(function (table) { table.addEventListener("toggle", label); });
      label();
    }
    main.querySelectorAll("[data-verdict-lot]").forEach(function (box) {
      var form = box.closest("form");
      function showVerdict() {
        var selected = form.querySelector('input[name="result"]:checked');
        if (!selected) return;
        var pass = selected.value === "합격";
        box.classList.toggle("is-warning", !pass);
        box.textContent = "LOT " + box.dataset.verdictLot + " · " + selected.value +
          (pass ? " → 가용 재고" : " → 보류 재고") + " · 저장 전 LOT와 판정을 확인하세요.";
      }
      form.addEventListener("change", showVerdict);
      showVerdict();
    });
  }());

  /* 접힌 입력란의 오류도 보이게 하고 첫 오류와 해결 방법을 표시한다. */
  var firstProblem;
  document.addEventListener("invalid", function (e) {
    var field = e.target;
    if (!field.closest("main") || field.disabled) return;
    for (var node = field.parentElement; node; node = node.parentElement) {
      if (node.tagName === "DETAILS") node.open = true;
    }
    if (firstProblem || !field.form) return;
    firstProblem = field;
    setTimeout(function () { firstProblem = null; }, 0);
    var problem = field.form.querySelector(".work-problem");
    if (!problem) {
      problem = document.createElement("p");
      problem.className = "work-problem";
      problem.setAttribute("role", "alert");
      field.form.prepend(problem);
    }
    var title = field.dataset.errorName || field.getAttribute("aria-label");
    var label = field.labels && field.labels[0];
    if (!title && label) {
      var copy = label.cloneNode(true);
      copy.querySelectorAll("input, select, textarea, small, button").forEach(function (el) { el.remove(); });
      title = copy.textContent.trim().replace(/\s+/g, " ").slice(0, 48);
    }
    problem.textContent = (title || "입력값 확인") + " · " + field.validationMessage;
    field.form.addEventListener("input", function () { problem.remove(); }, {once:true});
  }, true);

  /* 같은 저장 요청이 연속으로 전송되지 않게 한다. 제출 단추의 name/value는 유지한다. */
  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (event.defaultPrevented || form.method !== "post" || !form.closest("main") ||
        form.target || form.hasAttribute("data-auto-submit") || (event.submitter && event.submitter.formTarget)) return;
    if (form.hasAttribute("data-saving")) { event.preventDefault(); return; }
    form.setAttribute("data-saving", "");
    function unlock() { form.removeAttribute("data-saving"); }
    setTimeout(unlock, 3500);
  });
  window.addEventListener("pageshow", function () {
    document.querySelectorAll("form[data-saving]").forEach(function (form) { form.removeAttribute("data-saving"); });
  });
  });
})();

// 최초 전경 렌더링만 집계한다. 업무 데이터와 세션 쿠키는 전송하지 않는다.
document.addEventListener("DOMContentLoaded", () => {
  const ticket = document.body.dataset.pageTicket;
  if (!ticket || document.hidden) return;
  requestAnimationFrame(() => requestAnimationFrame(() => {
    if (document.hidden) return;
    fetch("/internal/page-ready", {
      method: "POST", credentials: "omit", referrerPolicy: "origin",
      headers: {"X-Page-Ticket": ticket, "X-Ready-Ms": String(Math.round(performance.now())),
                "X-Narrow": innerWidth < 768 ? "1" : "0"}
    }).catch(() => {});
  }));
});

document.addEventListener("DOMContentLoaded", () => {
  const toggle = document.querySelector("[data-lm-auto]");
  if (!toggle) return;
  const status = document.querySelector("[data-lm-status]");
  let busy = false;
  setInterval(async () => {
    if (busy || document.hidden || !toggle.checked) return;
    const body = document.querySelector("[data-lm-body]");
    if (body.contains(document.activeElement) && document.activeElement.matches("a")) return;
    busy = true;
    try {
      const response = await fetch(location.href, {
        cache: "no-store", headers: {"X-Requested-With":"map-refresh", Accept:"text/html"}
      });
      if (response.redirected || response.status === 403 || response.status === 401) {
        location.reload();
        return;
      }
      if (!response.ok) throw Error();
      const doc = new DOMParser().parseFromString(await response.text(), "text/html");
      const next = doc.querySelector("[data-lm-body]");
      if (!next?.querySelector("time")) throw Error();
      if (!toggle.checked || document.hidden || (body.contains(document.activeElement) && document.activeElement.matches("a"))) return;
      const focused = document.activeElement.closest("[data-order]")?.dataset.order;
      for (const section of body.querySelectorAll("details:not([data-order])")) {
        const selector = section.classList.contains("lm-diagram") ? ".lm-diagram" : ".lm-panel details:not([data-order])";
        const corresponding = next.querySelector(selector);
        if (corresponding) corresponding.open = section.open;
      }
      const open = new Set(Array.from(body.querySelectorAll("[open][data-order]"), el => el.dataset.order));
      next.querySelectorAll("[data-order]").forEach(el => {el.open = open.has(el.dataset.order);});
      body.replaceWith(next);
      if (focused) next.querySelector('[data-order="' + CSS.escape(focused) + '"] summary')?.focus({preventScroll:true});
      status.textContent = "";
    } catch {
      status.textContent = "갱신 실패 · 마지막 조회 시각을 확인하세요.";
    } finally {
      busy = false;
    }
  }, 60000);
});
