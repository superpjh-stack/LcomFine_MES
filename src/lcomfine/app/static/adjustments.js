document.addEventListener('DOMContentLoaded', function () {
  document.querySelectorAll('[data-adjustment-form]').forEach(function (form) {
    var input = form.elements.actual_qty;
    var output = form.querySelector('[data-adjustment-diff]');
    var book = Math.round(Number(form.dataset.bookQty) * 1000);
    function update() {
      if (input.value === '') { output.textContent = '수량을 입력하세요'; return; }
      if (input.validity.rangeUnderflow) { output.textContent = '출하 할당량 이상으로 입력하세요'; return; }
      if (!input.validity.valid) { output.textContent = '수량을 확인해 주세요'; return; }
      var difference = (Math.round(Number(input.value) * 1000) - book) / 1000;
      output.textContent = difference === 0 ? '차이 없음 0' : (difference > 0 ? '증가 +' : '감소 ') + difference.toLocaleString('ko-KR', { maximumFractionDigits: 3 });
    }
    input.addEventListener('input', update);
    input.addEventListener('change', update);
    update();
  });
});
