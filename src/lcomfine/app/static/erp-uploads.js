document.addEventListener('DOMContentLoaded', function () {
  var form = document.querySelector('[data-erp-upload]'); if (!form) return;
  var file = form.elements.file, from = form.elements.period_from, to = form.elements.period_to;
  function validate() {
    to.setCustomValidity(from.value && to.value && from.value > to.value ? '기준 기간 끝은 시작일과 같거나 이후여야 합니다.' : '');
    var chosen = file.files[0], message = '';
    if (chosen && !/\.xlsx$/i.test(chosen.name)) message = '.xlsx 파일을 선택하세요.';
    else if (chosen && chosen.size > Number(form.dataset.maxBytes)) message = '허용 파일 크기를 초과했습니다.';
    else if (chosen && chosen.size === 0) message = '빈 파일입니다. 데이터가 있는 파일을 선택하세요.';
    file.setCustomValidity(message);
    document.getElementById('erp-file-status').textContent = message || (chosen ? '선택한 파일: ' + chosen.name + ' · ' + (chosen.size / 1024 / 1024).toFixed(2) + 'MB' : '선택한 파일이 없습니다.');
  }
  form.addEventListener('change', validate); form.addEventListener('input', validate);
  form.addEventListener('submit', function (event) { validate(); if (!form.checkValidity()) { event.preventDefault(); form.reportValidity(); } });
  validate();
});
