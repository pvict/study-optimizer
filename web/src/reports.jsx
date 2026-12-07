import React, {useState} from 'react';
import {TrendChart} from './study-chart.jsx';
import {
  Button, Choose, ConfirmAction, Details, ErrorMessage, Field, Load, Metrics, Modal, NumberField, PageTable, Pager,
  ReviewForm, Tabs, Toggle, dayLabel, fold, labelPath, num, opt, optionalNum, study, useResource,
} from './study-ui.jsx';

export function ReportTools({sources, onSaved}) {
  const [tab, setTab] = useState(() => new URLSearchParams(location.search).has('lote') ? 'checklist' : 'matching');
  const [qbank, setQbank] = useState('');
  const [flashcards, setFlashcards] = useState('');
  const dates = useResource('planner/import');
  const available = kind => sources.filter(row => row.kind === kind && row.complete && !row.duplicate_of)
    .map(row => [row.file_sha256, `${dayLabel(row.report_date)} · ${row.filename}`]);
  const pair = {qbank: qbank || available('qbank')[0]?.[0], flashcards: flashcards || available('flashcards')[0]?.[0]};
  const ready = pair.qbank && pair.flashcards;
  return <div className="stack">
    <Tabs label="Ferramentas de relatórios" value={tab} onChange={setTab} items={[
      ['matching','Cruzamento'], ['classification','Classificação'], ['dashboard','Visão geral'], ['compare','Comparar capturas'],
      ['checklist','Checklists'], ['audit','Auditoria'],
    ]}/>
    {['matching','classification','dashboard'].includes(tab) && (ready ? <div className="fields">
      <Choose label="Relatório Qbank" options={available('qbank')} value={pair.qbank} onChange={e => setQbank(e.target.value)}/>
      <Choose label="Relatório de flashcards" options={available('flashcards')} value={pair.flashcards} onChange={e => setFlashcards(e.target.value)}/>
    </div> : <p className="muted">Importe um relatório completo de Qbank e um de flashcards para comparar os temas.</p>)}
    {tab === 'matching' && ready && <Matching key={pair.qbank + pair.flashcards} pair={pair} onSaved={onSaved}/>}
    {tab === 'classification' && ready && <Load resource={dates}>{data => <Classification key={pair.qbank + pair.flashcards}
      pair={pair} today={data.day} onSaved={onSaved}/>}</Load>}
    {tab === 'dashboard' && ready && <ReportDashboard pair={pair}/>}
    {tab === 'compare' && <Compare sources={sources}/>}
    {tab === 'checklist' && <Checklists onSaved={onSaved}/>}
    {tab === 'audit' && <Audit/>}
  </div>;
}

function ReportDashboard({pair}) {
  const resource = useResource(`reports/dashboard?${new URLSearchParams(pair)}`);
  return <Load resource={resource}>{data => <div className="stack">
    <Metrics items={[[ 'Questões respondidas no PDF', data.qbank.studied ?? '—' ],
      ['Flashcards estudados no PDF', data.flashcards.studied ?? '—'],
      ['Reavaliações de checklist', data.reevaluation_due]]}/>
    <PageTable rows={data.areas} columns={[[ 'Área', r => r.area ], ['Questões respondidas', r => r.qbank_studied ],
      ['Acerto PDF', r => r.qbank_metric], ['Flashcards estudados', r => r.flashcards_studied],
      ['Cobertura de flashcards', r => r.flashcards_metric]]}/>
    <Details title="Decisões e medições">
      <PageTable rows={Object.entries(data.planner)} columns={[[ 'Decisão', r => r[0].replaceAll('_',' ') ], ['Itens', r => r[1]]]}/>
      <PageTable rows={Object.values(data.manual_measurements)} columns={[[ 'Data informada', r => dayLabel(r.observed_date) ],
        ['Origem', r => r.source], ['Quantidade', r => r.count], ['Horizonte em dias', r => r.horizon_days ?? '—']]}/>
    </Details>
    <Details title="Muitos flashcards e pouca prática">
      <PageTable rows={data.practice_gaps} columns={[[ 'Tema', r => r.hierarquia ], ['Flashcards', r => r.cartoes_estudados_pdf],
        ['Questões respondidas', r => r.respondidas_pdf ?? '—']]}/>
    </Details>
  </div>}</Load>;
}

function Matching({pair, onSaved}) {
  const [threshold, setThreshold] = useState('0.86');
  const query = new URLSearchParams({...pair, threshold});
  const resource = useResource(`reports/matching?${query}`);
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [pending, setPending] = useState(null);
  const [busy, setBusy] = useState(false);
  function updated(message) {resource.refresh(); onSaved(message);}
  return <div className="stack">
    <div className="fields">
      <Field label="Buscar nas duas hierarquias" type="search" value={search} onChange={e => {setSearch(e.target.value); setPage(1);}}/>
      <Choose label="Similaridade textual mínima" value={threshold} onChange={e => setThreshold(e.target.value)}
        options={[[.5,'50%'],[.75,'75%'],[.86,'86%'],[.95,'95%'],[.99,'99%']]}/>
    </div>
    <Load resource={resource}>{data => {
      const visible = data.rows.filter(row => fold(`${row.hierarquia_qbank || ''} ${row.hierarquia_flashcards || ''}`).includes(fold(search)));
      return <>
        <Metrics items={[[ 'Pares exatos', data.stats.pares_exatos ], ['Terminais comparáveis', data.stats.pares_terminais],
          ['Associações manuais', data.stats.pares_manuais]]}/>
        <PageTable rows={visible.slice((page-1)*20, page*20)} columns={[
          ['Qbank', r => r.hierarquia_qbank], ['Flashcards', r => r.hierarquia_flashcards],
          ['Associação', r => r.associacao], ['Respondidas', r => r.questoes_respondidas],
          ['Cards estudados', r => r.cartoes_estudados],
        ]}/>
        <Pager page={page} pages={Math.ceil(visible.length/20)} onChange={setPage}/>
        <div className="button-list">
          <a className="text-button" href={`/api/study/reports/matching?${query}&format=csv`}>Baixar CSV</a>
          <a className="text-button" href={`/api/study/reports/matching?${query}&format=json`}>Baixar JSON</a>
          <ConfirmAction title="Salvar versão" confirm={() => study('reports/matching/save', pair)}
            onSaved={() => updated('Cruzamento salvo.')}/>
        </div>
        <Details title="Sugestões de correspondência">
          <PageTable rows={data.suggestions} columns={[
            ['Qbank', r => labelPath(r.q_path)], ['Flashcards', r => labelPath(r.f_path)],
            ['Semelhança', r => `${Math.round(100*r.similarity)}%`],
            ['Ação', r => <Button onClick={() => setPending(r)}>Revisar associação</Button>],
          ]}/>
        </Details>
        <Details title="Associações manuais">
          {data.q_free.length > 0 && data.f_free.length > 0 && <Button onClick={() => setPending({})}>Associar temas</Button>}
          <PageTable rows={data.active} columns={[
            ['Qbank', r => labelPath(r.q_path)], ['Flashcards', r => labelPath(r.f_path)], ['Justificativa', r => r.note],
            ['Ação', r => <ConfirmAction title="Remover associação" confirm={() => study('reports/matching/undo', {id: r.id})}
              onSaved={() => updated('Associação removida.')}><p>{r.q_path.at(-1)} e {r.f_path.at(-1)}</p></ConfirmAction>],
          ]}/>
        </Details>
        {data.findings.length > 0 && <Details title="Achados de validação"><ul>
          {data.findings.map(message => <li key={message}>{message}</li>)}
        </ul></Details>}
        {pending && <Modal title="Conferir associação" busy={busy} onClose={() => setPending(null)}>
          <ReviewForm onBusy={setBusy} onCancel={() => setPending(null)}
            prepare={f => ({...pair, q_index: num(f, 'q'), f_index: num(f, 'f'), note: String(f.get('note')).trim()})}
            save={p => study('reports/matching', p)} summary={p => <p>{p.note}</p>} label="Aprovar associação"
            onSaved={() => {setPending(null); updated('Associação manual salva.');}}>
            <Choose label="Tema Qbank" name="q" placeholder="Selecione" required defaultValue={pending.qbank_index ?? ''}
              options={data.q_free.map(row => [row.index,labelPath(row.path)])}/>
            <Choose label="Tema de flashcards" name="f" placeholder="Selecione" required defaultValue={pending.flashcards_index ?? ''}
              options={data.f_free.map(row => [row.index,labelPath(row.path)])}/>
            <Field label="Justificativa"><textarea name="note" required rows={3} maxLength={1000}/></Field>
          </ReviewForm>
        </Modal>}
      </>;
    }}</Load>
  </div>;
}

function Classification({pair, today, onSaved}) {
  const [day, setDay] = useState(today);
  const [category, setCategory] = useState('');
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState(null);
  const [batch, setBatch] = useState(false);
  const [manual, setManual] = useState(null);
  const [error, setError] = useState('');
  const query = new URLSearchParams({...pair, day});
  const current = useResource(`reports/classification?${query}`);
  function changed(message) {current.refresh(); onSaved(message);}
  const config = manual?.day === day ? manual.criteria : {};
  const data = manual?.day === day ? manual.data : current.data;
  return <div className="stack">
    <div className="fields">
      <Field label="Data da análise" type="date" max={today} value={day}
        onChange={e => {if (e.target.value) {setDay(e.target.value); setPage(1);}}}/>
      <Choose label="Categoria" value={category} options={[[ '', 'Todas' ], ...['A','B','C','D'].map(i => [i, i])]}
        onChange={e => {setCategory(e.target.value); setPage(1);}}/>
    </div>
    {current.error && <ErrorMessage>{current.error}</ErrorMessage>}
    {!data && !current.error && <p className="muted" role="status">Calculando classificação…</p>}
    {data && <>
      <Metrics items={['A','B','C','D'].map(key => [`Categoria ${key}`, data.stats[key]])}/>
      <PageTable rows={data.items.filter(row => !category || row.classification.category === category).slice((page-1)*18,page*18)}
        columns={[[ 'Tema', r => r.hierarchy ], ['Categoria', r => r.classification.category],
          ['Critério', r => r.classification.reasons.join(' ')],
          ['Observação', r => r.eligible && <Button onClick={() => setSelected(r)}>Editar indicadores</Button>]]}/>
      <Pager page={page} pages={Math.ceil(data.items.filter(row => !category || row.classification.category === category).length/18)}
        onChange={setPage}/>
      <div className="button-list">
        <a className="text-button" href={`/api/study/reports/classification/export?${query}&format=template`}>Baixar modelo de indicadores</a>
        {!manual && <a className="text-button" href={`/api/study/reports/classification/export?${query}`}>Baixar classificação</a>}
        <ConfirmAction title="Salvar versão da análise" confirm={() => study('reports/classification/save', {...pair, day, criteria: config})}
          onSaved={() => onSaved('Versão da classificação preservada.')}/>
        <Button onClick={() => setBatch(true)} disabled={!data.items.some(r => r.eligible && ['A','B'].includes(r.classification.category))}>
          Montar checklist
        </Button>
      </div>
      <Details title="Importar indicadores por CSV">
        <ReviewForm prepare={async f => ({...pair, csv: await f.get('file').text()})}
          save={p => study('reports/classification/import', p)} label="Importar indicadores"
          summary={() => <p>Os indicadores serão validados antes de incorporar o lote.</p>}
          onSaved={() => {setManual(null); changed('Indicadores importados.');}}>
          <Field label="CSV de indicadores" name="file" type="file" accept=".csv,text/csv" required/>
        </ReviewForm>
      </Details>
      <Details title="Critérios de classificação">
        <form className="study-form" onSubmit={async event => {
          event.preventDefault();
          const f = new FormData(event.currentTarget);
          const criteria = {min_questions: num(f, 'min_questions'), a_initial: num(f, 'a_initial'),
            a_last: num(f, 'a_last'), b_initial: num(f, 'b_initial'), max_age_days: num(f, 'max_age_days')};
          setError('');
          try {setManual({day, criteria, data: await study('reports/classification', {...pair, day, criteria})}); setPage(1);}
          catch (failure) {setError(failure.message);}
        }}>
          <div className="fields">
            <NumberField label="Amostra mínima" name="min_questions" min={1} defaultValue={30} required/>
            <NumberField label="Categoria A, primeiro acerto (%)" name="a_initial" max={100} defaultValue={85} required/>
            <NumberField label="Categoria A, último acerto (%)" name="a_last" max={100} defaultValue={90} required/>
            <NumberField label="Categoria B, primeiro acerto (%)" name="b_initial" max={100} defaultValue={75} required/>
            <NumberField label="Validade da observação (dias)" name="max_age_days" min={1} defaultValue={90} required/>
          </div>
          <ErrorMessage>{error}</ErrorMessage><Button type="submit">Recalcular classificação</Button>
        </form>
      </Details>
      {selected && <ObservationDialog item={selected} pair={pair} today={today} onClose={() => setSelected(null)}
        onSaved={() => {setSelected(null); setManual(null); changed('Indicadores atualizados.');}}/>}
      {batch && <Modal title="Montar checklist" onClose={() => setBatch(false)}>
        <ReviewForm prepare={f => ({...pair, day, criteria: config, row_ids: f.getAll('topic'),
          name: f.get('name'), note: f.get('note')})} save={p => study('reports/checklists', p)} label="Salvar checklist"
          summary={p => <p>{p.name} · {p.row_ids.length} temas</p>} onSaved={() => {setBatch(false); onSaved('Checklist criado.');}}>
          <Field label="Nome" name="name" required/><Field label="Objetivo" name="note" required/>
          {data.items.filter(row => row.eligible && ['A','B'].includes(row.classification.category)).map(row =>
            <Toggle key={row.row_id} name="topic" value={row.row_id} label={row.hierarchy}/>)}
        </ReviewForm>
      </Modal>}
    </>}
  </div>;
}

const numericObservation = [
  ['questoes_distintas','Questões distintas'], ['respostas_totais','Respostas totais'], ['cartoes_estudados','Cards estudados'],
  ['cartoes_ativos','Cards ativos'], ['cartoes_pendentes','Cards pendentes'], ['cartoes_futuros','Cards futuros'],
  ['cartoes_selecionaveis','Cards selecionáveis'], ['confianca_flashcards','Confiança (1 a 5)'],
  ['acerto_primeira_tentativa','Acerto na primeira tentativa (%)',true],
  ['acerto_ultima_tentativa','Acerto na última tentativa (%)',true], ['acerto_recente','Acerto recente (%)',true],
];
const flagObservation = [['erros_criticos','Erros críticos'],['erros_recorrentes','Erros recorrentes'],['cobertura_suficiente','Cobertura suficiente']];
const scale = [['','Não informado'],['baixa','Baixa'],['media','Média'],['alta','Alta']];
const textualObservation = [['dificuldade','Dificuldade',scale], ['relevancia_residencia','Relevância',scale],
  ['incidencia_provas','Incidência',scale], ['risco_perda','Risco de perda',[['','Não informado'],['baixo','Baixo'],['moderado','Moderado'],['alto','Alto']]]];

function ObservationDialog({item, pair, today, onClose, onSaved}) {
  const history = useResource(`reports/classification/observation?${new URLSearchParams({row_id:item.row_id})}`);
  const [busy, setBusy] = useState(false);
  return <Modal title="Indicadores manuais" onClose={onClose} busy={busy}>
    <strong>{item.hierarchy}</strong>
    <Load resource={history}>{data => {
      const active = data.find(row => row.id === item.observation_id);
      const o = active?.observation || {};
      return <>
        <ReviewForm onBusy={setBusy} onCancel={onClose} label="Salvar indicadores"
          prepare={f => ({...pair, row_id:item.row_id, revision: active?.revision || 0, values: {
            data_observacao: f.get('data_observacao'), origem_da_informacao: f.get('origem_da_informacao'),
            nivel_de_confiabilidade: f.get('nivel_de_confiabilidade'), nota: f.get('nota'), fonte_incidencia: f.get('fonte_incidencia'),
            ...Object.fromEntries(numericObservation.map(([key]) => [key, optionalNum(f,key)])),
            ...Object.fromEntries(flagObservation.map(([key]) => [key, f.get(key) === '' ? null : f.get(key) === 'yes'])),
            ...Object.fromEntries(textualObservation.map(([key]) => [key, opt(f,key)])),
          }})} save={p => study('reports/classification/observation',p)}
          summary={p => <p>{dayLabel(p.values.data_observacao)} · {p.values.origem_da_informacao}</p>} onSaved={onSaved}>
          <div className="fields">
            <Field label="Data da observação" name="data_observacao" type="date" defaultValue={o.data_observacao || today} required/>
            <Field label="Origem" name="origem_da_informacao" defaultValue={o.origem_da_informacao || ''} required/>
            <Choose label="Confiabilidade" name="nivel_de_confiabilidade" defaultValue={o.nivel_de_confiabilidade || 'informado_usuario'}
              options={[[ 'informado_usuario','Informado' ],['conferido_usuario','Conferido'],['estimado','Estimado']]}/>
            {numericObservation.map(([name,label,percentage]) => <NumberField key={name} {...{name,label}}
              defaultValue={o[name] ?? ''} max={percentage ? 100 : 1000000} step={percentage ? 'any' : 1}/>)}
            {flagObservation.map(([name,label]) => <Choose key={name} {...{name,label}} defaultValue={o[name] == null ? '' : o[name] ? 'yes' : 'no'}
              options={[[ '','Não informado' ],['yes','Sim'],['no','Não']]}/>)}
            {textualObservation.map(([name,label,options]) => <Choose key={name} {...{name,label,options}} defaultValue={o[name] || ''}/>)}
          </div>
          <Field label="Fonte da incidência" name="fonte_incidencia" defaultValue={o.fonte_incidencia || ''}/>
          <Field label="Nota" name="nota" defaultValue={o.nota || ''}/>
        </ReviewForm>
        {active && <ConfirmAction title="Desconsiderar observação" confirm={() => study('reports/classification/observation/undo',{
          id: active.id, revision: active.revision,
        })} onSaved={onSaved}/>}
      </>;
    }}</Load>
  </Modal>;
}

function Checklists({onSaved}) {
  const list = useResource('reports/checklists');
  const [id, setId] = useState(() => new URLSearchParams(location.search).get('lote') || '');
  const [item, setItem] = useState(null);
  const batch = useResource(id ? `reports/checklists/${id}` : null);
  return <Load resource={list}>{data => <>
    <Choose label="Checklist" placeholder="Selecione" value={id} onChange={e => setId(e.target.value)}
      options={data.batches.map(row => [row.id,row.name])}/>
    {id && <Load resource={batch}>{report => <>
      <p>{report.note}</p><a className="text-button" href={`/api/study/reports/checklists/${id}/csv`}>Baixar checklist</a>
      <PageTable rows={report.items} columns={[[ 'Tema', r => labelPath(r.snapshot.flashcards_path) ],
        ['Estado', r => r.status.replaceAll('_',' ')], ['Reavaliação', r => dayLabel(r.reevaluation_date)],
        ['Decisão', r => <Button onClick={() => setItem(r)}>Atualizar item</Button>]]}/>
    </>}</Load>}
    {item && <Modal title="Atualizar item" onClose={() => setItem(null)}>
      <p>{labelPath(item.snapshot.flashcards_path)}</p>
      <ReviewForm prepare={f => ({id:item.id, revision:item.revision, status:opt(f,'status'), note:f.get('note'),
        day:f.get('day'), review_day:opt(f,'review')})} save={p => study('reports/checklists/item',p)}
        summary={p => <p>{p.status?.replaceAll('_',' ') || 'Atualizar nota'} · {p.note}</p>}
        label="Salvar decisão" onSaved={() => {setItem(null); batch.refresh(); onSaved('Decisão registrada.');}}>
        <Choose label="Ação manual" name="status" options={[[ '','Atualizar observação' ], ...data.transitions[item.status]
          .map(status => [status,status.replaceAll('_',' ')])]}/>
        <Field label="Justificativa" name="note" required/>
        <div className="fields">
          <Field label="Data da decisão" name="day" type="date" defaultValue={data.day} max={data.day} required/>
          <Field label="Reavaliar em" name="review" type="date" defaultValue={item.reevaluation_date || ''}/>
        </div>
      </ReviewForm>
    </Modal>}
  </>}</Load>;
}

function Compare({sources}) {
  const [left, setLeft] = useState('');
  const [right, setRight] = useState('');
  const resource = useResource(left && right ? `reports/compare?${new URLSearchParams({older:left,newer:right})}` : null);
  const options = sources.filter(row => row.complete).map(row => [row.file_sha256,`${dayLabel(row.report_date)} · ${row.filename}`]);
  return <>
    <div className="fields">
      <Choose label="Relatório anterior" value={left} placeholder="Selecione" options={options} onChange={e => setLeft(e.target.value)}/>
      <Choose label="Relatório mais recente" value={right} placeholder="Selecione" options={options} onChange={e => setRight(e.target.value)}/>
    </div>
    {left && right && <Load resource={resource}>{data => <>
      <p>{data.metric_label}. {data.warnings[0]}</p>
      <Metrics items={[[ 'Temas comparáveis',data.common.length ], ['Entradas novas',data.added.length], ['Ausentes',data.removed.length]]}/>
      <PageTable rows={data.common} columns={[[ 'Tema',r => r.hierarchy ], ['Contagem anterior',r => r.old_studied],
        ['Contagem recente',r => r.new_studied], ['Diferença',r => r.studied_delta]]}/>
    </>}</Load>}
  </>;
}

function Audit() {
  const resource = useResource('reports/audit');
  return <Load resource={resource}>{data => <>
    <PageTable rows={data.events.toReversed().slice(0,100)} columns={[[ 'Data',r => dayLabel(r.created_at) ], ['Evento',r => r.action]]}/>
    <Details title="Histórico de decisões manuais">
      <TrendChart title="Decisões ao longo do tempo" series={[
        {label:'Aplicações', points:data.decisions.map(r => ({date:r.date, value:r.aplicado_manualmente}))},
        {label:'Reativações', style:'secondary', points:data.decisions.map(r => ({date:r.date, value:r.reativado}))},
      ]}/>
      <PageTable rows={data.decisions} columns={[[ 'Data',r => dayLabel(r.date) ],
        ['Aplicações declaradas',r => r.total_aplicacoes_declaradas],['Reativações declaradas',r => r.total_reativacoes_declaradas]]}/>
    </Details>
  </>}</Load>;
}
