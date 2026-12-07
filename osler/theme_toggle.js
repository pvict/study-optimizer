export default function mount({parentElement}) {
  const app=document.querySelector('[data-testid="stApp"]');
  const toolbar=app?.querySelector('[data-testid="stToolbar"]');
  const button=parentElement.querySelector('#ritmo-theme-toggle');
  if (!button || !toolbar) return;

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

  const select=()=>{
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
  };
  button.addEventListener('click',select);
  return () => {
    observer.disconnect();
    button.removeEventListener('click',select);
  };
}
