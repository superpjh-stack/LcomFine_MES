window.addEventListener('pageshow', function () {
  const progress = document.querySelector('[data-pick-progress]');
  if (!progress) return;
  const checks = Array.from(document.querySelectorAll('[data-pick-line]'));
  function updateProgress() {
    const count = checks.filter(check => check.checked).length;
    progress.textContent = count + ' / ' + checks.length + '행 확인';
    progress.classList.toggle('chip--ok', count === checks.length);
  }
  checks.forEach(check => { check.onchange = updateProgress; });
  updateProgress();
});

document.addEventListener('DOMContentLoaded', function () {
  document.querySelectorAll('[data-shipment-adjustment]').forEach(function (form) {
    var kind = form.elements.kind, qty = form.elements.qty, lot = form.elements.lot_no;
    function update() {
      const limit = lot.selectedOptions[0].dataset.limit;
      qty.max = kind.value === '반품' ? limit : '99999999999.999';
      qty.min = kind.value === '반품' ? '0.001' : '-99999999999.999';
      qty.setCustomValidity(qty.value !== '' && Number(qty.value) === 0 ? '0이 아닌 기록 수량을 입력하세요.' :
        kind.value === '반품' && Number(qty.value) > Number(limit) ? '반품 가능 수량은 ' + limit + '입니다.' : '');
      form.querySelector('[data-adjust-hint]').textContent = kind.value === '반품'
        ? Number(limit) === 0 ? '선택한 대상은 더 반품할 수 없습니다.' : '반품 가능 ' + limit + ' 이내에서 양수로 입력하세요. 감소로 기록됩니다.'
        : '정정은 증가 수량을 양수(+), 감소 수량을 음수(−)로 입력하세요. 재고는 변경되지 않습니다.';
    }
    lot.addEventListener('change', update); kind.addEventListener('change', update); qty.addEventListener('input', update);
    form.addEventListener('submit', function (event) { update(); if (!form.checkValidity()) { event.preventDefault(); form.reportValidity(); } });
    update();
  });
});
