import React, {useEffect, useRef, useState} from 'react';
import {createRoot} from 'react-dom/client';
import './styles.css';

const currentApp = 'https://osler-paulo.streamlit.app/';
const months = new Intl.DateTimeFormat('pt-BR', {month: 'long', year: 'numeric', timeZone: 'UTC'});
const percent = new Intl.NumberFormat('pt-BR', {maximumFractionDigits: 1});
const topic = item => item.path.at(-1);
const count = n => `${n} ${n === 1 ? 'questão' : 'questões'}`;
const date = value => value.slice(0, 10).split('-').reverse().join('/');
const route = () => location.pathname === '/agenda' ? 'agenda' : 'today';

async function api(path, payload) {
  const response = await fetch(`/api/${path}`, payload ? {
    method: 'POST',
    headers: {'Content-Type': 'application/json', 'X-Ritmo-Request': '1'},
    body: JSON.stringify(payload),
  } : undefined);
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new Error(typeof body?.detail === 'string' ? body.detail : 'Não foi possível concluir. Tente novamente.');
  return body;
}

function Existing({children = 'Abrir no app atual', className = 'button'}) {
  return <a href={currentApp} className={className}>{children}</a>;
}

function Month({month, large = false}) {
  const [hover, setHover] = useState(null);
  const [selected, setSelected] = useState(null);
  const current = month?.days.find(cell => cell.day === month.today);
  const active = hover || selected || (large ? current : null);
  if (!month) return <p className="muted" role="status">Carregando calendário…</p>;
  return <>
    <h3 className="month-label">{months.format(new Date(month.today))}</h3>
    <div className="calendar" onPointerLeave={() => setHover(null)} onKeyDown={e => {
      if (e.key === 'Escape') {setHover(null); setSelected(null);}
    }}>
      {['Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom'].map(d => <span className="weekday" key={d}>{d}</span>)}
      {month.days.map(cell => <button type="button" key={cell.day}
        className={`day ${cell.outside ? 'outside' : ''} ${cell.activities.length ? 'booked' : ''}`}
        aria-label={cell.label} aria-current={cell.day === month.today ? 'date' : undefined}
        aria-pressed={cell.day === selected?.day}
        aria-describedby={active?.day === cell.day ? 'day-preview' : undefined}
        onPointerEnter={e => {if (e.pointerType === 'mouse' && !large) setHover(cell);}}
        onFocus={e => {if (!large && e.currentTarget.matches(':focus-visible')) setHover(cell);}}
        onBlur={() => setHover(null)}
        onClick={() => {setHover(null); setSelected(selected?.day === cell.day ? null : cell);}}>
        {Number(cell.day.slice(-2))}
      </button>)}
    </div>
    {active && <div className="day-preview" id="day-preview">
      <strong>{active.label}{active.day > month.today && active.activities.length > 0 && ' · Previsão'}</strong>
      {active.activities.length
        ? <ul>{active.activities.map(line => <li key={line}>{line}</li>)}</ul>
        : <p>{active.rest ? 'Descanso' : 'Sem atividades'}</p>}
    </div>}
  </>;
}

function Register({block, day, onClose, onSaved}) {
  const ref = useRef(null);
  const [payload, setPayload] = useState(() => ({
    request_id: crypto.randomUUID(), day, topic_id: block.id, questions: block.questions,
    correct: '', confident_correct: '', cards_created: '',
  }));
  const [review, setReview] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [result, setResult] = useState(null);
  useEffect(() => {
    ref.current.showModal();
  }, []);

  const field = (key, label, min, max) => <label key={key}>{label}
    <input type="number" min={min} max={max} step="1" required={['questions', 'correct'].includes(key)}
      value={payload[key]} onChange={e => setPayload({...payload, [key]: e.target.value})}/>
  </label>;

  async function save(event) {
    event.preventDefault();
    if (!review) {setReview(true); setError(''); return;}
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      const saved = await api('blocks', {...payload, questions: Number(payload.questions), correct: Number(payload.correct),
        confident_correct: payload.confident_correct === '' ? null : Number(payload.confident_correct),
        cards_created: Number(payload.cards_created)});
      setResult(saved);
      onSaved(saved.today);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  return <dialog ref={ref} aria-labelledby="record-title" onCancel={e => {e.preventDefault(); if (!busy) onClose();}}>
    <div className="row">
      <h2 id="record-title">{result ? 'Registro concluído' : review ? 'Conferir registro' : 'Registrar resultado'}</h2>
      <button type="button" className="button close" onClick={onClose} aria-label="Fechar" disabled={busy}>×</button>
    </div>
    <strong>{topic(block)}</strong>
    {result ? <>
      <p>{percent.format(result.accuracy)}% de acertos
        {result.conviction !== null && ` · ${percent.format(result.conviction)}% com convicção`}</p>
      {result.next_contact && <p>Próximo contato indicado em {date(result.next_contact)}.</p>}
      <div className="actions"><button className="button primary" onClick={onClose}>Voltar ao plano</button></div>
    </> : <form onSubmit={save}>
      {review ? <p>{count(Number(payload.questions))} · {payload.correct} acertos
        {payload.confident_correct !== '' && ` · ${payload.confident_correct} com convicção`}</p> : <>
        <div className="fields">
          {field('questions', 'Questões feitas', 1, 1000000)}
          {field('correct', 'Acertos', 0, Number(payload.questions))}
          {field('confident_correct', 'Acertos com convicção', 0, payload.correct === '' ? 0 : Number(payload.correct))}
        </div>
        <details><summary>Flashcards criados</summary>{field('cards_created', 'Quantidade', 0, 5000)}</details>
      </>}
      {error && <p role="alert">{error}</p>}
      <div className="actions">
        {review && <button type="button" className="button" onClick={() => setReview(false)} disabled={busy}>Voltar</button>}
        <button className="button primary" disabled={busy}>{busy ? 'Salvando…' : review ? 'Salvar resultado' : 'Revisar registro'}</button>
      </div>
    </form>}
  </dialog>;
}

function BlockAction({item, writes, onRecord}) {
  return item.register && writes
    ? <button className="button" onClick={() => onRecord(item)}>Registrar este bloco</button>
    : <Existing>Registrar no app atual</Existing>;
}

const stateLabels = {
  empty: 'Importe o Planner para montar seu plano.',
  not_started: 'Seu cronograma ainda não começou.',
  mock: 'Dia de simulado',
  rest: 'Dia de descanso',
  complete: 'Meta concluída',
  external: 'Dia de revisões na Osler',
  free: 'Nenhum bloco previsto para hoje.',
};

function Today({data, month, openAgenda, onRecord}) {
  const [tab, setTab] = useState('pending');
  const [hero, ...remaining] = data.blocks;
  const planned = tab === 'pending' ? remaining : data.optional;
  return <>
    <header><h1>Hoje</h1><p className="muted">{data.label}</p></header>
    {data.priorities.length > 0 && <details className="priorities">
      <summary><strong>Prioridades para as provas</strong><span className="disclosure"/></summary>
      {data.priorities.map(row => <div className="list-row" key={row.path.join('›')}>
        <strong>{topic(row)}</strong><small>{row.path[0]}</small>
      </div>)}
      <Existing className="text-button">Ver todos os temas</Existing>
    </details>}
    <div className="dashboard">
      <div className="stack">
        {hero ? <section className="hero">
          <div><small>Próximo bloco</small><h2>{topic(hero)}</h2><p>{hero.path[0]} · {hero.stage}</p>
            <BlockAction item={hero} writes={data.writes} onRecord={onRecord}/></div>
          <div className="dose"><strong>{hero.questions}</strong><small>{hero.questions === 1 ? 'questão' : 'questões'}</small></div>
          {(hero.signals.length > 0 || hero.group.length > 0) && <details>
            <summary>Opções do bloco</summary>
            {hero.signals.length > 0 && <p>{hero.signals.join(' · ')}</p>}
            {hero.group.length > 0 && <ul>{hero.group.map(p => <li key={p.join('›')}>{p.at(-1)}</li>)}</ul>}
          </details>}
        </section> : <section className="card"><h2>{stateLabels[data.kind]}</h2>
          {['mock', 'external', 'empty'].includes(data.kind) && <Existing/>}</section>}
        {data.area_tasks.filter(t => !t.completed).map(task => <section className="card" key={task.id}>
          <h2>{task.institution} · {task.area}</h2>
          <p>Treino por área · {count(task.questions)}</p><Existing>Registrar treino no app atual</Existing>
        </section>)}
        <section className="card">
          <h2>Plano do dia</h2>
          <div className="tabs" aria-label="Filtrar blocos">{[
            ['pending', 'Para fazer'], ['completed', `Feitas (${data.completed.length})`], ['optional', 'Opcionais'],
          ].map(([id, label]) => <button key={id} type="button" aria-pressed={tab === id} onClick={() => setTab(id)}>{label}</button>)}</div>
          {tab === 'completed' ? data.completed.map(item => <div className="row list-row" key={item.id}>
            <strong>{topic(item)}</strong><small>{item.correct === null ? count(item.questions) : `${item.correct}/${item.questions} acertos`}</small>
          </div>) : planned.map(item => <div className="list-row" key={item.id}>
            <div className="row"><strong>{topic(item)}</strong><small>{count(item.questions)}</small></div>
            <small>{item.path[0]}</small>
            <BlockAction item={item} writes={data.writes} onRecord={onRecord}/>
          </div>)}
          {(tab === 'completed' ? !data.completed.length : !planned.length) && <p className="muted">
            {tab === 'pending' && hero ? 'O próximo bloco está destacado acima.' : 'Nenhum bloco neste filtro.'}
          </p>}
        </section>
        {data.flashcards.length > 0 && <section className="card">
          <h2>Flashcards de hoje</h2>
          {data.flashcards.map(item => <div className="row list-row" key={item.path.join('›')}>
            <strong>{topic(item)}</strong><small>{item.count} cards</small>
          </div>)}<Existing>Abrir flashcards no app atual</Existing>
        </section>}
      </div>
      <aside className="stack">
        <section className="card">
          <h2>Carga de hoje</h2>
          <div className="row"><strong>{data.done} de {count(data.target)}</strong><small>{data.pending} previstas</small></div>
          {data.target > 0 && <progress value={Math.min(data.done, data.target)} max={data.target} aria-label="Progresso nas questões de hoje"/>}
        </section>
        <section className="card">
          <div className="row"><h2>Calendário</h2><a href="/agenda" onClick={openAgenda} className="text-button">Abrir agenda</a></div>
          <Month month={month}/>
        </section>
      </aside>
    </div>
  </>;
}

function App() {
  const [page, setPage] = useState(route);
  const [theme, setTheme] = useState(() => localStorage.getItem('ritmo-theme') ||
    (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'));
  const [panel, setPanel] = useState(false);
  const [data, setData] = useState(null);
  const [month, setMonth] = useState(null);
  const [error, setError] = useState('');
  const [calendarError, setCalendarError] = useState('');
  const [block, setBlock] = useState(null);
  const [toast, setToast] = useState('');
  function loadToday() {setError(''); api('today').then(setData).catch(e => setError(e.message));}
  function loadMonth() {setCalendarError(''); api('agenda').then(setMonth).catch(e => setCalendarError(e.message));}
  useEffect(() => {loadToday(); loadMonth();}, []);
  useEffect(() => {
    const handler = () => {setPage(route()); setPanel(false);};
    addEventListener('popstate', handler);
    return () => removeEventListener('popstate', handler);
  }, []);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem('ritmo-theme', theme);
  }, [theme]);
  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(''), 4200);
    return () => clearTimeout(timer);
  }, [toast]);
  function navigate(event) {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    const href = event.currentTarget.getAttribute('href');
    if (href !== location.pathname) history.pushState(null, '', href);
    setPage(route());
    setPanel(false);
    window.scrollTo(0, 0);
  }
  return <>
    <div className="mobile">
      <button className="button" aria-expanded={panel} aria-controls="sidebar" onClick={() => setPanel(!panel)}>Menu</button>
      <strong>Ritmo R1</strong>
    </div>
    <nav id="sidebar" className={panel ? 'open' : ''} aria-label="Navegação">
      <a className="brand" href="/" onClick={navigate}><span className="brand-mark" aria-hidden="true"/>Ritmo R1</a>
      <a href="/" aria-current={page === 'today' ? 'page' : undefined} onClick={navigate}>Hoje</a>
      <a href="/agenda" aria-current={page === 'agenda' ? 'page' : undefined} onClick={navigate}>Agenda</a>
      <Existing className="legacy">Abrir app completo ↗</Existing>
      <button className="theme" onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}>
        {theme === 'dark' ? 'Modo claro' : 'Modo escuro'}
      </button>
    </nav>
    <main>
      {page === 'agenda' ? <>
        <header><h1>Agenda</h1></header>
        <section className="card agenda">
          {calendarError ? <p role="alert">{calendarError} <button className="button" onClick={loadMonth}>Tentar novamente</button></p>
            : <Month month={month} large/>}
          <Existing>Agendar no app atual</Existing>
        </section>
      </> : error ? <p role="alert">{error} <button className="button" onClick={loadToday}>Tentar novamente</button></p>
        : data ? <>
          <Today data={data} month={month} openAgenda={navigate} onRecord={setBlock}/>
          {calendarError && <p role="alert">{calendarError} <button className="button" onClick={loadMonth}>Recarregar calendário</button></p>}
        </> : <p role="status">Carregando seu plano…</p>}
    </main>
    {block && <Register block={block} day={data.day} onClose={() => setBlock(null)} onSaved={next => {
      setData(next); setToast('Resultado salvo.'); loadMonth();
    }}/>}
    {toast && <div className="toast" role="status">{toast}</div>}
  </>;
}

createRoot(document.getElementById('root')).render(<App/>);
