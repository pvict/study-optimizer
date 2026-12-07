import React, {useEffect, useRef, useState} from 'react';
import {createRoot} from 'react-dom/client';
import './styles.css';

const currentApp = '/completo/';
const prefix = location.pathname.startsWith('/painel/') ? '/painel' : '';
const todayPath = prefix + '/';
const agendaPath = prefix + '/agenda';
const months = new Intl.DateTimeFormat('pt-BR', {month: 'long', year: 'numeric', timeZone: 'UTC'});
const percent = new Intl.NumberFormat('pt-BR', {maximumFractionDigits: 1});
const topic = item => item.path.at(-1);
const count = n => `${n}\u00a0${n === 1 ? 'questão' : 'questões'}`;
const date = value => value.slice(0, 10).split('-').reverse().join('/');
const route = () => location.pathname === agendaPath ? 'agenda' : 'today';
const referenceMonth = () => new URLSearchParams(location.search).get('mes') || '';

function shiftMonth(value, amount) {
  const target = new Date(value);
  target.setUTCMonth(target.getUTCMonth()+amount);
  return target.toISOString().slice(0, 7);
}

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

function Existing({children = 'Abrir no app completo', className = 'button'}) {
  return <a href={currentApp} className={className}>{children}</a>;
}

function Month({month, large = false, moveMonth}) {
  const [hover, setHover] = useState(null);
  const [selected, setSelected] = useState(null);
  const active = month?.days.find(cell => cell.day === (hover || selected || (large ? month.today : null)));
  if (!month) return <p className="muted" role="status">Carregando calendário…</p>;
  const MonthHeading = large ? 'h2' : 'h3';
  return <div className="month" onPointerLeave={() => setHover(null)}>
    <div className="month-bar">
      <MonthHeading className="month-label">{months.format(new Date(month.month))}</MonthHeading>
      {large && <div className="month-controls">
        <button type="button" className="button month-nav" aria-label="Mês anterior"
          disabled={month.month === month.first_month} onClick={() => moveMonth(shiftMonth(month.month,-1))}>
          <span className="chevron" aria-hidden="true"/>
        </button>
        <button type="button" className="button month-nav month-next" aria-label="Próximo mês"
          disabled={month.month === month.last_month} onClick={() => moveMonth(shiftMonth(month.month,1))}>
          <span className="chevron" aria-hidden="true"/>
        </button>
      </div>}
    </div>
    <div className="calendar" onKeyDown={e => {
      if (e.key === 'Escape') {setHover(null); setSelected(null);}
    }}>
      {['Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom'].map(d => <span className="weekday" key={d}>{d}</span>)}
      {month.days.map(cell => <button type="button" key={cell.day}
        className={`day ${cell.outside ? 'outside' : ''} ${cell.activities.length ? 'booked' : ''}`}
        aria-label={`${cell.label}${cell.activities.length ? ' · com atividades' : ''}`}
        aria-current={cell.day === month.today ? 'date' : undefined}
        aria-pressed={cell.day === selected}
        aria-describedby={active?.day === cell.day ? 'day-preview' : undefined}
        onPointerEnter={e => {if (e.pointerType === 'mouse' && !large) setHover(cell.day);}}
        onFocus={e => {if (!large && e.currentTarget.matches(':focus-visible')) setHover(cell.day);}}
        onBlur={() => setHover(null)}
        onClick={() => {setHover(null); setSelected(selected === cell.day ? null : cell.day);}}>
        {Number(cell.day.slice(-2))}
      </button>)}
    </div>
    {active && <div className="day-preview" id="day-preview">
      <strong>{active.label}{active.day > month.today && active.activities.length > 0 && ' · Previsão'}</strong>
      {active.activities.length
        ? <ul>{(large ? active.activities : active.activities.slice(0, 4)).map(line => <li key={line}>{line}</li>)}
          {!large && active.activities.length > 4 && <li>Mais {active.activities.length-4} na agenda</li>}</ul>
        : <p>{active.rest ? 'Descanso' : 'Sem atividades'}</p>}
      {large && active.blocks.length>0 && <details className="agenda-blocks">
        <summary><span className="chevron" aria-hidden="true"/>Ver blocos do dia</summary>
        <ul>{active.blocks.map(([path, questions]) => <li key={path.join('›')} className="row">
          <strong>{path.at(-1)}</strong><span>{count(questions)}</span>
        </li>)}</ul>
      </details>}
    </div>}
  </div>;
}

function Register({block, day, onClose, onSaved}) {
  const ref = useRef(null);
  const heading = useRef(null);
  const [payload, setPayload] = useState(() => ({
    request_id: crypto.randomUUID(), day, topic_id: block.id, questions: block.questions,
    correct: '', confident_correct: '', cards_created: '',
  }));
  const [review, setReview] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [invalid, setInvalid] = useState('');
  const [result, setResult] = useState(null);
  useEffect(() => {
    const dialog = ref.current;
    const previous = document.activeElement;
    dialog.showModal();
    return () => {
      dialog.close();
      if (previous?.isConnected) previous.focus();
    };
  }, []);
  useEffect(() => {if (review || result) heading.current?.focus();}, [review, result]);

  const field = (key, label, min, max) => <label key={key}>{label}
    <input type="number" name={key} inputMode="numeric" autoComplete="off" min={min} max={max} step="1"
      required={['questions', 'correct'].includes(key)} aria-invalid={invalid === key || undefined}
      aria-describedby={invalid === key ? 'record-error' : undefined}
      value={payload[key]} onChange={e => {
        setPayload({...payload, [key]: e.target.value});
        if (invalid === key) {setInvalid(''); setError('');}
      }}/>
  </label>;

  async function save(event) {
    event.preventDefault();
    if (!review) {
      const rules = [
        ['questions', true, 1, 1000000, 'Informe de 1 a 1.000.000 de questões.'],
        ['correct', true, 0, Number(payload.questions), 'Informe os acertos entre zero e o total de questões.'],
        ['confident_correct', false, 0, Number(payload.correct), 'A convicção deve ficar entre zero e o total de acertos.'],
        ['cards_created', false, 0, 5000, 'Informe de zero a 5.000 flashcards.'],
      ];
      for (const [key, required, min, max, message] of rules) {
        const value = payload[key];
        const number = Number(value);
        if (value === '' ? required : !Number.isInteger(number) || number < min || number > max) {
          const control = ref.current.querySelector(`[name="${key}"]`);
          const details = control.closest('details');
          if (details) details.open = true;
          setInvalid(key);
          setError(message);
          control.focus();
          return;
        }
      }
      setReview(true);
      setError('');
      return;
    }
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
      <h2 id="record-title" ref={heading} tabIndex={-1}>{result ? 'Registro concluído' : review ? 'Conferir registro' : 'Registrar resultado'}</h2>
      <button type="button" className="button close" onClick={onClose} aria-label="Fechar" disabled={busy}>×</button>
    </div>
    <strong>{topic(block)}</strong>
    {result ? <>
      <p>{percent.format(result.accuracy)}% de acertos
        {result.conviction !== null && ` · ${percent.format(result.conviction)}% com convicção`}</p>
      {result.next_contact && <p>Próximo contato indicado em {date(result.next_contact)}.</p>}
      <div className="actions"><button className="button primary" onClick={onClose}>Voltar ao plano</button></div>
    </> : <form onSubmit={save} noValidate>
      {review ? <p>{count(Number(payload.questions))} · {payload.correct} acertos
        {payload.confident_correct !== '' && ` · ${payload.confident_correct} com convicção`}</p> : <>
        <div className="fields">
          {field('questions', 'Questões feitas', 1, 1000000)}
          {field('correct', 'Acertos', 0, Number(payload.questions))}
          {field('confident_correct', 'Acertos com convicção', 0, payload.correct === '' ? 0 : Number(payload.correct))}
        </div>
        <details><summary><span className="chevron" aria-hidden="true"/>Flashcards criados</summary>{field('cards_created', 'Quantidade', 0, 5000)}</details>
      </>}
      {error && <p className="field-error" id="record-error" role="alert">{error}</p>}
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
    : <Existing>Registrar no app completo</Existing>;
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
      <summary><strong>Prioridades para as provas</strong><span className="disclosure">
        <span className="show-more">Mostrar mais</span><span className="show-less">Mostrar menos</span>
        <span className="chevron" aria-hidden="true"/>
      </span></summary>
      {data.priorities.map(row => <div className="list-row row" key={row.path.join('›')}>
        <div><strong>{topic(row)}</strong><small>{row.path[0]}</small></div>
        <small>{row.results ? `Erros em ${row.results} ${row.results === 1 ? 'prova ou treino' : 'provas ou treinos'}` : 'Pouca prática'}</small>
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
            <summary><span className="chevron" aria-hidden="true"/>Opções do bloco</summary>
            {hero.signals.length > 0 && <p>{hero.signals.join(' · ')}</p>}
            {hero.group.length > 0 && <ul>{hero.group.map(p => <li key={p.join('›')}>{p.at(-1)}</li>)}</ul>}
          </details>}
        </section> : <section className="card"><h2>{stateLabels[data.kind]}</h2>
          {['mock', 'external', 'empty'].includes(data.kind) && <Existing/>}</section>}
        {data.area_tasks.filter(t => !t.completed).map(task => <section className="card" key={task.id}>
          <h2>{task.institution} · {task.area}</h2>
          <p>Treino por área · {count(task.questions)}</p><Existing>Registrar treino no app completo</Existing>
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
            {data.writes && <BlockAction item={item} writes={data.writes} onRecord={onRecord}/>}
          </div>)}
          {(tab === 'completed' ? !data.completed.length : !planned.length) && <p className="muted">
            {tab === 'pending' && hero ? 'O próximo bloco está destacado acima.' : 'Nenhum bloco neste filtro.'}
          </p>}
        </section>
        {data.flashcards.length > 0 && <section className="card">
          <h2>Flashcards de hoje</h2>
          {data.flashcards.map(item => <div className="row list-row" key={item.path.join('›')}>
            <strong>{topic(item)}</strong><small>{item.count} cards</small>
          </div>)}<Existing>Abrir flashcards no app completo</Existing>
        </section>}
      </div>
      <aside className="stack">
        <section className="card">
          <h2>Carga de hoje</h2>
          <div className="row"><strong>{data.done} de {count(data.target)}</strong><small>{data.pending} previstas</small></div>
          {data.target > 0 && <progress value={Math.min(data.done, data.target)} max={data.target} aria-label="Progresso nas questões de hoje"/>}
        </section>
        <section className="card">
          <div className="row"><h2>Calendário</h2><a href={agendaPath} onClick={openAgenda} className="text-button">Abrir agenda</a></div>
          <Month month={month}/>
        </section>
      </aside>
    </div>
  </>;
}

function App() {
  const [page, setPage] = useState(route);
  const [reference, setReference] = useState(referenceMonth);
  const [theme, setTheme] = useState(() => localStorage.getItem('ritmo-theme') ||
    (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'));
  const [panel, setPanel] = useState(false);
  const [data, setData] = useState(null);
  const [month, setMonth] = useState(null);
  const [error, setError] = useState('');
  const [calendarError, setCalendarError] = useState('');
  const [selectedMonth, setSelectedMonth] = useState(null);
  const [monthError, setMonthError] = useState('');
  const [block, setBlock] = useState(null);
  const [toast, setToast] = useState('');
  const menu = useRef(null);
  function loadToday() {setError(''); return api('today').then(setData).catch(e => setError(e.message));}
  function loadMonth() {setCalendarError(''); return api('agenda').then(setMonth).catch(e => setCalendarError(e.message));}
  useEffect(() => {
    if (route() === 'agenda' && !referenceMonth()) loadMonth().then(loadToday);
    else loadToday().then(loadMonth);
  }, []);
  useEffect(() => {
    const handler = () => {setPage(route()); setReference(referenceMonth()); setPanel(false);};
    addEventListener('popstate', handler);
    return () => removeEventListener('popstate', handler);
  }, []);
  useEffect(() => {
    if (page !== 'agenda' || !reference || reference === month?.month.slice(0, 7)) return;
    let current = true;
    setMonthError('');
    api(`agenda?month=${encodeURIComponent(reference)}`).then(value => {
      if (current) setSelectedMonth(value);
    }).catch(e => {if (current) setMonthError(e.message);});
    return () => {current = false;};
  }, [reference, page, month?.month]);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem('ritmo-theme', theme);
  }, [theme]);
  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(''), 4200);
    return () => clearTimeout(timer);
  }, [toast]);
  function closeMenu(event) {
    if (event.key === 'Escape' && panel) {setPanel(false); menu.current?.focus();}
  }
  function navigate(event) {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    const href = event.currentTarget.getAttribute('href');
    if (href !== location.pathname) history.pushState(null, '', href);
    setPage(route());
    setReference(referenceMonth());
    setPanel(false);
    document.querySelector('#main-content')?.focus({preventScroll: true});
    window.scrollTo(0, 0);
  }
  function moveMonth(next) {
    const url = next ? `${agendaPath}?mes=${next}` : agendaPath;
    history.pushState(null, '', url);
    setReference(next);
    setMonthError('');
  }
  const shownMonth = !reference || reference === month?.month.slice(0, 7) ? month
    : selectedMonth?.month.slice(0, 7) === reference ? selectedMonth : null;
  return <>
    <a className="skip" href="#main-content">Ir para o conteúdo</a>
    <div className="mobile">
      <button ref={menu} className="button" aria-expanded={panel} aria-controls="sidebar"
        onKeyDown={closeMenu} onClick={() => setPanel(!panel)}>{panel ? 'Fechar' : 'Menu'}</button>
      <strong>Ritmo R1</strong>
    </div>
    {panel && <div className="nav-overlay" onClick={() => {setPanel(false); menu.current?.focus();}} aria-hidden="true"/>}
    <nav id="sidebar" className={panel ? 'open' : ''} aria-label="Navegação" onKeyDown={closeMenu}>
      <a className="brand" href={todayPath} onClick={navigate}><span className="brand-mark" aria-hidden="true"/>Ritmo R1</a>
      <a href={todayPath} aria-current={page === 'today' ? 'page' : undefined} onClick={navigate}>Hoje</a>
      <a href={agendaPath} aria-current={page === 'agenda' ? 'page' : undefined} onClick={navigate}>Agenda</a>
      <Existing className="legacy">Abrir app completo</Existing>
      <button className="theme" onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}>
        {theme === 'dark' ? 'Modo claro' : 'Modo escuro'}
      </button>
    </nav>
    <main id="main-content" tabIndex={-1}>
      {page === 'agenda' ? <>
        <header><h1>Agenda</h1></header>
        <section className="card agenda">
          {monthError ? <p role="alert">{monthError} <button className="button" onClick={() => moveMonth('')}>Voltar ao mês atual</button></p>
            : calendarError && !reference ? <p role="alert">{calendarError} <button className="button" onClick={loadMonth}>Tentar novamente</button></p>
            : <Month key={shownMonth?.month} month={shownMonth} large moveMonth={moveMonth}/>}
          <Existing>Agendar no app completo</Existing>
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
