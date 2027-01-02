import React, {useState} from 'react';
import {Button, Field, Load, Modal, ReviewForm, Toggle, study, useResource} from './study-ui.jsx';

const shortDate = value => value.slice(5).split('-').reverse().join('/');
const metadata = item => item.kind === 'mock' ? 'Sem resultado registrado'
  : item.kind === 'rplus' ? `R+ · ${item.quantity} questões · sem registro`
  : `${item.label} · ${item.path[0]}`;

const recoveryLabel = item => item.recovery_date ? `Recuperação em ${shortDate(item.recovery_date)}` : 'Sem nova data';

export function OverdueCard({data, onOpen}) {
  if (!data?.items.length) return null;
  return <section className="card overdue-card" aria-labelledby="overdue-title">
    <div className="row">
      <h2 id="overdue-title">Em atraso</h2>
      <Button className="text-button overdue-open" aria-label="Reagendar atrasos" onClick={onOpen}>Reagendar</Button>
    </div>
    {!!data.in_plan && <small>{data.in_plan} {data.in_plan === 1 ? 'tema já incluído' : 'temas já incluídos'} no plano de hoje</small>}
    <ul className="overdue-list">
      {data.items.map(item => <li className="block-heading" key={item.id}>
        <div><strong>{item.path.at(-1)}</strong><small>{metadata(item)}</small>
          {item.kind === 'area' && <small>{recoveryLabel(item)}</small>}
          {item.kind === 'review' && item.recovery_date && <small>No plano de hoje</small>}</div>
        <time className="block-quantity" dateTime={item.due}>{shortDate(item.due)}</time>
      </li>)}
    </ul>
    {data.total > data.items.length && <small>Mostrando {data.items.length} de {data.total}</small>}
  </section>;
}

export function OverduePlanner({initialIds, canWrite, onClose, onSaved, onArea}) {
  const resource = useResource('overdue');
  const [busy, setBusy] = useState(false);
  return <Modal title="Reagendar atrasos" onClose={onClose} busy={busy}>
    <Load resource={resource}>{data => {
      const area = data.items.filter(item => item.kind === 'area');
      const reviews = data.items.filter(item => item.kind !== 'area');
      return data.items.length ? <div className="stack">
        {area.length > 0 && <section>
          <div className="row"><h3>Treinos por área em atraso</h3>
            <Button className="text-button" onClick={onArea} disabled={busy}>Abrir treinos</Button></div>
          <ul className="overdue-list overdue-scroll">
            {area.map(item => <li className="block-heading" key={item.id}>
              <div><strong>{item.path.join(' · ')}</strong><small>{recoveryLabel(item)}</small></div>
              <time className="block-quantity" dateTime={item.due}>{shortDate(item.due)}</time>
            </li>)}
          </ul>
        </section>}
        {reviews.length > 0 && <OverdueForm data={{...data, items: reviews}} initialIds={initialIds}
          canWrite={canWrite} onBusy={setBusy} onSaved={onSaved}/>}
      </div> : <p>Nenhuma pendência em atraso para reagendar.</p>;
    }}</Load>
  </Modal>;
}

function OverdueForm({data, initialIds, canWrite, onBusy, onSaved}) {
  const [canApply, setCanApply] = useState(false);
  return <ReviewForm prepare={async form => {
    const selected = form.getAll('activity');
    if (!selected.length) throw new Error('Selecione pelo menos uma pendência.');
    const preview = await study('overdue/preview', {start: form.get('start'), selected});
    setCanApply(preview.entries.some(item => item.date));
    return preview;
  }} save={preview => study('overdue/apply', {preview: preview.preview})}
    summary={preview => <>
      <p className="muted">Datas sugeridas dentro da carga atual até {shortDate(preview.end)}.</p>
      <ul className="overdue-list overdue-scroll">
        {preview.entries.map(item => <li className="block-heading" key={item.id}>
          <div><strong>{item.path.at(-1)}</strong><small>{metadata(item)} · Vencia em {shortDate(item.due)}</small></div>
          {item.date ? <time dateTime={item.date}>{shortDate(item.date)}</time> : <small>Sem vaga</small>}
        </li>)}
      </ul>
    </>} onSaved={onSaved} onBusy={onBusy} disabled={!canWrite || data.earliest > data.last}
    disableConfirm={!canApply} reviewLabel="Ver prévia" label="Confirmar reagendamento">
    <Field label="Reagendar a partir de" name="start" type="date" min={data.earliest} max={data.last}
      defaultValue={data.earliest} required/>
    <div className="overdue-list overdue-scroll" role="group" aria-label="Pendências para reagendar">
      {data.items.map(item => <Toggle key={item.id} name="activity" value={item.id} defaultChecked={initialIds.includes(item.id)}
        label={<span><strong>{item.path.at(-1)}</strong><small>{metadata(item)} · {shortDate(item.due)}</small></span>}/>)}
    </div>
  </ReviewForm>;
}
