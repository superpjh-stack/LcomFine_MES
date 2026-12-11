document.addEventListener('DOMContentLoaded', function () {
  var form = document.querySelector('[data-backward-trace]'); if (!form) return;
  var shipment = form.elements.shipment_no, lot = form.elements.product_lot_no;
  function validate() {
    var hasShipment = Boolean(shipment.value.trim()), hasLot = Boolean(lot.value.trim());
    var error = hasShipment && hasLot ? '출하 번호와 제품 LOT 번호 중 하나만 입력하세요.' : (!hasShipment && !hasLot ? '조회할 출하 번호 또는 제품 LOT 번호를 입력하세요.' : '');
    shipment.setCustomValidity(error); lot.setCustomValidity(error);
    document.getElementById('backward-input-status').textContent = error || (hasShipment ? '출하 번호 기준으로 원자재를 추적합니다.' : '제품 LOT 기준으로 원자재를 추적합니다.');
  }
  form.addEventListener('input', validate);
  form.addEventListener('change', validate);
  form.addEventListener('submit', function (event) { validate(); if (!form.checkValidity()) { event.preventDefault(); form.reportValidity(); } });
  validate();
});
