export default function mount({parentElement}) {
  const app=document.querySelector('[data-testid="stApp"]');
  const toolbar=app?.querySelector('[data-testid="stToolbar"]');
  const source=parentElement.querySelector('[data-ritmo-theme-template]');
  if (!source || !toolbar || toolbar.querySelector('#ritmo-theme-toggle')) return;
  const button=source.cloneNode(true);
  button.id='ritmo-theme-toggle';
  button.removeAttribute('data-ritmo-theme-template');
  button.hidden=false;
  toolbar.prepend(button);

  const dark=()=>getComputedStyle(app).colorScheme==='dark';
  const update=()=>{
    button.querySelector('[data-theme-label]').textContent=dark()?'Modo claro':'Modo escuro';
    button.querySelector('[data-moon]').toggleAttribute('hidden',dark());
    button.querySelector('[data-sun]').toggleAttribute('hidden',!dark());
    button.setAttribute('aria-label',dark()?'Ativar modo claro':'Ativar modo escuro');
  };
  update();
  const observer=new MutationObserver(()=>{
    update();
  });
  observer.observe(app,{attributes:true,attributeFilter:['class','style']});

  button.addEventListener('click',()=>{
    const menu=toolbar.querySelector('[data-testid="stMainMenuButton"]');
    if (!menu) return;
    const wanted=dark()?'light':'dark';
    const nativeItem=()=>Array.from(document.querySelectorAll('[role="menuitemradio"]')).find(
      item=>(item.getAttribute('aria-label')||item.textContent).trim().toLowerCase().endsWith(wanted));
    if (!nativeItem()) menu.click();
    button.disabled=true;
    const deadline=performance.now()+750;
    function selectTheme(now){
      const item=nativeItem();
      if (item) item.click();
      else if (now<deadline) {requestAnimationFrame(selectTheme);return;}
      button.disabled=false;
      button.focus({preventScroll:true});
      requestAnimationFrame(update);
    }
    requestAnimationFrame(selectTheme);
  });
  return () => {
    observer.disconnect();
    button.remove();
  };
}
