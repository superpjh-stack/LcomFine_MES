document.addEventListener('DOMContentLoaded', function () {
  var root = document.querySelector('.customer-overview'); if (!root) return;
  var select = root.querySelector('[name=customer]'), query = root.querySelector('[data-customer-query]');
  var choices = Array.from(select.options).filter(function (o) { return o.value; }).map(function (o) { return {value:o.value, text:o.textContent}; });
  var selected = select.value;
  root.querySelector('[data-customer-search]').hidden = false;
  function filter() {
    var term = query.value.trim().toLocaleLowerCase();
    var matches = choices.filter(function (o) { return o.text.toLocaleLowerCase().includes(term); });
    select.replaceChildren(new Option('거래처를 선택하세요', ''));
    choices.filter(function (o) { return o.value === selected || matches.includes(o); }).forEach(function (o) { select.add(new Option(o.text, o.value)); });
    select.value = selected;
    root.querySelector('[data-customer-count]').textContent = '검색 결과 ' + matches.length + '개' + (selected && !matches.some(function (o) { return o.value === selected; }) ? ' · 현재 선택한 거래처는 유지됩니다.' : '') + (matches.length ? '' : ' · 검색어를 바꿔 주세요.');
  }
  select.addEventListener('change', function () { selected=select.value; filter(); });
  query.addEventListener('input', filter);
  query.addEventListener('keydown', function (e) { if (e.key === 'Enter') e.preventDefault(); });
  filter();
});
