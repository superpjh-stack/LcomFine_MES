/* Keep same-location splits valid; ordinary moves need a different destination. */
document.addEventListener('DOMContentLoaded', function () {
  document.querySelectorAll('[data-move-create]').forEach(function (form) {
    var destination = form.elements.to_location_id;
    var qty = form.elements.qty;
    var balance = document.createElement('small');
    balance.className = 'quantity-hint';
    balance.setAttribute('role', 'status');
    qty.after(balance);
    function previewBalance() {
      var remaining = Math.round((Number(qty.max) - qty.valueAsNumber) * 1000) / 1000;
      balance.hidden = !qty.max || !Number.isFinite(remaining) || qty.valueAsNumber <= 0;
      balance.classList.toggle('over', remaining < 0);
      balance.textContent = balance.hidden ? '' : remaining < 0 ?
        '가용 수량보다 ' + (-remaining).toLocaleString('ko-KR') + ' 많습니다' :
        '원래 LOT에 남는 가용 수량 ' + remaining.toLocaleString('ko-KR');
    }
    qty.addEventListener('input', previewBalance);
    previewBalance();
    function validate() {
      var mode = form.querySelector('input[name="split"]:checked');
      destination.setCustomValidity(mode && mode.value === '0' && destination.value === form.dataset.sourceLocation
        ? '일반 이동은 다른 도착 위치를 선택하세요. 같은 위치에서 나누려면 분할 이동을 선택하세요.' : '');
      form.querySelector('button[type="submit"], .incoming-save button').textContent = mode && mode.value === '1' ? '분할 이동 등록' : '이동 등록';
    }
    form.addEventListener('change', validate);
    validate();
  });
});
