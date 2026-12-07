import React, {useState} from 'react';
import {
  Button, Choose, ConfirmAction, Details, Field, Load, Metrics, NumberField, PageTable, Pager,
  ReviewForm, Tabs, Toggle, dayLabel, integer, num, opt, study, useResource,
} from './study-ui.jsx';

const dayTypes = [['normal', 'Normal'], ['plantao', 'Plantão'], ['descanso', 'Descanso'], ['minimo', 'Plano mínimo']];
const measurementTypes = [
  ['revisoes_periodo', 'Revisões do período'], ['revisoes_high_yield', 'Revisões High Yield'],
  ['cartoes_pendentes', 'Cartões pendentes'],
];
const weekdays = ['Segunda', 'Terça', 'Quarta', 'Quinta', 'Sexta', 'Sábado', 'Domingo'];
const dayType = kind => dayTypes.find(([key]) => key === kind)?.[1] || kind;

export function GuideTools({onSaved}) {
  const [kind, setKind] = useState('normal');
  const [minutes, setMinutes] = useState(null);
  const [topic, setTopic] = useState('');
  const resource = useResource(`tools/guide?kind=${kind}${minutes ? `&minutes=${minutes}` : ''}`);
  function saved(message) {resource.refresh(); onSaved(message);}
  return <div className="stack">
    <div className="fields">
      <Choose label="Tipo de dia" value={kind} options={dayTypes.slice(0, 3)}
        onChange={e => {setKind(e.target.value); setMinutes(null);}}/>
      <Choose label="Tempo disponível" value={minutes ?? ''} options={[
        ['', 'Usar minha preferência'], ...[15, 30, 45, 60, 90, 120, 180, 240, 300, 360].map(n => [n, `${n} min`]),
      ]} onChange={e => setMinutes(e.target.value)}/>
    </div>
    <Load resource={resource}>{data => {
      const focus = data.topics.find(t => t.topic_id === topic) ?? data.topics[0];
      return <>
        {kind === 'descanso'
          ? <ConfirmAction title="Registrar descanso" confirm={() => study('tools/guide/log', {status: 'descanso'})}
            onSaved={() => saved('Descanso registrado.')}><p>{dayLabel(data.date)}</p></ConfirmAction>
          : <>
            {focus && <><Choose label="Tema do roteiro" value={focus.topic_id} options={data.topics.map(t => [t.topic_id, t.name])}
              onChange={e => setTopic(e.target.value)}/><p className="muted">{focus.reason}</p></>}
            <PageTable rows={data.blocks} columns={[[ 'Atividade', r => r.title ], ['Tempo', r => `${r.minutes} min`]]}/>
            <Details title="Registrar como foi o dia">
              <ReviewForm prepare={f => ({status: f.get('status'), path: focus?.path || [], feedback: f.get('feedback')})}
                save={p => study('tools/guide/log', p)} summary={p => <p>{p.status === 'feito' ? 'Roteiro concluído' : 'Roteiro parcial'}</p>}
                label="Registrar meu dia" onSaved={() => saved('Dia registrado.')}>
                <Choose label="Resultado" name="status" options={[[ 'feito', 'Concluí' ], ['parcial', 'Fiz uma parte']]}/>
                <Choose label="Como foi o tema?" name="feedback" options={[[ 'nao_registrei', 'Prefiro não informar' ],
                  ['dificil', 'Tive dificuldade'], ['tranquilo', 'Consegui explicar as respostas']]}/>
              </ReviewForm>
            </Details>
          </>}
        <Details title="Etapas da preparação">
          {data.phases.map(phase => <div className="list-row" key={phase.title}>
            <strong>{phase.title}</strong><small>{dayLabel(phase.start)} a {dayLabel(phase.end)}</small><p>{phase.action}</p>
          </div>)}
        </Details>
        <Details title="Últimos dias registrados">
          <PageTable rows={data.days} columns={[[ 'Dia', r => dayLabel(r.day) ], ['Tema', r => r.path.at(-1) || '—'],
            ['Resultado', r => ({feito:'Concluído', parcial:'Parcial', descanso:'Descanso'})[r.status]]]}/>
        </Details>
        <Details title="Preferências do roteiro">
          <ReviewForm prepare={f => ({id: data.settings_id, normal_minutes: num(f, 'normal'), shift_minutes: num(f, 'shift')})}
            save={p => study('tools/guide/settings', p)}
            summary={p => <p>{p.normal_minutes} min em dias normais · {p.shift_minutes} min no plantão</p>}
            onSaved={() => saved('Preferências do roteiro salvas.')}>
            <div className="fields">
              <NumberField label="Minutos em um dia normal" name="normal" min={1} max={720} defaultValue={data.settings.normal_minutes} required/>
              <NumberField label="Minutos em um plantão" name="shift" min={1} max={720} defaultValue={data.settings.shift_minutes} required/>
            </div>
          </ReviewForm>
        </Details>
      </>;
    }}</Load>
  </div>;
}

const scenarioFields = [
  ['days', 'Período em dias', 1, 366, 1],
  ['daily_limit', 'Máximo de flashcards gerais por dia', 0, 100000, 1],
  ['seconds_per_general', 'Segundos por flashcard geral', .1, 3600, .1],
  ['seconds_per_error', 'Segundos por flashcard de erro', .1, 3600, .1],
  ['minutes_per_question', 'Minutos por questão comentada', .1, 240, .1],
  ['exam_every_days', 'Dias entre provas antigas (0 desativa)', 0, 366, 1],
  ['exam_minutes', 'Minutos reservados por prova antiga', 1, 1440, .1],
];
const perDay = [
  ['minutes', 'Tempo disponível em minutos', 1440, .1],
  ['questions', 'Meta de questões', 100000, 1],
  ['general_cards', 'Meta de flashcards gerais', 100000, 1],
  ['error_cards', 'Meta de flashcards de erros', 100000, 1],
];

function csvSnapshot(rows) {
  const headings = Object.keys(rows[0] || {}).filter(key => key !== 'unfilled_goals');
  const quote = value => {
    let raw = String(value ?? '');
    if (/^[=+@-]/.test(raw) && typeof value === 'string') raw = "'" + raw;
    return '"' + raw.replaceAll('"', '""') + '"';
  };
  return '\uFEFF' + [headings, ...rows.map(row => headings.map(key => row[key]))].map(row => row.map(quote).join(';')).join('\n');
}

function download(data, type, name) {
  const href = URL.createObjectURL(new Blob([data], {type}));
  const link = Object.assign(document.createElement('a'), {href, download: name});
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(href), 1000);
}

export function Scenarios({onSaved}) {
  const resource = useResource('tools/scenarios');
  const [profile, setProfile] = useState('');
  const [tab, setTab] = useState('scenario');
  function saved(message) {resource.refresh(); onSaved(message);}
  return <div className="stack">
    <Tabs label="Simulação e medições" value={tab} onChange={setTab}
      items={[[ 'scenario', 'Cenário' ], ['measurements', 'Medições informadas']]}/>
    <Load resource={resource}>{data => tab === 'measurements'
      ? <Measurements data={data} onSaved={saved}/>
      : <>
        <Choose label="Cenário salvo" value={profile} onChange={e => setProfile(e.target.value)} options={[
          ['', 'Novo cenário'], ...data.profiles.map(row => [row.id, row.name]),
        ]}/>
        <ScenarioForm key={profile} data={data} model={data.profiles.find(row => String(row.id) === profile)?.config || data.default}
          onSaved={saved}/>
      </>}</Load>
  </div>;
}

function ScenarioForm({data, model, onSaved}) {
  async function prepare(f) {
    const overrides = {};
    for (const line of String(f.get('overrides') || '').split('\n').filter(line => line.trim())) {
      const [day, kind, ...other] = line.split(';').map(value => value.trim());
      if (!/^\d{4}-\d{2}-\d{2}$/.test(day) || !kind || other.length || overrides[day]) {
        throw new Error('Use uma linha por data no formato AAAA-MM-DD;tipo, sem datas repetidas.');
      }
      overrides[day] = kind;
    }
    const profiles = Object.fromEntries(dayTypes.map(([kind]) => [kind,
      Object.fromEntries(perDay.map(([key]) => [key, num(f, `${kind}_${key}`)]))]));
    const config = {start_date: f.get('start_date'), profiles, overrides,
      weekday_types: Object.fromEntries(weekdays.map((_, index) => [index, f.get(`weekday_${index}`)])),
      ...Object.fromEntries(scenarioFields.map(([key]) => [key, num(f, key)]))};
    const payload = {config, measurement_id: opt(f, 'measurement') ? num(f, 'measurement') : null, name: opt(f, 'name')};
    return {payload, result: await study('tools/scenarios/preview', payload)};
  }
  return <ReviewForm prepare={prepare} save={p => study('tools/scenarios/save', p.payload)}
    label="Preservar cenário" reviewLabel="Simular rotina" summary={p => <ScenarioResult data={p.result}/>}
    onSaved={() => onSaved('Cenário preservado.')}>
    <p className="muted">Os cenários simulam tempo disponível sem alterar a agenda de estudo.</p>
    <div className="fields">
      <Field label="Início do cenário" name="start_date" type="date" defaultValue={model.start_date} required/>
      <NumberField label="Período em dias" name="days" min={1} max={366} defaultValue={model.days} required/>
      <Field label="Nome para salvar uma versão" name="name" maxLength={200}/>
      <Choose label="Carga de revisões informada" name="measurement" options={[[ '', 'Somente capacidade' ],
        ...data.measurements.filter(r => r.kind !== 'cartoes_pendentes').map(r => [r.id, `${r.count} em ${r.horizon_days} dias · ${dayLabel(r.observed_date)}`])]}/>
    </div>
    <Details title="Tempo, limites e tipos de dia">
      <div className="fields">{scenarioFields.slice(1).map(([key, label, min, max, step]) =>
        <NumberField key={key} name={key} label={label} min={min} max={max} step={step} defaultValue={model[key]} required/>)}</div>
      {dayTypes.map(([kind, label]) => <Details key={kind} title={label}>
        <div className="fields">{perDay.map(([key, field, max, step]) =>
          <NumberField key={key} name={`${kind}_${key}`} label={field} max={max} step={step}
            defaultValue={model.profiles[kind][key]} required/>)}</div>
      </Details>)}
      <div className="fields">{weekdays.map((label, index) => <Choose key={label} label={label} name={`weekday_${index}`}
        options={dayTypes} defaultValue={model.weekday_types[index] || 'normal'}/>)}</div>
      <label className="field"><span>Exceções por data</span><textarea name="overrides" placeholder="AAAA-MM-DD;descanso"
        defaultValue={Object.entries(model.overrides).map(([day, kind]) => `${day};${kind}`).join('\n')}/></label>
    </Details>
  </ReviewForm>;
}

function ScenarioResult({data}) {
  const [page, setPage] = useState(1);
  const [kind, setKind] = useState('');
  const rows = data.days.filter(r => !kind || r.day_type === kind);
  return <div className="stack">
    <Metrics items={[[ 'Capacidade pelo teto', data.nominal_capacity ], ['Capacidade após reservas', data.time_capacity],
      ['Excedente pelo teto', data.excess_at_limit ?? '—'], ['Excedente após reservas', data.excess_with_time ?? '—']]}/>
    <div className="button-list">
      <Button onClick={() => download(csvSnapshot(data.days), 'text/csv;charset=utf-8', 'rotina.csv')}>Baixar rotina CSV</Button>
      <Button onClick={() => download(JSON.stringify(data, null, 2), 'application/json', 'cenario.json')}>Baixar cenário JSON</Button>
    </div>
    <Choose label="Ver tipos de dia" value={kind} options={[[ '', 'Todos' ], ...dayTypes]}
      onChange={e => {setKind(e.target.value); setPage(1);}}/>
    <PageTable rows={rows.slice((page-1)*14, page*14)} columns={[[ 'Dia', r => dayLabel(r.date) ], ['Tipo', r => dayType(r.day_type)],
      ['Questões', r => r.questions], ['Flashcards gerais', r => r.general_cards], ['Erros', r => r.error_cards],
      ['Minutos livres', r => r.remaining_minutes], ['Observação', r => r.warning]]}/>
    <Pager page={page} pages={Math.ceil(rows.length/14)} onChange={setPage}/>
    <Details title="Sensibilidade ao tempo e limites">
      <PageTable rows={data.sensitivity} columns={[[ 'Segundos por flashcard', r => r.seconds_per_card ],
        ['Capacidade do período', r => integer.format(r.capacity)]]}/>
      <ul>{data.warnings.map(line => <li key={line}>{line}</li>)}</ul>
    </Details>
  </div>;
}

function Measurements({data, onSaved}) {
  const [kind, setKind] = useState('revisoes_periodo');
  return <>
    <PageTable rows={data.measurements} columns={[[ 'Data', r => dayLabel(r.observed_date) ],
      ['Tipo', r => measurementTypes.find(([key]) => key === r.kind)?.[1]], ['Quantidade', r => r.count], ['Origem', r => r.source]]}/>
    <Details title="Registrar medição">
      <ReviewForm prepare={f => ({kind, count: num(f, 'count'), observed_date: f.get('day'), source: f.get('source'),
        horizon_days: kind === 'cartoes_pendentes' ? null : num(f, 'days'), approximate: f.has('approximate'), note: f.get('note')})}
        save={p => study('tools/scenarios/measurement', p)} summary={p => <p>{integer.format(p.count)} · {p.source}</p>}
        onSaved={() => onSaved('Medição registrada.')}>
        <div className="fields">
          <Choose label="Tipo de medição" options={measurementTypes} value={kind} onChange={e => setKind(e.target.value)}/>
          <NumberField label="Quantidade observada" name="count" max={100000000} defaultValue={0} required/>
          <Field label="Data da observação" name="day" type="date" defaultValue={data.day} required/>
          {kind !== 'cartoes_pendentes' && <NumberField label="Horizonte em dias" name="days" min={1} max={366} defaultValue={90} required/>}
          <Field label="Origem da medição" name="source" maxLength={300} required/>
          <Field label="Observações" name="note" maxLength={2000}/>
        </div>
        <Toggle label="Contagem aproximada" name="approximate"/>
      </ReviewForm>
    </Details>
  </>;
}
