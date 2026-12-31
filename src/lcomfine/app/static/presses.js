(()=>{
  const panel=document.querySelector('#press-form'), toggle=document.querySelector('#press-toggle');
  let paused=false;
  function refresh(){
    const stopped=paused || document.querySelector('details.panel[open]');
    document.querySelector('#press-refresh').textContent=stopped?'갱신 일시 중지':'30초마다 갱신';
    toggle.textContent=paused?'자동 갱신 켜기':'갱신 중지';
    return stopped;
  }
  toggle.onclick=()=>{paused=!paused;refresh()};
  document.querySelectorAll('details.panel').forEach(d=>d.addEventListener('toggle',refresh));
  panel?.querySelectorAll('[data-add]').forEach(b=>b.onclick=()=>{
    const clone=b.previousElementSibling.cloneNode(true);
    clone.querySelectorAll('input').forEach(i=>i.value='');
    b.before(clone);
  });
  setInterval(()=>{if(!document.hidden&&!refresh())location.reload()},30000);
})();
