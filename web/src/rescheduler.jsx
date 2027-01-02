import React, {useState} from 'react';
import {Button, Details, ErrorMessage, Field, Load, Modal, Toggle, dayLabel, study, useResource} from './study-ui.jsx';

const sum = (rows, key = 'quantity') => rows.reduce((n, row) => n + row[key], 0);
const shortDate = date => dayLabel(date).slice(0, 5);
const count = (n, one, many) => n + ' ' + (n === 1 ? one : many);
const questions = n => count(n, 'questão', 'questões');
const cards = n => count(n, 'card', 'cards');
const title = i => i.kind === 'area' ? i.path.join(' · ') : i.kind === 'rplus' ? 'R+ · ' + i.path.at(-1) : i.path.at(-1);
const volume = i => i.kind === 'mock' ? 'Dia de simulado' : i.planned ? cards(i.planned) : questions(i.quantity);

export function Rescheduler({onSaved, go}) {
  const resource = useResource('rescheduler');
  return <>
    <header><div><h1>Reagendador</h1><small>Escolha as pendências e confira as novas datas.</small></div></header>
    <Load resource={resource}>{data => <Planner key={data.day + data.token} data={data} go={go} refresh={resource.refresh}
      saved={() => {resource.refresh(); onSaved('Programação atualizada.');}}/>}</Load>
  </>;
}

function Planner({data, go, refresh, saved}) {
  const {reviews, decks, trainings} = data;
  const [sessions, setSessions] = useState([]);
  const open = reviews.filter(i => !i.recovery_date);
  const today = reviews.filter(i => i.recovery_date);
  const [ids, setIds] = useState(() => open.map(i => i.id));
  const [start, setStart] = useState(data.earliest);
  const [include, setInclude] = useState(decks.length > 0);
  const [preserve, setPreserve] = useState(true);
  const [preview, setPreview] = useState(null);
  const [extra, setExtra] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const selected = reviews.filter(r => ids.includes(r.id));
  const allowed = ids.length || sessions.length || include;
  async function send(apply) {
    setError(''); setBusy(true);
    try {
      if (apply) {
        await study('rescheduler/apply', {preview: preview.preview});
        setPreview(null); saved();
      } else {
        setPreview(await study('rescheduler/preview', {
          token: data.token, selected: ids, trainings: sessions, start, cards: include, preserve_dates: preserve,
        }));
      }
    } catch (e) {setError(e.message);}
    finally {setBusy(false);}
  }
  async function addToday() {
    setError(''); setBusy(true);
    try {
      await study('rescheduler/today', {day:data.day, topic_id:extra.topic_id, token:data.token});
      setExtra(null); saved();
    } catch (e) {setError(e.message);}
    finally {setBusy(false);}
  }
  function close() {setPreview(null); setExtra(null); setError('');}
  return <div className="stack scheduler">
    <div className="schedule-pair">
      <section className="card">
        <div className="row"><h2>Questões</h2><span className="schedule-total">{count(reviews.length, 'tema', 'temas')}</span></div>
        {reviews.length ? <>
          {[[open, 'Sem nova data'], [today, 'Já no plano de hoje']].map(([group, label]) => group.length > 0 &&
          <div key={label} className="recovery-group">
            <div className="row"><strong>{label} · {group.length}</strong>
              <Button className="text-button" disabled={busy} onClick={() => setIds(group.every(i => ids.includes(i.id))
                ? ids.filter(id => !group.some(i => i.id === id)) : [...new Set([...ids, ...group.map(i => i.id)])])}>
                {group.every(i => ids.includes(i.id)) ? 'Limpar seleção' : 'Selecionar todos'}</Button></div>
            {group === today && <small>Marque só os temas que quer tirar de hoje e passar para outra data.</small>}
            <div className="schedule-list">
            {group.map(item => <div key={item.id} className="recovery-topic"><Toggle checked={ids.includes(item.id)} disabled={busy}
              onChange={e => setIds(e.target.checked ? [...ids, item.id] : ids.filter(id => id !== item.id))}
              label={<span><strong>{item.path.at(-1)}</strong>
                <small>{item.label} · {shortDate(item.due)} · {questions(item.quantity)}
                  {item.recovery_date && item.today_quantity !== item.quantity && ' · ' + item.today_quantity + ' hoje'}</small></span>}/>
              {group === open && data.writes && data.can_add_today &&
                <Button className="text-button" disabled={busy} aria-label={'Adicionar hoje como extra · '+title(item)}
                  onClick={() => {setExtra(item); setError('');}}>+ Hoje</Button>}
            </div>)}
            </div>
          </div>)}
        </> : <p className="muted">Nenhum tema em atraso.</p>}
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
    <section className="card session-recovery">
      <div className="row"><h2>Simulados e treinos</h2>
        <Button className="text-button" onClick={() => go('exams','results')}>Abrir provas</Button></div>
      {trainings.length ? <>
        <p className="muted">Sem resultado registrado. Selecione o que quer reagendar.</p>
        <div className="schedule-list">{trainings.map(i =>
          <Toggle key={i.id} disabled={busy} checked={sessions.includes(i.id)}
            onChange={e => setSessions(e.target.checked ? [...sessions, i.id] : sessions.filter(id => id !== i.id))}
            label={<span><strong>{title(i)}</strong>
              <small>{dayLabel(i.due)} · {i.kind === 'area' && 'Treino por área · '}{volume(i)}
                {i.recovery_date && ' · Previsto para ' + (i.recovery_date === data.day ? 'hoje' : dayLabel(i.recovery_date))}</small>
            </span>}/>)}</div>
      </> : <p className="muted">Nenhum simulado ou treino em atraso.</p>}
    </section>
    <section className="card stack">
      <Details title="Critérios e preferências">
        <p className="muted">Reforços de prova e revisões urgentes têm preferência. A distribuição considera atraso, incidência, desempenho, vagas e espaço para temas novos.</p>
        {!!(ids.length || sessions.length) && <Field label="Buscar vagas a partir de" type="date" min={data.earliest} max={data.last}
          value={start} disabled={busy} onChange={e => setStart(e.target.value)}/>}
        {include && <>
          <Toggle checked={preserve} disabled={busy} onChange={e => setPreserve(e.target.checked)}
            label="Manter as datas já reservadas de flashcards"/>
          <small>{preserve ? 'Os atrasos entram nas vagas livres antes dos demais decks.' : 'Todos os decks futuros podem mudar de data conforme dificuldade, incidência e tempo de espera.'}</small>
        </>}
        <small>Até 90 dias para questões e 28 para flashcards, dentro dos limites da rotina. Dias protegidos ficam livres. As datas das revisões flexíveis podem mudar com novos registros.</small>
      </Details>
      <div className="row schedule-footer">
        <div><strong>{allowed ? [ids.length ? questions(sum(selected)) : '', include ? 'Fila de flashcards' : '', sessions.length ? count(sessions.length,'sessão','sessões') : ''].filter(Boolean).join(' · ') : 'Nenhum atraso selecionado'}</strong>
          <small>{data.writes ? 'Confira as datas antes de confirmar.' : 'Modo de consulta.'}</small></div>
        <Button primary disabled={busy || !allowed || !data.writes || (!!(ids.length || sessions.length) && (!start || start < data.earliest || start > data.last))}
          onClick={() => send(false)}>{busy && !preview ? 'Calculando…' : 'Ver prévia'}</Button>
      </div>
      {!preview && !extra && error && <div role="alert"><ErrorMessage>{error}</ErrorMessage>
        <Button className="text-button" onClick={refresh}>Atualizar pendências</Button></div>}
    </section>
    {extra && <Modal title="Adicionar como extra hoje?" onClose={close} busy={busy}>
      <div className="stack">
        <strong>{title(extra)} · {questions(extra.quantity)}</strong>
        <p>O plano passa de {data.today_volume} para {questions(data.today_volume + extra.quantity)}. Todos os blocos atuais permanecem, mesmo acima da meta.</p>
        <small>Só este tema será adicionado. As outras pendências continuam no Reagendador.</small>
        <ErrorMessage>{error}</ErrorMessage>
        <div className="actions"><Button disabled={busy} onClick={close}>Cancelar</Button>
          <Button primary disabled={busy} onClick={addToday}>{busy ? 'Adicionando…' : 'Adicionar hoje'}</Button></div>
      </div>
    </Modal>}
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
  const rows = [...plan.trainings, ...plan.reviews, ...plan.moves];
  const pending = rows.filter(i => !i.date);
  const dates = [...new Set(rows.filter(i => i.date).map(i => i.date))].sort();
  return <div className="stack schedule-preview">
    <p className="muted">{count(rows.length - pending.length, 'pendência com data', 'pendências com data')}</p>
    {plan.reviews.some(i => i.date && i.recovery_date) &&
      <p className="notice">Só os temas de hoje com nova data sairão do plano. Os demais ficam como estão.</p>}
    {plan.trainings.some(i => i.date && i.recovery_date === plan.day) &&
      <p className="notice">O treino selecionado sairá de hoje. Os outros blocos continuam no plano.</p>}
    {plan.trainings.some(i => i.date && i.kind === 'rplus') && <small>O R+ usa uma vaga da rotina semanal, sem aumentar a meta de acesso direto.</small>}
    {plan.trainings.some(i => i.date && i.kind === 'mock') && <small>O dia do simulado ficará reservado para a prova. A distribuição dos blocos flexíveis pode mudar.</small>}
    {pending.length > 0 && <div className="notice">
      <strong>Sem vaga no período</strong>
      {pending.map(i => <div key={i.id || i.topic_id}>{title(i)} · {shortDate(i.due)} · {volume(i)}</div>)}
      {pending.some(i => i.kind === 'rplus') && <small>Confira em Provas se o R+ está ativo e se há uma vaga dentro do limite diário nas próximas 12 semanas.</small>}
    </div>}
    <div className="schedule-list">
      {dates.map(date => <section key={date}>
        <strong>{dayLabel(date)}{date === plan.day && ' · já previsto'}</strong>
        {rows.filter(i => i.date === date).map(i => <div key={i.id || 'card'+i.topic_id} className="row">
          <span>{title(i)}<small>De {shortDate(i.due)}{i.kind === 'review' && i.recovery_date && i.date && ' · Sai de hoje'}{i.replaces && ' · Usa a vaga de ' + i.replaces}</small></span>
          <small>{volume(i)}</small>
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
