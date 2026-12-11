document.addEventListener('DOMContentLoaded', function () {
  document.querySelectorAll('[data-shipment-adjustment]').forEach(function (form) {
    var kind = form.elements.kind, qty = form.elements.qty;
    function update() {
      qty.min = kind.value === '반품' ? '0.001' : '-99999999999.999';
      qty.setCustomValidity(qty.value !== '' && Number(qty.value) === 0 ? '0이 아닌 기록 수량을 입력하세요.' : '');
      form.querySelector('[data-adjust-hint]').textContent = kind.value === '반품'
        ? '반품할 수량을 양수로 입력하세요. 감소로 기록하며, 기존 반품을 포함한 한도는 저장 시 확인합니다.'
        : '정정은 증가 수량을 양수(+), 감소 수량을 음수(−)로 입력하세요. 재고는 변경되지 않습니다.';
    }
    kind.addEventListener('change', update); qty.addEventListener('input', update);
    form.addEventListener('submit', function (event) { update(); if (!form.checkValidity()) { event.preventDefault(); form.reportValidity(); } });
    update();
  });
});
