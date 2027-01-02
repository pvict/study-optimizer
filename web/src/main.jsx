import React, {useEffect, useRef, useState} from 'react';
import {createRoot} from 'react-dom/client';
import {CoverageWidget} from './coverage.jsx';
import {HeroMotion} from './hero-motion.jsx';
import {BlockTools, DayAdjust, ErrorNote, ExtraList, StudyRecord} from './study-day.jsx';
import {Exams} from './exams.jsx';
import {Flashcards} from './flashcards.jsx';
import {OverdueCard, OverduePlanner} from './overdue.jsx';
import {Rescheduler} from './rescheduler.jsx';
import {Progress} from './progress.jsx';
import {AgendaDayActivity} from './progress-dashboard.jsx';
import {Recovery, Replanning, Settings} from './settings.jsx';
import {Button, ConfirmAction, Details, Field, Metrics, Tabs, integer, percentLabel, request, study} from './study-ui.jsx';
import './styles.css';

const prefix = location.pathname.startsWith('/painel/') ? '/painel' : '';
const todayPath = prefix + '/';
const agendaPath = prefix + '/agenda';
const settingsPath = prefix + '/ajustes';
const sites = [
  ['today', todayPath, 'Hoje'], ['agenda', agendaPath, 'Agenda'],
  ['exams', prefix + '/provas', 'Provas'], ['progress', prefix + '/progresso', 'Progresso'],
  ['cards', prefix + '/flashcards', 'Flashcards'], ['reschedule', prefix + '/reagendador', 'Reagendador'],
  ['settings', settingsPath, 'Configuração e dados'],
];
const navIcons = {
  today: 'M3 10 12 3l9 7v10h-6v-6H9v6H3z',
  agenda: 'M4 6h16v15H4z M4 10h16 M8 3v5 M16 3v5',
  exams: 'M6 5h12v16H6z M9 5V3h6v2 M9 10h6 M9 14h6 M9 17h4',
  progress: 'M4 20h16 M6 16v-4 M11 16V8 M16 16V4',
  cards: 'M8 4h12v15H8z M4 7v15h12',
  reschedule: 'M3 10a9 9 0 1 1 2 8M3 4v6h6M12 7v5l3 2',
  update: 'M12 15V3m-4 4 4-4 4 4M4 14v6h16v-6',
  settings: 'M4 7h16 M4 12h16 M4 17h16 M9 4v6 M15 9v6 M8 14v6',
  moon: 'M20.9 13.3A9 9 0 0 1 10.7 3.1a9 9 0 1 0 10.2 10.2Z',
  sun: 'M12 3v2 M12 19v2 M3 12h2 M19 12h2 M5.6 5.6 7 7 M17 17l1.4 1.4 M5.6 18.4 7 17 M17 7l1.4-1.4 M12 7a5 5 0 1 0 0 10 5 5 0 0 0 0-10Z',
  collapse: 'M3 5h18v14H3z M9 5v14 M16 9l-3 3 3 3',
  expand: 'M3 5h18v14H3z M9 5v14 M13 9l3 3-3 3',
};
const months = new Intl.DateTimeFormat('pt-BR', {month: 'long', year: 'numeric', timeZone: 'UTC'});
const percent = new Intl.NumberFormat('pt-BR', {maximumFractionDigits: 1});
const topic = item => item.path.at(-1);
const count = n => `${n}\u00a0${n === 1 ? 'questão' : 'questões'}`;
const date = value => value.slice(0, 10).split('-').reverse().join('/');
const route = () => sites.find(([, path]) => location.pathname === path)?.[0] || 'today';
const referenceMonth = () => new URLSearchParams(location.search).get('mes') || '';
const subpage = () => new URLSearchParams(location.search).get('aba') || '';

function shiftMonth(value, amount) {
  const target = new Date(value);
  target.setUTCMonth(target.getUTCMonth()+amount);
  return target.toISOString().slice(0, 7);
}

const api = request;

function NavIcon({id}) {
  return <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.6"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={navIcons[id]}/></svg>;
}

function NavItem({id, path, label, current, onClick, collapsed}) {
  return <a className="nav-link" href={path} onClick={onClick} aria-current={current ? 'page' : undefined}
    aria-label={label} title={collapsed ? label : undefined}>
    <NavIcon id={id}/><span className="sidebar-text">{label}</span>
  </a>;
}

function Month({month, large = false, moveMonth, onAdjust, onOpenToday, onOpenRPlus, referenceDay = '',
  mode = 'month', onModeChange, activityActions}) {
  const [hover, setHover] = useState(null);
  const [selected, setSelected] = useState(null);
  if (!month) return <p className="muted" role="status">Carregando calendário…</p>;
  const defaultDay = selected || referenceDay || (month.today.startsWith(month.month.slice(0, 7)) ? month.today : month.month);
  const rplusDays = month.days.filter(cell => !cell.outside && cell.rplus?.length);
  const choice = mode === 'rplus' ? (rplusDays.find(cell => cell.day === defaultDay) || rplusDays[0])?.day || '' : defaultDay;
  const active = month.days.find(cell => cell.day === (hover || (large ? choice : selected)));
  const weekStart = Math.max(0, Math.floor(month.days.findIndex(cell => cell.day === choice)/7)*7);
  const week = month.days.slice(weekStart, weekStart + 7);
  const listedDays = mode === 'rplus' ? rplusDays : week;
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
    {large && <div className="calendar-tools">
      <Tabs label="Visualização do calendário" value={mode} onChange={onModeChange}
        items={[[ 'month', 'Mês' ], ['week', 'Semana'], ['list', 'Agenda'], ['rplus', 'R+']]}/>
      <Field label="Ir para uma data" type="date" value={choice} min={month.first_month}
        onChange={e => {if (e.target.value) moveMonth(e.target.value.slice(0, 7), e.target.value);}}/>
    </div>}
    {large && ['list', 'rplus'].includes(mode) ? <>
      {listedDays.length ? <ul className="week-overview">{listedDays.map(cell => <li className="list-row" key={cell.day}>
        {mode === 'rplus' ? <time dateTime={cell.day}>{cell.label}</time>
          : <Button aria-pressed={choice === cell.day} onClick={() => setSelected(cell.day)}>{cell.label}</Button>}
        <div>{mode === 'rplus' ? cell.rplus.map(line => <small key={line}>{line}</small>)
          : <small>{cell.rplus?.[0] || cell.activities[0] || (cell.rest ? 'Descanso'
            : cell.day < month.today ? 'Sem atividades registradas' : 'Sem atividades previstas')}</small>}</div>
      </li>)}</ul> : <p className="muted">Nenhum treino R+ previsto ou registrado neste mês.</p>}
      {mode === 'rplus' && <Button className="text-button" onClick={onOpenRPlus}>Abrir treinos R+</Button>}
    </> : <div className="calendar" onKeyDown={e => {
      if (e.key === 'Escape') {setHover(null); setSelected(null);}
    }}>
      {['Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom'].map(d => <span className="weekday" key={d}>{d}</span>)}
      {(large && mode === 'week' ? week : month.days).map(cell => <button type="button" key={cell.day}
        className={`day ${cell.outside ? 'outside' : ''} ${cell.activities.length ? 'booked' : ''} ${cell.rplus?.length ? 'has-rplus' : ''}`}
        aria-label={`${cell.label}${cell.rplus?.length ? ' · treino R+' : cell.activities.length ? ' · com atividades' : ''}`}
        aria-current={cell.day === month.today ? 'date' : undefined}
        aria-pressed={cell.day === (large ? choice : selected)}
        aria-describedby={active?.day === cell.day ? 'day-preview' : undefined}
        onPointerEnter={e => {if (e.pointerType === 'mouse' && !large) setHover(cell.day);}}
        onFocus={e => {if (!large && e.currentTarget.matches(':focus-visible')) setHover(cell.day);}}
        onBlur={() => setHover(null)}
        onClick={() => {setHover(null); setSelected(selected === cell.day ? null : cell.day);}}>
        {Number(cell.day.slice(-2))}
        {cell.rplus?.length > 0 && <small className="day-rplus" aria-hidden="true">R+</small>}
      </button>)}
    </div>}
    {active && mode !== 'rplus' && <div className="day-preview" id="day-preview">
      <strong>{active.label}{active.day > month.today && active.activities.length > 0 && ' · Previsão'}</strong>
      {large && active.day < month.today ? <AgendaDayActivity day={active.day} {...activityActions}/> : <>
      {active.activities.length
        ? <ul>{(large ? active.activities : active.activities.slice(0, 4)).map(line => <li key={line}>{line}</li>)}
          {!large && active.activities.length > 4 && <li>Mais {active.activities.length-4} na agenda</li>}</ul>
        : <p>{active.rest ? 'Descanso' : 'Sem atividades previstas'}</p>}
      {large && active.blocks.length>0 && <details className="agenda-blocks">
        <summary><span className="chevron" aria-hidden="true"/>Ver blocos do dia</summary>
        <ul>{active.blocks.map(([path, questions, label]) => <li key={path.join('›')} className="block-heading">
          <div><strong>{path.at(-1)}</strong><BlockMetadata label={label}/></div>
          <span className="block-quantity">{count(questions)}</span>
        </li>)}</ul>
      </details>}
      {large && active.day >= month.today && <div className="button-list">
        {onAdjust && <Button onClick={() => onAdjust(active.day)}>Ajustar este dia</Button>}
        {active.day === month.today && <Button onClick={onOpenToday}>Abrir plano de hoje</Button>}
      </div>}
      </>}
    </div>}
  </div>;
}

function Register({block, day, onClose, onSaved, onNote}) {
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
      {result.session_id && <ErrorNote session={result.session_id} onSaved={onNote}/>}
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

function BlockAction({item, writes, onRecord, onStudy}) {
  const lot = item.action?.kind === 'lot' ? item.action.entry : null;
  function record() {
    if (lot) onStudy({...item, mode: 'repetidas', questions: lot.questions, lotSize: lot.questions, reviewOf: lot.session_id});
    else if (item.register) onRecord(item);
    else onStudy({...item, questions: item.action?.questions ?? item.questions, mode: item.action?.mode || 'mistas'});
  }
  return writes
    ? <button className="button" onClick={record}>{lot ? `Registrar lote de ${lot.questions} respostas` : 'Registrar este bloco'}</button>
    : null;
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

function TopicPractice({practice}) {
  if (!practice) return null;
  const {done, accuracy_pct, sample, mode, approximate} = practice;
  const volume = done === 1 ? '1 questão feita' : `${integer.format(done)} questões feitas`;
  const result = `${approximate ? '≈' : ''}${percentLabel(accuracy_pct)} de acerto`;
  const measured = sample === 1 ? '1 questão' : `${integer.format(sample)} questões`;
  const modality = ['novas', 'mistas', 'repetidas'].includes(mode)
    ? ` ${sample === 1 ? mode.slice(0, -1) : mode}` : '';
  return <p className="hero-practice">{done === 0 ? 'Sem questões registradas' : volume}
    {accuracy_pct != null && ` · ${result} em ${measured}${modality}`}
    {done > 0 && accuracy_pct == null && ' · Sem acerto registrado'}
  </p>;
}

function BlockMetadata({area, label}) {
  return <div className="block-metadata">
    {area && <span>{area}</span>}
    {label && <span className="block-label">{label}</span>}
  </div>;
}

function Today({data, month, openAgenda, onRecord, onStudy, onSaved, go}) {
  const [tab, setTab] = useState('pending');
  const [modal, setModal] = useState(null);
  const [recoveryOpen, setRecoveryOpen] = useState(false);
  const [hero, ...remaining] = data.blocks;
  const planned = tab === 'pending' ? remaining : data.optional;
  const trainingOnly = data.kind === 'free' && data.area_tasks.length > 0 && data.theme_capacity === 0;
  const flashcardStatus = data.flashcard_status;
  return <>
    <header className="day-heading">
      <div><h1>Hoje</h1><p className="muted">{data.label}</p></div>
      {data.writes && <div className="button-list">
        <button className="button" onClick={() => setModal('extra')}>Lista extra</button>
        <button className="button" onClick={() => setModal('goal')}>Ajustar dia</button>
      </div>}
    </header>
    {data.priorities.length > 0 && <details className="priorities">
      <summary><strong>Prioridades para as provas</strong><span className="disclosure">
        <span className="show-more">Mostrar mais</span><span className="show-less">Mostrar menos</span>
        <span className="chevron" aria-hidden="true"/>
      </span></summary>
      {data.priorities.map(row => <div className="list-row row" key={row.path.join('›')}>
        <div><strong>{topic(row)}</strong><small>{row.path[0]}</small></div>
        <small>{row.results ? `Erros em ${row.results} ${row.results === 1 ? 'prova ou treino' : 'provas ou treinos'}` : 'Pouca prática'}</small>
      </div>)}
      <button className="text-button" onClick={() => go('progress', 'attention')}>Ver todos os temas</button>
    </details>}
    <div className="dashboard">
      <div className="stack">
        {hero ? <HeroMotion>
          <div><small>Próximo bloco</small><h2>{topic(hero)}</h2><BlockMetadata area={hero.path[0]} label={hero.label}/>
            <TopicPractice practice={hero.practice}/>
            <BlockAction item={hero} writes={data.writes} onRecord={onRecord} onStudy={onStudy}/></div>
          <div className="dose"><strong>{hero.questions}</strong><small>{hero.questions === 1 ? 'questão' : 'questões'}</small></div>
          {data.writes && <BlockTools item={hero} day={data.day} onSaved={onSaved} onStudy={onStudy}/>}
        </HeroMotion> : <section className="card">
          <h2>{trainingOnly ? 'Sem blocos de temas hoje' : stateLabels[data.kind]}</h2>
          {trainingOnly && <p className="muted">A carga prevista para hoje está no treino por área.</p>}
          {data.kind === 'mock' && <button className="button" onClick={() => go('exams', 'schedule')}>Abrir simulados</button>}
          {data.kind === 'empty' && <button className="button" onClick={() => go('settings', 'data')}>Importar dados</button>}
        </section>}
        {data.new_floor.missing > 0 && <section className="card">
          <Details title={`Faltam ${data.new_floor.missing} questões para o mínimo em temas novos`}>
            <Metrics items={[[ 'Mínimo', data.new_floor.required ], ['Feitas', data.new_floor.done], ['No plano', data.new_floor.planned]]}/>
            <button className="button" onClick={() => setModal('goal')}>Ajustar dia</button>
          </Details>
        </section>}
        {data.area_tasks.filter(t => !t.completed).map(task => <section className="card" key={task.id}>
          <h2>{task.institution} · {task.area}</h2>
          <p>Treino por área · {count(task.questions)}</p>
          <div className="training-action">
            {task.missed_date && <small>Recuperação do treino de {date(task.missed_date)}</small>}
            <button className="button" onClick={() => go('exams', 'area', task.id)}>Registrar treino por área</button>
          </div>
        </section>)}
        <section className="card">
          <h2>Plano do dia</h2>
          <div className="tabs" aria-label="Filtrar blocos">{[
            ['pending', 'Para fazer'], ['completed', `Feitas (${data.completed.length})`], ['optional', 'Opcionais'],
          ].map(([id, label]) => <button key={id} type="button" aria-pressed={tab === id} onClick={() => setTab(id)}>{label}</button>)}</div>
          {tab === 'completed' ? data.completed.map(item => <div className="row list-row completed-row" key={item.id}>
            <div><strong>{topic(item)}</strong><small>{item.correct === null ? count(item.questions) : `${item.correct}/${item.questions} acertos`}</small></div>
            {data.writes && item.event && <button type="button" className="text-button"
              aria-label={`Corrigir registro de ${topic(item)}`}
              onClick={() => onStudy({id: item.topic_id, path: item.path, event: item.event})}>Corrigir</button>}
          </div>) : planned.map(item => <div className="list-row" key={item.id}>
            <div className="block-heading">
              <div><strong>{topic(item)}</strong><BlockMetadata area={item.path[0]} label={item.label}/></div>
              <small className="block-quantity">{count(item.questions)}</small>
            </div>
            {data.writes && <><BlockAction item={item} writes={data.writes} onRecord={onRecord} onStudy={onStudy}/>
              <BlockTools item={item} day={data.day} onSaved={onSaved} onStudy={onStudy} optional={tab === 'optional'}/></>}
          </div>)}
          {(tab === 'completed' ? !data.completed.length : !planned.length) && <p className="muted">
            {tab === 'pending' && hero ? 'O próximo bloco está destacado acima.' : 'Nenhum bloco neste filtro.'}
          </p>}
          {data.writes && tab === 'completed' && data.completions.length > 0 &&
            <Details title="Blocos concluídos com menos questões">{data.completions.map(row =>
              <div className="list-row row" key={row.id}>
                <span>{row.path.at(-1)}<small>{row.skipped_questions} questões dispensadas</small></span>
                <ConfirmAction title="Desfazer dispensa" confirm={() => study('day/complement/restore',
                  {day: data.day, id: row.id, token: data.planning_token})}
                  onSaved={() => onSaved('Complemento devolvido ao plano.')}>
                  <p>{row.path.at(-1)}</p>
                </ConfirmAction>
              </div>)}</Details>}
        </section>
        {data.writes && data.deferred_returns.length > 0 && <section className="card">
          <Details title="Retornos adiados hoje">{data.deferred_returns.map(row =>
            <div className="list-row row" key={row.id}>
              <span>{row.rows[0].path.at(-1)}<small>A partir de {date(row.available_from)}</small></span>
              <ConfirmAction title="Desfazer adiamento" confirm={() => study('day/return/undo',
                {day: data.day, id: row.id, token: data.planning_token})}
                onSaved={() => onSaved('Adiamento desfeito.')}>
                <p>{row.rows[0].path.at(-1)}</p>
              </ConfirmAction>
            </div>)}</Details>
        </section>}
        {(data.flashcards.length > 0 || flashcardStatus?.active || flashcardStatus?.done_today > 0) && <section className="card">
          <h2>Flashcards de hoje</h2>
          {!!data.flashcards_overdue && <p className="muted">
            {integer.format(data.flashcards_overdue)} {data.flashcards_overdue === 1 ? 'deck em atraso' : 'decks em atraso'}.
          </p>}
          {flashcardStatus?.done_today > 0 && <p className="muted">
            {integer.format(flashcardStatus.done_today)} respostas registradas hoje.
          </p>}
          {data.flashcards.length === 0 && <p className="muted">Nenhum deck pendente no plano de hoje.</p>}
          {data.flashcards.map(item => <div className="row list-row" key={item.path.join('›')}>
            <strong>{topic(item)}</strong><small>{item.count} cards</small>
          </div>)}<button className="button" onClick={() => go('cards')}>Abrir flashcards</button>
        </section>}
        {data.rplus.map(task => <section className="card" key={task.topic_id}>
          <h2>{task.missed_date ? 'Recuperação R+ · ' + date(task.missed_date) : 'Treino complementar R+'}</h2>
          <p>{task.path.at(-1)} · {count(task.questions)}</p>
          <button className="button" onClick={() => go('exams', 'rplus')}>Abrir treino R+</button>
        </section>)}
        {data.has_external_reviews && <section className="card">
          <Details title="Revisões de questões na Osler" onToggle={event => setRecoveryOpen(event.currentTarget.open)}>
            {recoveryOpen && <Recovery onSaved={onSaved}/>}
          </Details>
        </section>}
      </div>
      <aside className="stack">
        <section className="card">
          <h2>Carga de hoje</h2>
          <div className="row"><strong>{data.done} de {count(data.target)}</strong><small>{data.pending} previstas</small></div>
          {data.target > 0 && <progress value={Math.min(data.done, data.target)} max={data.target} aria-label="Progresso nas questões de hoje"/>}
          {data.target > 0 && <Details title="Como a meta foi definida">
            <small>{data.fixed_day ? 'Meta definida para esta data' : 'Meta calculada pela rotina'} · {count(data.target)}</small>
            {data.area_tasks.length > 0 && <p>{count(data.theme_capacity)} para os temas e {count(data.area_tasks.reduce((n,t) => n+t.questions,0))} de treino por área.</p>}
            {data.external_count > 0 && <p>À parte, {count(data.external_count)} de revisão na Osler.</p>}
          </Details>}
        </section>
        <OverdueCard data={data.overdue} onOpen={() => data.overdue.in_plan || data.overdue.items.some(i => i.kind !== 'review') ? go('reschedule') : setModal('overdue')}/>
        <CoverageWidget data={data.coverage} openMentor={() => go('progress', 'mentor')}/>
        <section className="card">
          <div className="row"><h2>Calendário</h2><a href={agendaPath} onClick={openAgenda} className="text-button">Abrir agenda</a></div>
          <Month month={month}/>
        </section>
      </aside>
    </div>
    {modal === 'extra' && <ExtraList day={data.day} onClose={() => setModal(null)} onSaved={onSaved}/>}
    {modal === 'goal' && <DayAdjust day={data.day} target={data.target} onClose={() => setModal(null)} onSaved={onSaved}/>}
    {modal === 'overdue' && <OverduePlanner initialIds={data.overdue.items.map(item => item.id)} canWrite={data.writes}
      onClose={() => setModal(null)} onArea={() => {setModal(null); go('exams', 'area');}}
      onSaved={() => {setModal(null); onSaved('Atrasos reagendados.');}}/>}
  </>;
}

function App() {
  const [page, setPage] = useState(route);
  const [sub, setSub] = useState(subpage);
  const [linked, setLinked] = useState(() => new URLSearchParams(location.search).get('treino'));
  const [reference, setReference] = useState(referenceMonth);
  const [theme, setTheme] = useState(() => localStorage.getItem('ritmo-theme') ||
    (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'));
  const [panel, setPanel] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(() => localStorage.getItem('ritmo-sidebar-collapsed') === 'true');
  const [data, setData] = useState(null);
  const [month, setMonth] = useState(null);
  const [error, setError] = useState('');
  const [calendarError, setCalendarError] = useState('');
  const [selectedMonth, setSelectedMonth] = useState(null);
  const [agendaDay, setAgendaDay] = useState(() => new URLSearchParams(location.search).get('dia') || '');
  const [agendaMode, setAgendaMode] = useState('month');
  const [adjust, setAdjust] = useState(null);
  const [monthError, setMonthError] = useState('');
  const [block, setBlock] = useState(null);
  const [studySelection, setStudySelection] = useState(null);
  const [activityOverdue, setActivityOverdue] = useState(null);
  const [activityExtra, setActivityExtra] = useState(null);
  const [generation, setGeneration] = useState(0);
  const [toast, setToast] = useState('');
  const menu = useRef(null);
  async function loadToday() {
    setError('');
    try {
      let next = await api('today');
      if (route() === 'today' && next.can_publish_day) {
        try {
          const saved = await request(`today/publish?day=${encodeURIComponent(next.day)}&token=${encodeURIComponent(next.planning_token)}`, {});
          next = {...next, planning_token: saved.planning_token, can_publish_day: false};
        } catch {
          next = await api('today');
        }
      }
      setData(next);
    } catch (failure) {
      setError(failure.message);
    }
  }
  function loadMonth() {setCalendarError(''); return api('agenda').then(setMonth).catch(e => setCalendarError(e.message));}
  useEffect(() => {
    if (page === 'agenda' && !month && !reference) loadMonth();
    if (page === 'today' && !data && !error) loadToday().then(() => {if (!month && !calendarError) loadMonth();});
  }, [page]);
  useEffect(() => {
    const handler = () => {
      setPage(route()); setSub(subpage()); setLinked(new URLSearchParams(location.search).get('treino'));
      setReference(referenceMonth()); setAgendaDay(new URLSearchParams(location.search).get('dia') || ''); setPanel(false);
    };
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
  }, [reference, page, month?.month, generation]);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem('ritmo-theme', theme);
  }, [theme]);
  useEffect(() => {
    localStorage.setItem('ritmo-sidebar-collapsed', String(sidebarCollapsed));
  }, [sidebarCollapsed]);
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
    move(event.currentTarget.getAttribute('href'));
  }
  function move(href) {
    if (href !== location.pathname + location.search) history.pushState(null, '', href);
    setPage(route());
    setSub(subpage());
    setLinked(new URLSearchParams(location.search).get('treino'));
    setReference(referenceMonth());
    setAgendaDay(new URLSearchParams(location.search).get('dia') || '');
    setPanel(false);
    document.querySelector('#main-content')?.focus({preventScroll: true});
    window.scrollTo(0, 0);
  }
  function go(section, tab = '', id = '') {
    const query = new URLSearchParams();
    if (tab) query.set('aba', tab);
    if (id) query.set('treino', id);
    const path = sites.find(([view]) => view === section)[1];
    move(query.size ? `${path}?${query}` : path);
  }
  function changed(message) {
    setGeneration(value => value + 1);
    setToast(message);
    if (page === 'today') loadToday();
    else setData(null);
    if (page === 'agenda' || page === 'today') loadMonth();
    else setMonth(null);
    setSelectedMonth(null);
  }
  function moveMonth(next, day = '') {
    const query = new URLSearchParams();
    if (next) query.set('mes', next);
    if (day) query.set('dia', day);
    const url = query.size ? `${agendaPath}?${query}` : agendaPath;
    history.pushState(null, '', url);
    setReference(next);
    setAgendaDay(day);
    setMonthError('');
  }
  const shownMonth = !reference || reference === month?.month.slice(0, 7) ? month
    : selectedMonth?.month.slice(0, 7) === reference ? selectedMonth : null;
  const themeLabel = theme === 'dark' ? 'Modo claro' : 'Modo escuro';
  const collapseLabel = sidebarCollapsed ? 'Expandir menu' : 'Recolher menu';
  const updatingData = page === 'settings' && sub === 'data';
  const activityActions = {generation, onStudy:setStudySelection, onArea:() => go('exams', 'area'),
    onOpenCards:() => go('cards'), onExams:() => go('exams', 'schedule'), onOverdue:(ids, writes) => setActivityOverdue({ids, writes}),
    onAdd:(day, item) => setActivityExtra({day,item})};
  return <>
    <a className="skip" href="#main-content">Ir para o conteúdo</a>
    <div className="mobile">
      <button ref={menu} className="button" aria-expanded={panel} aria-controls="sidebar"
        onKeyDown={closeMenu} onClick={() => setPanel(!panel)}>{panel ? 'Fechar' : 'Menu'}</button>
      <strong>Ritmo R1</strong>
    </div>
    {panel && <div className="nav-overlay" onClick={() => {setPanel(false); menu.current?.focus();}} aria-hidden="true"/>}
    <nav id="sidebar" className={`${panel ? 'open' : ''} ${sidebarCollapsed ? 'collapsed' : ''}`} aria-label="Navegação" onKeyDown={closeMenu}>
      <a className="brand" href={todayPath} onClick={navigate} aria-label="Ritmo R1" title={sidebarCollapsed ? 'Ritmo R1' : undefined}>
        <span className="brand-mark" aria-hidden="true"/><span className="sidebar-text">Ritmo R1</span>
      </a>
      <span className="nav-label">Estudo</span>
      {sites.slice(0, 4).map(([id, path, label]) => <NavItem key={id} {...{id, path, label}} current={page === id} onClick={navigate} collapsed={sidebarCollapsed}/>)}
      <span className="nav-label">Ferramentas</span>
      {sites.slice(4).map(([id, path, label]) => <NavItem key={id} {...{id, path, label}} current={page === id && !updatingData} onClick={navigate} collapsed={sidebarCollapsed}/>)}
      <NavItem id="update" path={settingsPath + '?aba=data'} label="Atualizar dados" current={updatingData}
        onClick={navigate} collapsed={sidebarCollapsed}/>
      <div className="sidebar-footer">
        <button type="button" className="sidebar-action sidebar-collapse" aria-label={collapseLabel}
          title={collapseLabel} aria-expanded={!sidebarCollapsed} aria-controls="sidebar"
          onClick={() => setSidebarCollapsed(value => !value)}>
          <NavIcon id={sidebarCollapsed ? 'expand' : 'collapse'}/><span className="sidebar-text">{collapseLabel}</span>
        </button>
        <button type="button" className="sidebar-action theme" aria-label={themeLabel} title={themeLabel}
          onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}>
          <NavIcon id={theme === 'dark' ? 'sun' : 'moon'}/><span className="sidebar-text">{themeLabel}</span>
        </button>
      </div>
    </nav>
    <main id="main-content" tabIndex={-1}>
      {page === 'agenda' ? <>
        <header><h1>Agenda</h1></header>
        <section className="card agenda">
          {monthError ? <p role="alert">{monthError} <button className="button" onClick={() => moveMonth('')}>Voltar ao mês atual</button></p>
            : calendarError && !reference ? <p role="alert">{calendarError} <button className="button" onClick={loadMonth}>Tentar novamente</button></p>
            : <Month key={`${shownMonth?.month}:${agendaDay}`} month={shownMonth} large moveMonth={moveMonth}
              referenceDay={agendaDay} mode={agendaMode} onModeChange={setAgendaMode} onAdjust={shownMonth?.writes ? setAdjust : null}
              onOpenToday={() => go('today')} onOpenRPlus={() => go('exams', 'rplus')} activityActions={activityActions}/>}
        </section>
        <div className="agenda-tools"><Replanning onSaved={changed} onExams={() => go('exams', 'schedule')}/></div>
      </> : page === 'exams' ? <Exams key={`${sub}:${linked || ''}`} initialTab={sub || 'results'} linkedArea={linked} onSaved={changed}/>
        : page === 'progress' ? <Progress key={sub} initialTab={sub || 'history'} onSaved={changed} go={go} {...activityActions}/>
        : page === 'cards' ? <Flashcards onSaved={changed}/>
        : page === 'reschedule' ? <Rescheduler onSaved={changed} go={go}/>
        : page === 'settings' ? <Settings section={sub || 'routine'}
          onSectionChange={tab => go('settings', tab === 'routine' ? '' : tab)} onSaved={changed}/>
        : error ? <p role="alert">{error} <button className="button" onClick={loadToday}>Tentar novamente</button></p>
        : data ? <>
          <Today data={data} month={month} openAgenda={navigate} onRecord={setBlock} onStudy={setStudySelection} onSaved={changed} go={go}/>
          {calendarError && <p role="alert">{calendarError} <button className="button" onClick={loadMonth}>Recarregar calendário</button></p>}
        </> : <p role="status">Carregando seu plano…</p>}
    </main>
    {block && <Register block={block} day={data.day} onClose={() => setBlock(null)} onNote={changed} onSaved={next => {
      setData(next); setToast('Resultado salvo.'); loadMonth();
    }}/>}
    {studySelection && <StudyRecord selection={studySelection} onClose={() => setStudySelection(null)} onSaved={changed}/>}
    {activityOverdue && <OverduePlanner initialIds={activityOverdue.ids} canWrite={activityOverdue.writes}
      onClose={() => setActivityOverdue(null)} onArea={() => {setActivityOverdue(null); go('exams','area');}}
      onSaved={() => {setActivityOverdue(null); changed('Atrasos reagendados.');}}/>}
    {activityExtra && <ExtraList day={activityExtra.day} initialTopic={activityExtra.item.topic_id}
      initialQuestions={activityExtra.item.remaining} onClose={() => setActivityExtra(null)} onSaved={changed}/>}
    {adjust && <DayAdjust day={adjust} onClose={() => setAdjust(null)} onSaved={changed}/>}
    {toast && <div className="toast" role="status">{toast}</div>}
  </>;
}

createRoot(document.getElementById('root')).render(<App/>);
