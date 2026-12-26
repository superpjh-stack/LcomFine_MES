document.addEventListener('DOMContentLoaded', function () {
  document.querySelectorAll('.system-users input[type=password]').forEach(function(input){input.autocomplete='new-password';});
  var form=document.getElementById('roles-form');if(!form)return;
  var inputs=Array.from(form.querySelectorAll('input[name],select[name]')),original=new Map(inputs.map(function(e){return [e,e.value];}));
  var query=document.querySelector('[data-permission-query]'),only=document.querySelector('[data-permission-changed]'),rows=Array.from(form.querySelectorAll('[data-permission-row]'));
  function update(){
    var changed=inputs.filter(function(e){return e.value!==original.get(e);});
    inputs.forEach(function(e){e.classList.toggle('system-changed',e.value!==original.get(e));});
    var count=0,term=query.value.trim().toLocaleLowerCase();
    rows.forEach(function(row){var modified=Array.from(row.querySelectorAll('select')).some(function(e){return e.value!==original.get(e);});var shown=(!term||row.querySelector('th').textContent.toLocaleLowerCase().includes(term))&&(!only.checked||modified);row.hidden=!shown;if(shown)count++;});
    document.querySelector('[data-permission-count]').textContent='표시 화면 '+count+'개 / 전체 '+rows.length+'개';
    document.querySelector('[data-permission-pending]').textContent=changed.length?'저장하지 않은 변경 '+changed.length+'개 · 역할 이름과 권한 설정 포함':'아직 변경한 항목이 없습니다.';
  }
  form.addEventListener('input',update);form.addEventListener('change',update);query.addEventListener('input',update);only.addEventListener('change',update);
  document.querySelector('[data-permission-reset]').addEventListener('click',function(){query.value='';only.checked=false;update();});update();
});

document.querySelectorAll(".personal-access select[name=personal]").forEach(function (field) {
  field.addEventListener("change", function () {
    field.closest("tr").querySelector("[data-effective]").textContent =
      field.selectedIndex ? field.selectedOptions[0].textContent : field.dataset.base;
  });
});
