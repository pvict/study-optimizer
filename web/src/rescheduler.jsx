import React, {useState} from 'react';
import {Button, Details, ErrorMessage, Field, Load, Modal, Toggle, dayLabel, study, useResource} from './study-ui.jsx';

const sum = (rows, key = 'quantity') => rows.reduce((n, row) => n + row[key], 0);
const shortDate = date => dayLabel(date).slice(0, 5);
const count = (n, one, many) => n + ' ' + (n === 1 ? one : many);
const questions = n => count(n, 'questão', 'questões');
const cards = n => count(n, 'card', 'cards');

export function Rescheduler({onSaved, go}) {
  const resource = useResource('rescheduler');
  return <>
    <header><div><h1>Reagendador</h1><small>Distribua os atrasos sem alterar o plano de hoje.</small></div></header>
    <Load resource={resource}>{data => <Planner data={data} go={go} refresh={resource.refresh}
      saved={() => {resource.refresh(); onSaved('Programação atualizada.');}}/>}</Load>
  </>;
}

function Planner({data, go, refresh, saved}) {
  const {reviews, decks, areas} = data;
  const [ids, setIds] = useState(reviews.map(i => i.id));
  const [start, setStart] = useState(data.earliest);
  const [include, setInclude] = useState(decks.length > 0);
  const [preserve, setPreserve] = useState(true);
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const selected = reviews.filter(r => ids.includes(r.id));
  const allowed = ids.length || include;
  async function send(apply) {
    setError(''); setBusy(true);
    try {
      if (apply) {
        await study('rescheduler/apply', {preview: preview.preview});
        setPreview(null); saved();
      } else {
        setPreview(await study('rescheduler/preview', {
          token: data.token, selected: ids, start, cards: include, preserve_dates: preserve,
        }));
      }
    } catch (e) {setError(e.message);}
    finally {setBusy(false);}
  }
  function close() {setPreview(null); setError('');}
  return <div className="stack scheduler">
    <div className="schedule-pair">
      <section className="card">
        <div className="row"><h2>Questões</h2><span className="schedule-total">{questions(sum(reviews))}</span></div>
        {reviews.length ? <>
          <div className="row"><small>Seleção · {ids.length} de {reviews.length}</small>
            <Button className="text-button" disabled={busy} onClick={() => setIds(ids.length ? [] : reviews.map(r => r.id))}>
              {ids.length ? 'Limpar seleção' : 'Selecionar todos'}</Button></div>
          <div className="schedule-list">
            {reviews.map(item => <Toggle key={item.id} checked={ids.includes(item.id)} disabled={busy}
              onChange={e => setIds(e.target.checked ? [...ids, item.id] : ids.filter(id => id !== item.id))}
              label={<span><strong>{item.path.at(-1)}</strong>
                <small>{item.label} · {questions(item.quantity)} · {shortDate(item.due)}</small></span>}/>)}
          </div>
        </> : <p className="muted">Nenhuma revisão sem nova data.</p>}
      </section>
      <section className="card">
        <div className="row"><h2>Flashcards</h2><span className="schedule-total">{cards(sum(decks))}</span></div>
        {data.cards_available && <Toggle checked={include} disabled={busy} onChange={e => setInclude(e.target.checked)}
          label={decks.length ? 'Incluir os decks atrasados' : 'Organizar os próximos 28 dias'}/>}
        {decks.length ? <div className="schedule-list">
          {decks.map(i => <div key={i.path.join('›')}><strong>{i.path.at(-1)}</strong>
            <small>{cards(i.quantity)} · {shortDate(i.due)}</small></div>)}
        </div> : <p className="muted">Nenhum deck em atraso.</p>}
        {include && <small>Decks inteiros nos próximos 28 dias. {preserve ? 'Datas futuras preservadas.' : 'As datas futuras podem mudar.'}</small>}
        {!data.cards_available && <Button className="text-button" onClick={() => go('cards')}>Abrir flashcards</Button>}
      </section>
    </div>
    {areas.length > 0 && <section className="card">
      <div className="row"><h2>Treinos por área</h2><Button onClick={() => go('exams','area')}>Abrir treinos</Button></div>
      {areas.map(i => <div className="row" key={i.id}><strong>{i.path.join(' · ')}</strong>
        <small>{i.recovery_date ? 'Reservado em ' + dayLabel(i.recovery_date) : 'Reagende em Provas'}</small></div>)}
    </section>}
    <section className="card stack">
      <Details title="Critérios e preferências">
        <p className="muted">Reforços de prova e revisões urgentes têm preferência. A distribuição considera atraso, incidência, desempenho, vagas e espaço para temas novos.</p>
        {!!ids.length && <Field label="Iniciar as questões em" type="date" min={data.earliest} max={data.last}
          value={start} disabled={busy} onChange={e => setStart(e.target.value)}/>}
        {include && <>
          <Toggle checked={preserve} disabled={busy} onChange={e => setPreserve(e.target.checked)}
            label="Manter as datas já reservadas de flashcards"/>
          <small>{preserve ? 'Os atrasos entram nas vagas livres antes dos demais decks.' : 'Todos os decks futuros podem mudar de data conforme dificuldade, incidência e tempo de espera.'}</small>
        </>}
        <small>Até 90 dias para questões e 28 para flashcards, dentro dos limites da rotina. Dias protegidos ficam livres. As datas das revisões flexíveis podem mudar com novos registros.</small>
      </Details>
      <div className="row schedule-footer">
        <div><strong>{allowed ? [ids.length ? questions(sum(selected)) : '', include ? 'Fila de flashcards' : ''].filter(Boolean).join(' · ') : 'Nenhum atraso selecionado'}</strong>
          <small>{data.writes ? 'Confira as datas antes de confirmar.' : 'Modo de consulta.'}</small></div>
        <Button primary disabled={busy || !allowed || !data.writes || (!!ids.length && (!start || start < data.earliest || start > data.last))}
          onClick={() => send(false)}>{busy && !preview ? 'Calculando…' : 'Ver prévia'}</Button>
      </div>
      {!preview && error && <div role="alert"><ErrorMessage>{error}</ErrorMessage>
        <Button className="text-button" onClick={refresh}>Atualizar pendências</Button></div>}
    </section>
    {preview && <Modal title="Conferir distribuição" onClose={close} busy={busy}>
      <SchedulePreview plan={preview} include={include}/>
      <ErrorMessage>{error}</ErrorMessage>
      <div className="actions">
        <Button disabled={busy} onClick={close}>Voltar</Button>
        {error ? <Button onClick={refresh}>Atualizar pendências</Button>
          : <Button primary disabled={busy || !preview.can_apply} onClick={() => send(true)}>
            {busy ? 'Salvando…' : 'Confirmar reagendamento'}</Button>}
      </div>
    </Modal>}
  </div>;
}

function SchedulePreview({plan, include}) {
  const rows = [...plan.reviews, ...plan.moves];
  const pending = rows.filter(i => !i.date);
  const dates = [...new Set(rows.filter(i => i.date).map(i => i.date))].sort();
  return <div className="stack schedule-preview">
    <p className="muted">{count(rows.length - pending.length, 'pendência com data', 'pendências com data')} · Hoje preservado</p>
    {pending.length > 0 && <div className="notice">
      <strong>Continuam sem vaga</strong>
      {pending.map(i => <div key={i.topic_id}>{i.path.at(-1)} · {i.planned ? cards(i.planned) : questions(i.quantity)}</div>)}
    </div>}
    <div className="schedule-list">
      {dates.map(date => <section key={date}>
        <strong>{dayLabel(date)}{date === plan.day && ' · já previsto'}</strong>
        {rows.filter(i => i.date === date).map(i => <div key={(i.id || 'card') + i.topic_id} className="row">
          <span>{i.path.at(-1)}<small>De {shortDate(i.due)}</small></span>
          <small>{i.planned ? cards(i.planned) : questions(i.quantity)}</small>
        </div>)}
      </section>)}
    </div>
    {include && (plan.schedule.length ? <Details title={'Fila completa de flashcards até ' + dayLabel(plan.cards_end)}>
      {plan.schedule.map(r => <div key={r.date}><div className="row"><strong>{dayLabel(r.date)}</strong><small>{cards(sum(r.items, 'planned'))}</small></div>
        <small>{r.items.map(i => i.path.at(-1)).join(' · ')}</small></div>)}
      <small>{plan.unassigned} decks permanecem na fila fora desta janela.</small>
    </Details> : <p className="notice">Nenhum deck cabe na janela. A programação de cards será mantida.</p>)}
    <small>{plan.reviews.length > 0 && 'As datas das questões são previsões. '}Só os itens com vaga serão reagendados.</small>
  </div>;
}
