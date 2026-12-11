document.addEventListener('DOMContentLoaded', function () {
  document.querySelectorAll('[data-target-form]').forEach(function (form) {
    var low=form.elements.range_min, high=form.elements.range_max;
    function validate() {
      var paired=Boolean(low.value) === Boolean(high.value);
      var message=!paired ? '정상 하한과 상한을 함께 입력하거나 모두 비워 주세요.' : (low.value && Number(low.value)>Number(high.value) ? '정상 하한은 상한 이하여야 합니다.' : '');
      low.setCustomValidity(message); high.setCustomValidity(message);
      if (form.elements.period_to) {
        var from=form.elements.period_from,to=form.elements.period_to;
        to.setCustomValidity(from.value && to.value && from.value>to.value ? '종료일은 시작일과 같거나 이후여야 합니다.' : '');
        var scope=form.elements.scope_kind,key=form.elements.scope_key, company=scope.value==='company';
        key.disabled=company; key.required=!company; key.placeholder=company ? '전사는 입력하지 않음' : '선택한 범위의 값 입력';
        form.querySelector('[data-scope-help]').textContent=company ? '전사 전체에 적용합니다. 범위 값은 입력·전송하지 않습니다.' : '선택한 적용 범위에 해당하는 값을 입력하세요. 기존 목표와 동일한 대상이면 같은 범위 값을 사용하세요.';
        var option=form.elements.metric_key.selectedOptions[0];
        form.querySelector('[data-metric-help]').textContent=option && option.value ? '단위: '+(option.dataset.unit || '미등록')+' · '+option.dataset.direction+(option.dataset.direction==='범위 내 정상' ? ' · 정상 하한·상한을 함께 설정해 주세요.' : '') : '지표를 선택하면 단위와 목표 방향을 확인할 수 있습니다.';
      }
    }
    form.addEventListener('input',validate);form.addEventListener('change',validate);
    form.addEventListener('submit',function(e){validate();if(!form.checkValidity()){e.preventDefault();form.reportValidity();}});
    validate();
  });
});
