import React, {useState} from 'react';
import {
  Choose, ConfirmAction, Details, Field, Load, Metrics, Modal, NumberField, PageTable,
  ReviewForm, Toggle, dayLabel, labelPath, num, study, useResource,
} from './study-ui.jsx';

const defaults = {daily:500, min_answers:30, min_accuracy:85, min_cards:20};
const criteriaFields = [
  ['min_answers','Mínimo de questões respondidas',100000],
  ['min_accuracy','Acerto mínimo registrado (%)',100],
  ['min_cards','Mínimo de cartões estudados',100000],
  ['daily','Referência diária de revisões',100000],
];
const decisionLabels = {
  aplicado:'Redução seletiva registrada', manter:'Manter na revisão', reabrir:'Devolvido à lista',
  estender:'Reavaliação prorrogada', reativado:'Reativado manualmente',
};

export function DocumentReduction({onSaved}) {
  const [criteria, setCriteria] = useState(defaults);
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState(null);
  const query = new URLSearchParams(criteria);
  const resource = useResource(open ? `reduction/documents?${query}` : null);
  function saved(message) {resource.refresh(); onSaved(message);}
  return <Details title="Triagem anterior por PDF" onToggle={e => setOpen(e.currentTarget.open)}>
    {open && <Load resource={resource}>{data => <div className="stack">
      <p className="muted">Os PDFs orientam a conferência. A suspensão e a reativação continuam manuais.</p>
      <Metrics items={[[ 'Temas para avaliar', data.triage.length ],
        ['Reduções registradas', data.applied_topics], ['Temas mantidos', data.kept_topics]]}/>
      <Details title="Ajustar critérios da triagem">
        <form className="study-form" onSubmit={event => {
          event.preventDefault();
          const fields = new FormData(event.currentTarget);
          setCriteria(Object.fromEntries(criteriaFields.map(([key]) => [key, num(fields, key)])));
        }}>
          <div className="fields">{criteriaFields.map(([key, label, max]) => <NumberField key={key} name={key}
            label={label} min={1} max={max} defaultValue={criteria[key]} required/>)}</div>
          <button type="submit" className="button">Atualizar triagem</button>
        </form>
      </Details>
      {data.triage.length > 0 ? <>
        <a className="text-button" href={`/api/study/reduction/documents?${query}&format=csv`}>Baixar triagem CSV</a>
        <ReviewForm prepare={f => ({...data.criteria, day:data.day, signature:data.signature, expected_id:data.event_id,
          topic_ids:f.getAll('topic'), kind:f.get('kind')})} save={p => study('reduction/documents', p)}
          summary={p => <p>{p.topic_ids.length} temas · {decisionLabels[p.kind]}</p>}
          label="Salvar decisão" onSaved={() => saved('Decisão da triagem registrada.')}>
          <PageTable rows={data.triage} columns={[[ 'Tema', r => <Toggle name="topic" value={r.topic_id} label={labelPath(r.path)}/> ],
            ['Respondidas no PDF', r => r.answered_pdf], ['Acerto no PDF', r => r.accuracy_pdf],
            ['Cartões estudados', r => r.studied_cards], ['Ação indicada', r => r.action]]}/>
          <Choose label="Decisão" name="kind" options={[[ 'aplicado','Já fiz redução seletiva' ], ['manter','Mantive na revisão']]}/>
        </ReviewForm>
      </> : <p className="muted">Nenhum tema atende a estes critérios. Confira os relatórios de questões e flashcards na Biblioteca.</p>}
      {Object.keys(data.latest).length > 0 && <Details title="Decisões registradas">
        <PageTable rows={Object.values(data.latest)} columns={[[ 'Tema', r => labelPath(r.topic.path) ],
          ['Estado', r => decisionLabels[r.kind]], ['Ação', r => r.kind !== 'reabrir' &&
            <ConfirmAction title="Voltar à lista" confirm={() => study('reduction/documents',
              {...data.criteria, kind:'reabrir', topic_ids:[r.topic.topic_id], day:data.day,
                signature:data.signature, expected_id:data.event_id})}
              onSaved={() => saved('Tema devolvido à triagem.')}>
              <p>{labelPath(r.topic.path)}</p>
            </ConfirmAction>]]}/>
      </Details>}
      <Details title="Carga de revisões informada">
        {data.comparison ? <>
          <small>Consulta de {dayLabel(data.workload.observed_date)} · {data.workload.count} revisões em {data.workload.horizon_days} dias</small>
          <Metrics items={[[ 'Média diária', Math.round(data.comparison.average) ], ['Referência diária', data.comparison.daily_limit ],
            ['Diferença no período', data.comparison.needed_reviews]]}/>
        </> : <p className="muted">Adicione uma medição de revisões na simulação da Agenda para comparar a carga.</p>}
      </Details>
      <Details title="Avaliações e checklists anteriores">
        <PageTable rows={data.candidates} columns={[[ 'Tema', r => labelPath(r.path) ], ['Classificação', r => r.category],
          ['Cartões', r => r.cards], ['Ações', r => r.batch_id
            ? <a className="text-button" href={`/ajustes?aba=library&lote=${r.batch_id}`}>Abrir checklist</a>
            : <button type="button" className="button" onClick={() => setDraft(r)}>Preparar checklist</button>]]}/>
      </Details>
      {draft && <Modal title="Preparar checklist" onClose={() => setDraft(null)}>
        <p>{labelPath(draft.path)}</p>
        <ReviewForm prepare={f => ({...data.sources, day:data.day, row_ids:[draft.row_id], name:f.get('name'), note:f.get('note')})}
          save={p => study('reports/checklists', p)} summary={p => <p>{p.name} · 1 tema</p>}
          label="Criar checklist" onCancel={() => setDraft(null)}
          onSaved={() => {setDraft(null); saved('Checklist de conferência criado.');}}>
          <Field label="Nome" name="name" maxLength={200} defaultValue={draft.path.at(-1)} required/>
          <Field label="Justificativa" name="note" maxLength={1000} required/>
        </ReviewForm>
      </Modal>}
    </div>}</Load>}
  </Details>;
}
