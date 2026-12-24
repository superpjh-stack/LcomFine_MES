document.addEventListener('DOMContentLoaded', function () {
  document.querySelectorAll('[data-shipment-allocation]').forEach(function (form) {
    var rows = Array.from(form.querySelectorAll('[data-allocation-row]'));
    if (!rows.length) {
      // 가용 재고가 없을 때는 폼 안에서 Enter를 눌러도 빈 지시를 등록하지 않는다.
      form.addEventListener('submit', function (event) { event.preventDefault(); });
      return;
    }
    var editing = form.dataset.editing === 'true';
    function update() {
      var counts = {}, total = 0, count = 0;
      rows.forEach(function (row) { var id = row.querySelector('select').value; if (id) counts[id] = (counts[id] || 0) + 1; });
      rows.forEach(function (row) {
        var select = row.querySelector('select'), qty = row.querySelector('input[name="qty"]'), option = select.selectedOptions[0];
        select.setCustomValidity(''); qty.setCustomValidity(''); qty.required = !!select.value;
        var msg = '';
        if (select.value) {
          count++;
          var available = Number(option.dataset.available);
          qty.max = Math.max(0, available);
          row.querySelector('[data-line-available]').textContent = option.dataset.location + ' · ' + available.toLocaleString('ko-KR', {maximumFractionDigits:3});
          if (counts[select.value] > 1) { msg = '같은 LOT·위치가 중복되었습니다. 한 줄로 합쳐 주세요.'; select.setCustomValidity(msg); }
          else if (option.dataset.status !== '가용') { msg = '재고 상태가 ' + option.dataset.status + '입니다. 가용 재고를 선택하세요.'; select.setCustomValidity(msg); }
          else if (qty.validity.rangeOverflow) msg = '할당 가능 수량을 초과했습니다.';
          else if (qty.value && !qty.validity.valid) msg = '0보다 큰 수량을 소수 셋째 자리까지 입력하세요.';
          if (qty.value && qty.validity.valid) total += Math.round(Number(qty.value) * 1000);
        } else {
          qty.removeAttribute('max');
          row.querySelector('[data-line-available]').textContent = 'LOT를 선택하세요';
          if (qty.value) { msg = '수량에 해당하는 LOT를 선택하세요.'; select.setCustomValidity(msg); }
        }
        row.querySelector('[data-line-error]').textContent = msg;
      });
      if (!editing && !count) rows[0].querySelector('select').setCustomValidity('LOT를 한 줄 이상 선택하세요.');
      form.querySelector('[data-line-count]').textContent = count;
      form.querySelector('[data-allocation-total]').textContent = (total / 1000).toLocaleString('ko-KR', {maximumFractionDigits:3});
    }
    form.addEventListener('input', update);
    form.addEventListener('change', update);
    form.addEventListener('click', function (e) {
      var button = e.target.closest('[data-clear-line]'); if (!button) return;
      var row = button.closest('[data-allocation-row]'); row.querySelector('select').value = ''; row.querySelector('input').value = '';
      form.dispatchEvent(new Event('change', {bubbles:true}));
    });
    form.addEventListener('submit', function (e) {
      update();
      if (!form.checkValidity()) { e.preventDefault(); form.reportValidity(); return; }
      if (editing && rows.every(function (r) { return !r.querySelector('select').value && !r.querySelector('input').value; }) &&
          !window.confirm('모든 할당을 해제하고 이 출하 지시를 취소할까요?')) e.preventDefault();
    });
    update();
    // Common form recovery can restore rejected input after initial page setup.
    requestAnimationFrame(update);
  });
});
