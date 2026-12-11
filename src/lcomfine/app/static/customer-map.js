document.addEventListener('DOMContentLoaded', function () {
  var form = document.getElementById('map-form'); if (!form) return;
  var select = form.querySelector('[name=customer_id]'); if (!select) return;
  var query = form.querySelector('[data-customer-query]');
  var choices = Array.from(select.options).filter(function (o) { return o.value; }).map(function (o) { return { value:o.value, text:o.textContent }; });
  var selected = select.value;
  form.querySelector('[data-customer-search]').hidden = false;
  function showSelection() {
    var choice = choices.find(function (o) { return o.value === selected; });
    form.querySelector('[data-map-target]').textContent = choice ? choice.text : 'MES 거래처를 선택하세요';
  }
  function filter() {
    var term = query.value.trim().toLocaleLowerCase();
    var matches = choices.filter(function (o) { return o.text.toLocaleLowerCase().includes(term); });
    select.replaceChildren(new Option('MES 거래처 선택', ''));
    choices.filter(function (o) { return o.value === selected || matches.includes(o); }).forEach(function (o) { select.add(new Option(o.text, o.value)); });
    select.value = selected;
    form.querySelector('[data-customer-count]').textContent = '검색 결과 ' + matches.length + '개' + (selected && !matches.some(function (o) { return o.value === selected; }) ? ' · 현재 선택한 거래처는 유지됩니다.' : '') + (matches.length ? '' : ' · 검색어를 바꿔 주세요.');
  }
  select.addEventListener('change', function () { selected = select.value; showSelection(); filter(); });
  query.addEventListener('input', filter);
  query.addEventListener('keydown', function (event) { if (event.key === 'Enter') event.preventDefault(); });
  var code = form.querySelector('[name=erp_code]');
  if (code) code.addEventListener('input', function () { form.querySelector('[data-map-code]').textContent = code.value || '입력 필요'; });
  showSelection(); filter();
});
