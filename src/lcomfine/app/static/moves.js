/* Keep same-location splits valid; ordinary moves need a different destination. */
document.addEventListener('DOMContentLoaded', function () {
  document.querySelectorAll('[data-move-create]').forEach(function (form) {
    var destination = form.elements.to_location_id;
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
