import React, {useEffect, useMemo, useRef, useState} from 'react';
import {
  Button, Choose, ConfirmAction, Details, Field, Load, Metrics, Modal, NumberField, PageTable, ReviewForm, Section,
  Tabs, Toggle, TopicPicker, dayLabel, fold, labelPath, num, opt, optionalNum, percentLabel, study, useResource,
} from './study-ui.jsx';

const examTypes = [['prova_anterior', 'Prova anterior'], ['prova_oficial', 'Prova oficial realizada'],
  ['simulado_cursinho', 'Simulado de cursinho'], ['outro', 'Outro']];
const weekDays = ['Segunda', 'Terça', 'Quarta', 'Quinta', 'Sexta', 'Sábado', 'Domingo'];
const areas = ['Clínica Médica', 'Clínica Cirúrgica', 'Pediatria', 'Ginecologia e Obstetrícia', 'Preventiva & Social'];

export function Exams({onSaved, initialTab = 'results', linkedArea}) {
  const resource = useResource('exams');
  const [section, setSection] = useState(initialTab);
  const [record, setRecord] = useState(null);
  const [correction, setCorrection] = useState('');
  function changed(message) {resource.refresh(); onSaved(message);}
  return <>
    <header><h1>Provas</h1></header>
    <div className="stack">
      <Tabs label="Provas" value={section} onChange={setSection} items={[
        ['results', 'Resultados'], ['schedule', 'Simulados'], ['area', 'Treinos por área'], ['correction', 'Correção'],
        ['rplus', 'R+'],
      ]}/>
      {section === 'rplus' ? <RPlus onSaved={onSaved} onReview={key => {
        setCorrection(key); setSection('correction'); resource.refresh();
      }}/> : <Load resource={resource}>{data => <>
        {section === 'results' && <Section title="Resultados registrados" actions={
          <Button primary onClick={() => setRecord({})}>Registrar simulado</Button>
        }>
          <PageTable rows={data.results} columns={[
            ['Prova ou treino', r => <><strong>{r.exam.name}</strong><small>{r.exam.practice_id ? 'Treino por área'
              : r.exam.kind === 'prova_oficial' ? 'Prova oficial' : 'Simulado completo'}</small></>],
            ['Data', r => dayLabel(r.exam.day)],
            ['Resultado', r => `${r.exam.correct}/${r.exam.questions} · ${percentLabel(100*r.exam.correct/r.exam.questions)}`],
            ['Ações', r => <div className="button-list">
              <Button onClick={() => {setCorrection(r.exam_key); setSection('correction');}}>
                {r.exam.correct < r.exam.questions ? 'Corrigir erros' : 'Reforçar temas'}
              </Button>
              <Details title="Mais opções">
                <div className="button-list">
                  <Button onClick={() => setRecord(r)}>Editar resultado</Button>
                  {!r.exam.practice_id && <Details title="Usar no planejamento">
                    <ReviewForm prepare={() => study('exams/day/preview', {key: r.exam_key, version: r.version})}
                      save={p => study('exams/day/apply', {preview: p.preview})} reviewLabel="Conferir dia do simulado"
                      label="Marcar dia do simulado" summary={p => <p>{dayLabel(p.day)} · {p.questions} questões no simulado.</p>}
                      onSaved={() => changed('Dia do simulado marcado.')}/>
                    {(r.exam.topics?.length ?? 0) > 0 && <div className="button-list">
                      <ConfirmAction title="Converter temas em blocos" confirm={() => study('exams/convert', {key: r.exam_key, version: r.version})}
                        onSaved={() => changed('Temas convertidos em blocos.')}>
                        <p>Usar somente os resultados detalhados já informados por tema.</p>
                      </ConfirmAction>
                      <ConfirmAction title="Desfazer conversão" confirm={() => study('exams/retract', {key: r.exam_key, version: r.version})}
                        onSaved={() => changed('Conversão desfeita.')}>
                        <p>Retirar os blocos convertidos deste resultado.</p>
                      </ConfirmAction>
                    </div>}
                  </Details>}
                  <ConfirmAction title="Desconsiderar" confirm={() => study('exams/void', {key: r.exam_key, version: r.version})}
                    onSaved={() => changed('Resultado desconsiderado.')}>
                    <p>{r.exam.name} · {dayLabel(r.exam.day)}</p>
                  </ConfirmAction>
                </div>
              </Details>
            </div>],
          ]}/>
        </Section>}
        {section === 'schedule' && <MockSchedule data={data} onSaved={changed}
          onRegister={slot => setRecord({exam: {day: slot.date, name: slot.name}})}/>}
        {section === 'area' && <AreaSchedule data={data} onSaved={changed} linkedArea={linkedArea} onLogged={result => {
          setCorrection(result.exam_key);
          setSection('correction');
          changed('Treino registrado. Confira os temas para reforçar.');
        }}/>}
        {section === 'correction' && <Corrections data={data} selection={correction} setSelection={setCorrection} onSaved={changed}/>}
        {record && <ExamRecord data={data} record={record} onClose={() => setRecord(null)} onSaved={saved => {
          setRecord(null);
          if (saved.exam.correct < saved.exam.questions || saved.exam.review?.doubts.length) {
            setCorrection(saved.exam_key); setSection('correction');
          }
          changed('Resultado salvo.');
        }}/>}
      </>}</Load>}
    </div>
  </>;
}

function ExamRecord({data, record, onSaved, onClose}) {
  const previous = record.exam || {};
  const [busy, setBusy] = useState(false);
  const [id] = useState(() => crypto.randomUUID());
  const editing = Boolean(record.exam_key);
  const [review, setReview] = useState(emptyReview);
  const areaPractice = Boolean(previous.practice_id);
  const [details, setDetails] = useState(previous.areas?.map((row, id) => ({...row, id})) || []);
  return <Modal title={editing ? 'Editar resultado' : 'Registrar simulado'} onClose={onClose} busy={busy}>
    <ReviewForm onBusy={setBusy} onCancel={onClose} label="Salvar resultado" reviewLabel="Revisar registro"
      prepare={f => {
        const correct = num(f, 'correct'), questions = num(f, 'questions');
        if (correct > questions) throw new Error('Os acertos devem caber no total de questões.');
        return {
          request_id: id, key: record.exam_key || null, version: record.version || 0,
          day: f.get('day'), name: f.get('name').trim(), correct, questions, kind: f.get('kind'),
          institution: opt(f, 'institution'), target_id: opt(f, 'target_id'), blank: optionalNum(f, 'blank'),
          minutes_used: optionalNum(f, 'minutes_used'), minutes_allowed: optionalNum(f, 'minutes_allowed'),
          score: optionalNum(f, 'score'), max_score: optionalNum(f, 'max_score'),
          conditions: f.has('realistic') ? 'realista' : 'nao_realista', unseen_questions: f.has('unseen'),
          note: String(f.get('note') || '').trim(), topics: previous.topics || [],
          ...(!editing && hasReview(review) ? {review: reviewPayload(review)} : {}),
          areas: areaPractice ? [{area: previous.areas[0].area, questions, correct}]
            : details.map(({area, questions, correct}) => ({area, questions: Number(questions), correct: Number(correct)})),
        };
      }} save={async p => {
        const response = await study('exams/result', p);
        return response.saved;
      }} onSaved={onSaved}
      summary={p => <><p><strong>{p.name}</strong> · {dayLabel(p.day)} · {p.correct}/{p.questions} acertos</p>
        <ReviewCounts review={p.review}/></>}>
      <Field label="Nome do simulado" name="name" defaultValue={previous.name || ''} maxLength={160} required/>
      <div className="fields">
        <Field label="Dia em que fez" name="day" type="date" max={data.day} defaultValue={previous.day || data.day} required/>
        <NumberField label="Questões" name="questions" min={1} defaultValue={previous.questions ?? ''} required/>
        <NumberField label="Acertos" name="correct" defaultValue={previous.correct ?? ''} required/>
      </div>
      {!editing && <SessionReviewFields review={review} setReview={setReview}/>}
      <Details title="Instituição, nota e condições">
        <div className="fields">
          <Choose label="Tipo de simulado" name="kind" options={examTypes} defaultValue={previous.kind || 'prova_anterior'}/>
          <Field label="Instituição" name="institution" defaultValue={previous.institution || ''} readOnly={areaPractice}/>
          <Choose label="Vincular a uma prova-alvo" name="target_id" placeholder="Sem vínculo"
            defaultValue={previous.target_id || ''} options={data.targets.map(row => [row.target_id, row.target.institution])}/>
          <NumberField label="Em branco" name="blank" defaultValue={previous.blank ?? ''}/>
          <NumberField label="Nota" name="score" step="any" defaultValue={previous.score ?? ''}/>
          <NumberField label="Nota máxima" name="max_score" step="any" defaultValue={previous.max_score ?? ''}/>
          <NumberField label="Minutos gastos" name="minutes_used" max={1440} step="any" defaultValue={previous.minutes_used ?? ''}/>
          <NumberField label="Minutos permitidos" name="minutes_allowed" max={1440} step="any" defaultValue={previous.minutes_allowed ?? ''}/>
        </div>
        <Toggle label="Fiz em condições realistas de prova" name="realistic" defaultChecked={previous.conditions === 'realista'}/>
        <Toggle label="Todas eram inéditas para mim" name="unseen" defaultChecked={previous.unseen_questions}/>
        <Field label="Observações"><textarea name="note" rows={3} maxLength={1000} defaultValue={previous.note || ''}/></Field>
      </Details>
      {!areaPractice && <Details title="Acertos por área">
        {details.map(row => <div className="fields" key={row.id}>
          <Choose label="Área" options={areas.map(area => [area, area])} value={row.area}
            onChange={e => setDetails(details.map(r => r.id === row.id ? {...r, area: e.target.value} : r))}/>
          {['questions', 'correct'].map((key, index) => <NumberField key={key} label={['Questões', 'Acertos'][index]}
            value={row[key]} required onChange={e => setDetails(details.map(r => r.id === row.id ? {...r, [key]: e.target.value} : r))}/>)}
          <Button onClick={() => setDetails(details.filter(r => r.id !== row.id))}>Remover área</Button>
        </div>)}
        {details.length < areas.length && <Button onClick={() => setDetails([...details, {
          id: crypto.randomUUID(), area: areas.find(area => !details.some(r => r.area === area)) || areas[0], questions: '', correct: '',
        }])}>Adicionar área</Button>}
      </Details>}
    </ReviewForm>
  </Modal>;
}

function SchedulePreview({preview, area = false}) {
  const counts = preview.occurrences.reduce((totals, row) => ({
    ...totals, [row.status]: (totals[row.status] || 0) + 1,
  }), {});
  return <>
    <Metrics items={[[ 'Ocorrências', preview.occurrences.length ], ['Conflitos', counts.blocked || 0]]}/>
    <PageTable rows={preview.occurrences} columns={[
      ['Data', r => dayLabel(r.date)], [area ? 'Treino' : 'Simulado', r => area ? `${r.institution} · ${r.area}` : r.name || 'Simulado completo'],
      ['Situação', r => r.reason || (r.status === 'blocked' ? 'Sem vaga' : r.date ? 'Programado' : 'Dispensado')],
    ]}/>
    {preview.calendar_changes?.length > 0 && <small>{preview.calendar_changes.length} dias de estudo terão alteração.</small>}
  </>;
}

function MockSchedule({data, onSaved, onRegister}) {
  const [move, setMove] = useState(null);
  const [busy, setBusy] = useState(false);
  const plan = data.full;
  const upcoming = (plan?.occurrences || []).filter(row => (row.date || row.occurrence_id) >= data.day);
  return <Section title="Programação dos simulados">
    <PageTable rows={upcoming} columns={[
      ['Data', row => dayLabel(row.date)], ['Simulado', row => row.name || 'Simulado completo'],
      ['Ações', row => <div className="button-list">
        {row.date && row.date <= data.day && <Button onClick={() => onRegister(row)}>Registrar</Button>}
        <Button onClick={() => setMove(row)}>Reagendar</Button>
      </div>],
    ]}/>
    <Details title={plan ? 'Ajustar série' : 'Programar simulados'}>
      <ReviewForm prepare={f => study('exams/schedule/preview', {
        first_day: f.get('first'), interval: num(f, 'interval'), end: f.get('end'),
      })} save={p => study('exams/schedule/apply', {preview: p.preview})}
      summary={p => <SchedulePreview preview={p}/>} reviewLabel="Ver prévia" label="Aplicar programação"
      onSaved={() => onSaved('Programação de simulados atualizada.')}>
        <div className="fields">
          <Field label="Primeiro simulado" name="first" type="date" defaultValue={plan?.request.first_day || data.day} required/>
          <NumberField label="Intervalo em dias" name="interval" min={1} max={180} defaultValue={plan?.request.interval || 7} required/>
          <Field label="Até" name="end" type="date" max={data.end} defaultValue={plan?.request.end || data.end} required/>
        </div>
      </ReviewForm>
    </Details>
    {move && <Modal title="Reagendar simulado" onClose={() => setMove(null)} busy={busy}>
      <ReviewForm onBusy={setBusy} onCancel={() => setMove(null)} prepare={f => study('exams/schedule/move', {
        occurrence_id: move.occurrence_id, new_day: opt(f, 'day'), name: opt(f, 'name'),
      })} save={p => study('exams/schedule/apply', {preview: p.preview})}
        onSaved={() => {setMove(null); onSaved('Simulado atualizado.');}} summary={p => <SchedulePreview preview={p}/>}
        label="Aplicar alteração" reviewLabel="Ver prévia">
        <Field label="Nome do simulado" name="name" maxLength={160} defaultValue={move.name || ''}/>
        <Field label="Nova data (vazio para dispensar)" name="day" type="date" min={data.day} defaultValue={move.date || ''}/>
      </ReviewForm>
    </Modal>}
  </Section>;
}

function AreaSchedule({data, onSaved, onLogged, linkedArea}) {
  const planned = data.area?.occurrences || [];
  const old = data.area?.request || {};
  const completed = new Set(data.results.map(result => result.exam.practice_id));
  const upcoming = planned.filter(row => !completed.has(row.id))
    .sort((a, b) => (a.date || '9999').localeCompare(b.date || '9999'));
  const [record, setRecord] = useState(() => upcoming.find(row => row.id === linkedArea) || null);
  const [review, setReview] = useState(emptyReview);
  const [move, setMove] = useState(null);
  const [editMode, setEditMode] = useState('institution');
  const [series, setSeries] = useState(false);
  const [busy, setBusy] = useState(false);
  const close = () => {setRecord(null); setReview(emptyReview()); setMove(null); setSeries(false);};
  const banks = [...new Set([...(old.institutions || []), ...data.targets.map(row => row.target.institution)])];
  const ending = old.end && old.end <= new Date(Date.parse(data.day) + 14 * 86400000).toISOString().slice(0, 10);
  const seriesLabel = ending ? 'Estender rodízio' : data.area ? 'Configurar rodízio' : 'Programar rodízio';
  return <Section title="Rodízio por grande área" actions={<Button onClick={() => setSeries(true)}>{seriesLabel}</Button>}>
    {old.institutions?.length > 0 && <p className="muted">{old.institutions.join(' · ')}</p>}
    {old.end && <small>Rodízio programado até {dayLabel(old.end)}.</small>}
    <PageTable rows={upcoming} columns={[
      ['Data', row => dayLabel(row.date)], ['Treino', row => `${row.institution} · ${row.area}`], ['Questões', row => row.questions],
      ['Ações', row => <div className="button-list">
        {row.date && row.status !== 'blocked' && <Button onClick={() => setRecord(row)}>Registrar treino</Button>}
        <Button onClick={() => {setEditMode(row.date ? 'institution' : 'date'); setMove(row);}}>Editar treino</Button>
      </div>],
    ]}/>
    {series && <Modal title={seriesLabel} onClose={close} busy={busy}>
      <ReviewForm onBusy={setBusy} onCancel={close} reviewLabel="Ver prévia" label="Aplicar rodízio"
        prepare={f => study('exams/area/preview', {
          first: f.get('first'), end: f.get('end'), frequency: num(f, 'frequency'), questions: num(f, 'questions'),
          institutions: String(f.get('institutions')).split('\n').map(name => name.trim()).filter(Boolean),
          exceptions: old.exceptions || {}, topic_dates: old.topic_dates || {},
        })} save={p => study('exams/area/apply', {preview: p.preview})}
        summary={(p, controls) => <AreaPreview key={p.preview} data={data} preview={p} {...controls}/>}
        onSaved={() => {close(); onSaved('Rodízio aplicado.');}}>
        <Field label="Instituições do rodízio (uma por linha)"><textarea name="institutions" rows={3} required
          defaultValue={old.institutions?.join('\n') || ''}/></Field>
        <div className="fields">
          <Field label="Início" name="first" type="date" defaultValue={old.first || data.day} required/>
          <Field label="Até" name="end" type="date" defaultValue={ending
            ? [data.end, new Date(Date.parse(old.end) + 28 * 86400000).toISOString().slice(0, 10)].sort()[0]
            : old.end || data.end} max={data.end} required/>
          <NumberField label="Treinos na semana" name="frequency" min={1} max={2} defaultValue={old.frequency || 2} required/>
          <NumberField label="Questões por treino" name="questions" min={1} max={100} defaultValue={old.questions || 20} required/>
        </div>
      </ReviewForm>
    </Modal>}
    {record && <Modal title="Registrar treino por área" onClose={close} busy={busy}>
      <p>{record.institution} · {record.area}</p>
      <ReviewForm onBusy={setBusy} onCancel={close} label="Salvar resultado"
        prepare={f => ({occurrence_id: record.id, day: f.get('day'), questions: num(f, 'questions'),
          correct: num(f, 'correct'), unseen: f.has('unseen'), token: data.token,
          ...(hasReview(review) ? {review: reviewPayload(review)} : {})})}
        save={p => study('exams/area/result', p)} onSaved={result => {close(); onLogged(result.saved);}}
        summary={p => <><p>{dayLabel(p.day)} · {p.correct}/{p.questions} acertos</p><ReviewCounts review={p.review}/></>}>
        <div className="fields">
          <Field label="Dia em que fez" name="day" type="date" max={data.day} defaultValue={data.day} required/>
          <NumberField label="Questões" name="questions" min={1} defaultValue={record.questions} required/>
          <NumberField label="Acertos" name="correct" required/>
        </div>
        <SessionReviewFields review={review} setReview={setReview}/>
        <Toggle label="Todas eram inéditas para mim" name="unseen"/>
      </ReviewForm>
    </Modal>}
    {move && <Modal title="Editar treino por área" onClose={close} busy={busy}>
      <p className="muted">{move.institution} · {move.area} · {dayLabel(move.date)}</p>
      {move.date && <Tabs label="O que editar" value={editMode} onChange={mode => {if (!busy) setEditMode(mode);}}
        items={[[ 'institution', 'Instituição' ], ['date', 'Data']]}/>}
      {editMode === 'institution' ? <ReviewForm key="institution" onBusy={setBusy} onCancel={close}
        label="Salvar instituição" reviewLabel="Ver prévia"
        prepare={f => study('exams/area/institution/preview', {occurrence_id: move.id, institution: f.get('institution')})}
        save={p => study('exams/area/institution/apply', {preview: p.preview})}
        summary={p => <p>{dayLabel(p.date)} · {p.area} · de {p.previous_institution} para <strong>{p.institution}</strong></p>}
        onSaved={() => {close(); onSaved('Instituição do treino atualizada.');}}>
        <Field label="Nova instituição" name="institution" required maxLength={200}
          list="area-institutions" autoComplete="off"/>
        <datalist id="area-institutions">{banks.filter(name => name !== move.institution)
          .map(name => <option key={name} value={name}/>)}</datalist>
      </ReviewForm> : <ReviewForm key="date" onBusy={setBusy} onCancel={close} label="Aplicar nova data" reviewLabel="Ver prévia"
        prepare={f => study('exams/area/preview', {...old, exceptions: {...old.exceptions, [move.id]: opt(f, 'day')}})}
        save={p => study('exams/area/apply', {preview: p.preview})} summary={p => <SchedulePreview preview={p} area/>}
        onSaved={() => {close(); onSaved('Treino atualizado.');}}>
        <Field label="Nova data (vazio para dispensar)" name="day" type="date" min={data.day} max={old.end}
          defaultValue={move.date || ''}/>
      </ReviewForm>}
    </Modal>}
  </Section>;
}

function AreaPreview({preview, data, revise, busy}) {
  const [slot, setSlot] = useState('');
  const [slotDay, setSlotDay] = useState('');
  const [topic, setTopic] = useState('');
  const [topicDay, setTopicDay] = useState('');
  const slots = preview.occurrences.filter(row => row.date == null || row.date >= data.day);
  return <>
    <SchedulePreview preview={preview} area/>
    {slots.length > 0 && <Details title="Remanejar um treino">
      <div className="fields">
        <Choose label="Treino" value={slot} placeholder="Selecione" onChange={event => setSlot(event.target.value)}
          options={slots.map(row => [row.id, `${row.institution} · ${row.area} · ${dayLabel(row.date)}`])}/>
        <Field label="Nova data" type="date" value={slotDay} min={data.day} max={preview.request.end}
          onChange={event => setSlotDay(event.target.value)}/>
      </div>
      <Button disabled={!slot || !slotDay || busy} onClick={() => revise(p => study('exams/area/preview', {
        ...p.request, exceptions: {...p.request.exceptions, [slot]: slotDay},
      }))}>Atualizar prévia do treino</Button>
    </Details>}
    {preview.topic_options.length > 0 && <Details title="Remanejar um tema">
      <div className="fields">
        <Choose label="Tema no calendário" value={topic} placeholder="Selecione" onChange={event => setTopic(event.target.value)}
          options={preview.topic_options.map(row => [row.topic_id, `${labelPath(row.path)} · ${dayLabel(row.date)}`])}/>
        <Field label="Nova data do tema" type="date" value={topicDay} min={data.day} max={preview.request.end}
          onChange={event => setTopicDay(event.target.value)}/>
      </div>
      <Button disabled={!topic || !topicDay || busy} onClick={() => revise(p => study('exams/area/preview', {
        ...p.request, topic_dates: {...p.request.topic_dates, [topic]: topicDay},
      }))}>Atualizar prévia do tema</Button>
    </Details>}
  </>;
}

function Corrections({data, selection, setSelection, onSaved}) {
  const catalog = useResource(selection ? 'catalog' : null);
  const errors = useResource(selection ? `exams/errors?key=${encodeURIComponent(selection)}` : null);
  const withoutPlan = data.corrections.filter(row => row.exam_key && row.needs_details && !row.stale);
  return <div className="stack">
    <Section title="Temas para reforçar" className="exam-correction">
      {withoutPlan.length > 0 && <Details title={`${withoutPlan.length} ${withoutPlan.length === 1 ? 'resultado precisa de reforço' : 'resultados precisam de reforço'}`}>
        <PageTable rows={withoutPlan} columns={[
          ['Resultado', row => row.name], ['Data', row => dayLabel(row.source_day)],
          ['Ação', row => <Button onClick={() => setSelection(row.exam_key)}>Revisar temas</Button>],
        ]}/>
      </Details>}
      <Choose label="Escolher simulado ou treino" placeholder="Selecione um resultado" value={selection}
        options={data.review_results.map(r => [r.exam_key, `${r.exam.name} · ${dayLabel(r.exam.day)}`])}
        onChange={event => setSelection(event.target.value)}/>
      {selection && <Load resource={catalog}>{topics => <Load resource={errors}>{context => <ErrorList
        key={context.exam.exam_key + context.annotation_id} context={context} topics={topics.topics}
        onSaved={() => {errors.refresh(); onSaved('Temas para reforço atualizados.');}}/>}</Load>}</Load>}
      {selection && <CorrectionSchedule data={data} selection={selection} onSaved={onSaved}/>}
    </Section>
  </div>;
}

const emptyReview = () => ({errors: [], doubts: []});
const hasReview = review => Boolean(review.errors.length || review.doubts.length);
const reviewPayload = review => ({
  errors: review.errors.map(row => ({path: row.path,
    errors: row.errors === '' || row.errors == null ? null : Number(row.errors), cause: row.cause || null})),
  doubts: review.doubts.map(row => row.path),
});

function ReviewCounts({review}) {
  return review && <small>{review.errors.length} temas com erro · {review.doubts.length} temas em dúvida</small>;
}

function SessionReviewFields({review, setReview}) {
  const [open, setOpen] = useState(false);
  const catalog = useResource(open ? 'catalog' : null);
  return <Details title="Erros e dúvidas (opcional)" onToggle={event => {
    if (event.currentTarget.open) setOpen(true);
  }}>
    {open && <Load resource={catalog}>{data =>
      <ReviewTopicEditor topics={data.topics} review={review} setReview={setReview}/>
    }</Load>}
  </Details>;
}

function ErrorList({context, topics, onSaved}) {
  const [review, setReview] = useState(() => ({errors: context.errors, doubts: (context.doubts || []).map(path => ({path}))}));
  return <ReviewForm prepare={() => ({key: context.exam.exam_key, version: context.exam.version, annotation_id: context.annotation_id,
    token: context.token, ...reviewPayload(review)})} save={p => study('exams/errors', p)}
    label="Salvar temas" summary={p => <ReviewCounts review={p}/>} onSaved={onSaved}>
    {context.stale && <p className="notice">O resultado mudou. Confira os erros e as dúvidas.</p>}
    <ReviewTopicEditor topics={topics} review={review} setReview={setReview} causes={context.causes}/>
  </ReviewForm>;
}

function ReviewTopicEditor({topics, review, setReview, causes}) {
  const [mode, setMode] = useState('errors');
  const doubt = mode === 'doubts';
  const rows = review[mode];
  const setRows = update => setReview(previous => ({...previous, [mode]: update(previous[mode])}));
  const [search, setSearch] = useState('');
  const searchRef = useRef(null);
  const listRef = useRef(null);
  const revealLast = useRef(false);
  const selected = useMemo(() => new Set(rows.map(row => labelPath(row.path))), [rows]);
  const term = fold(search.trim());
  const matches = useMemo(() => term ? topics.filter(topic => topic.registered && !topic.members?.length && !selected.has(labelPath(topic.path))
    && fold(labelPath(topic.path)).includes(term)) : [], [topics, selected, term]);
  useEffect(() => {
    if (revealLast.current && listRef.current) listRef.current.scrollTop = listRef.current.scrollHeight;
    revealLast.current = false;
  }, [rows]);
  function addTopic(topic) {
    if (selected.has(labelPath(topic.path))) return;
    revealLast.current = true;
    setRows(previous => [...previous, {path: topic.path, errors: null}]);
    setSearch('');
    searchRef.current?.focus();
  }
  return <>
    <Tabs label="Tipo de reforço" items={[[ 'errors', `Erros (${review.errors.length})` ], ['doubts', `Dúvidas (${review.doubts.length})`]]}
      value={mode} onChange={value => {setMode(value); setSearch('');}}/>
    <div className="exam-error-search">
      <label>{doubt ? 'Adicionar tema em dúvida' : 'Adicionar tema errado'}
        <input ref={searchRef} type="search" aria-label={doubt ? 'Buscar tema em dúvida' : 'Buscar tema errado'} value={search}
          placeholder="Buscar pelo nome do tema" onChange={event => setSearch(event.target.value)}
          onKeyDown={event => {
            if (event.key === 'Enter') {
              event.preventDefault();
              if (matches.length === 1) addTopic(matches[0]);
            }
            if (event.key === 'Escape' && search) {event.preventDefault(); setSearch('');}
          }}/>
      </label>
      {term && <div className="exam-error-matches" role="region" aria-label="Temas encontrados">
        {matches.length ? matches.slice(0, 60).map(topic => <button key={topic.id} type="button"
          className="exam-error-match" aria-label={`Incluir ${labelPath(topic.path)}`} onClick={() => addTopic(topic)}>
          <span><strong>{topic.path.at(-1)}</strong><small>{labelPath(topic.path.slice(0, -1))}</small></span>
          <span className="exam-match-add" aria-hidden="true">+</span>
        </button>) : <p className="muted">Nenhum tema disponível com esse nome.</p>}
        {matches.length > 60 && <small>Refine a busca para ver os outros temas.</small>}
      </div>}
    </div>
    <div className="exam-error-editor">
      <div className="row exam-error-heading">
        <strong aria-live="polite">{rows.length} {rows.length === 1 ? 'tema selecionado' : 'temas selecionados'}</strong>
        {rows.length > 0 && !doubt && <small>Erros opcionais</small>}
      </div>
      {rows.length ? <div className="exam-error-list" ref={listRef} role="region" aria-label="Temas selecionados" tabIndex={0}>
        <table className="exam-error-table">
          <colgroup><col/>{!doubt && <col className="exam-error-count-col"/>}<col className="exam-error-action-col"/></colgroup>
          <thead><tr><th scope="col">Tema</th>{!doubt && <th scope="col">Erros</th>}<th scope="col"><span className="sr-only">Ação</span></th></tr></thead>
          <tbody>{rows.map(row => <tr key={labelPath(row.path)}>
            <td><details className="exam-error-topic">
              <summary><span>{row.path.at(-1)}</span><span className="chevron" aria-hidden="true"/></summary>
              <small>{labelPath(row.path)}</small>
              {!doubt && causes && <Choose label="Motivo do erro (opcional)" value={row.cause || ''}
                options={[[ '', 'Sem motivo informado' ], ...Object.entries(causes)]}
                onChange={e => setRows(previous => previous.map(value => value === row ? {...value, cause: e.target.value} : value))}/>}
            </details></td>
            {!doubt && <td><input type="number" inputMode="numeric" min={1} max={1000000} step={1}
              aria-label={`Quantidade de erros (opcional): ${labelPath(row.path)}`} value={row.errors ?? ''} placeholder="—"
              onChange={e => setRows(previous => previous.map(value => value === row ? {...value, errors: e.target.value} : value))}/></td>}
            <td><button type="button" className="exam-error-remove" aria-label={`Retirar tema: ${labelPath(row.path)}`}
              title="Retirar tema" onClick={() => setRows(previous => previous.filter(value => value !== row))}>
              <svg width="16" height="16" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round"/></svg>
            </button></td>
          </tr>)}</tbody>
        </table>
      </div> : <p className="exam-error-empty muted">{doubt ? 'Inclua temas em que ficou em dúvida, mesmo se acertou.' : 'Busque e inclua os temas que você errou.'}</p>}
    </div>
  </>;
}

function CorrectionSchedule({data, selection, onSaved}) {
  const [hasUnassigned, setHasUnassigned] = useState(false);
  return <Details title="Ver e agendar reforços">
    <ReviewForm prepare={async f => {
      const result = await study('exams/correction/preview', {
        exam_keys: [...new Set([selection, ...f.getAll('other')])], start: f.get('start'), questions: num(f, 'questions'),
        reorder: f.has('reorder'),
      });
      setHasUnassigned(result.unassigned.length > 0);
      return result;
    }} save={p => study('exams/correction/apply', {preview: p.preview})} label="Aplicar reforço" reviewLabel="Ver prévia"
    disableConfirm={hasUnassigned}
    summary={p => <>
      <Metrics items={[[ 'Até 7 dias', p.timing.within_7 ], ['Até 14 dias', p.timing.within_14 ],
        ['Antecipados', p.timing.advanced], ['Adiados', p.timing.later]]}/>
      <small>Temas no quarto mais prioritário com vaga em até 14 dias · {p.timing.priority_before_14} antes · {p.timing.priority_after_14} na prévia</small>
      {p.unassigned.length > 0 && <Details title={`${p.unassigned.length} temas sem vaga`} open>
        <p>Antecipe a data ou ajuste a carga para encaixar todos os temas.</p>
        <PageTable rows={p.unassigned} columns={[[ 'Tema', r => r.path.at(-1) ], ['Motivo', r => r.reason]]}/>
      </Details>}
      <PageTable rows={p.rows} columns={[[ 'Tema', r => r.path.at(-1) ], ['Motivo', r => r.doubt_only ? 'Dúvida' : 'Erro'],
        ['Data anterior', r => dayLabel(r.previous_date)], ['Nova data', r => dayLabel(r.date)],
        ['Questões', r => r.questions], ['Dias desde a sessão', r => r.days_since_error]]}/>
    </>} onSaved={() => onSaved('Reforços agendados.')}>
      <div className="fields">
        <Field label="Primeiro dia de prática" name="start" type="date" min={data.day} max={data.end} defaultValue={data.day} required/>
        <NumberField label="Até quantas questões por dia?" name="questions" min={1} max={1000} defaultValue={30} required/>
      </div>
      <Details title="Incluir outros resultados">
        {data.review_results.filter(r => r.exam_key !== selection && (r.exam.correct < r.exam.questions ||
          data.corrections.some(item => item.exam_key === r.exam_key))).map(r =>
          <Toggle key={r.exam_key} name="other" value={r.exam_key} label={r.exam.name}/>)}
      </Details>
      <Details title="Opções da distribuição">
        <Toggle label="Redistribuir também as reservas futuras pela ordem de prioridade" name="reorder"/>
      </Details>
    </ReviewForm>
  </Details>;
}

function RPlus({onSaved, onReview}) {
  const resource = useResource('rplus');
  const catalog = useResource('catalog');
  const [topicId, setTopicId] = useState('');
  const [sourceTopic, setSourceTopic] = useState('');
  const [edit, setEdit] = useState(null);
  const [review, setReview] = useState(emptyReview);
  function done(message) {resource.refresh(); onSaved(message);}
  return <Load resource={resource}>{data => <Section title="Treino complementar R+">
    {data.plan.length > 0 ? <PageTable rows={data.plan} columns={[
      ['Dia', row => dayLabel(row.date || row.day)], ['Tema', row => <>{labelPath(row.path)}
        {row.missed_date && <small> · Recuperação de {dayLabel(row.missed_date)}</small>}</>], ['Questões', row => row.questions],
      ['Ação', row => row.date === data.day && <ConfirmAction title="Pular treino de hoje"
        confirm={() => study('rplus/skip', {token: data.token})} onSaved={() => done('Treino de hoje dispensado.')}>
        <p>{row.path.at(-1)} · {row.questions} questões</p>
      </ConfirmAction>],
    ]}/> : <p className="muted">{data.settings.sessions_per_week
      ? 'Nenhum treino R+ previsto nas próximas quatro semanas.' : 'A rotina R+ está pausada.'}</p>}
    <Details title="Registrar treino realizado">
      <Load resource={catalog}>{topics => <ReviewForm prepare={f => {
        const selected = topics.topics.find(t => t.id === topicId);
        if (!selected) throw new Error('Escolha o tema do treino.');
        return {path: selected.path, day: f.get('day'), questions: num(f, 'questions'), correct: num(f, 'correct'),
          source: String(f.get('source') || ''), token: data.token,
          ...(hasReview(review) ? {review: reviewPayload(review)} : {})};
      }} save={p => study('rplus/result', p)} summary={p => <><p>{p.path.at(-1)} · {p.correct}/{p.questions} acertos</p>
        <ReviewCounts review={p.review}/></>}
        label="Salvar treino R+" onSaved={({saved}) => {
          setReview(emptyReview());
          done('Treino R+ salvo.');
          if (saved.review && hasReview(saved.review)) onReview('rplus:' + saved.result_id);
        }}>
        <TopicPicker topics={topics.topics} value={topicId} onChange={setTopicId}/>
        <div className="fields">
          <Field label="Dia" name="day" type="date" defaultValue={data.day} max={data.day} required/>
          <NumberField label="Questões" name="questions" min={1} defaultValue={data.settings.questions} required/>
          <NumberField label="Acertos" name="correct" required/>
          <Field label="Fonte das questões" name="source" maxLength={300}/>
        </div>
        <SessionReviewFields review={review} setReview={setReview}/>
      </ReviewForm>}</Load>
    </Details>
    <Details title="Resultados R+">
      <PageTable rows={data.results} columns={[[ 'Dia', row => dayLabel(row.day) ],
        ['Tema', row => labelPath(row.path)], ['Acertos', row => `${row.correct}/${row.questions}`],
        ['Ações', row => <div className="button-list">
          <Button onClick={() => onReview('rplus:' + row.result_id)}>Reforçar temas</Button>
          <Button onClick={() => setEdit(row)}>Editar</Button>
          <ConfirmAction title="Desconsiderar treino" confirm={() => study('rplus/void',
            {result_id: row.result_id, expected_version: row.version, token: data.token})}
            onSaved={() => done('Treino desconsiderado.')}>
            <p>{row.path.at(-1)} · {dayLabel(row.day)}</p>
          </ConfirmAction>
        </div>]]}/>
    </Details>
    <Details title="Questões R+ disponíveis">
      <Load resource={catalog}>{topics => <ReviewForm prepare={f => {
        const selected = topics.topics.find(t => t.id === sourceTopic);
        if (!selected) throw new Error('Escolha um tema específico.');
        return {path: selected.path, available: num(f, 'available'), source: f.get('source'), token: data.token};
      }} save={p => study('rplus/source', p)} summary={p => <p>{p.path.at(-1)} · {p.available} questões</p>}
        label="Salvar disponibilidade" onSaved={() => done('Disponibilidade R+ atualizada.')}>
        <TopicPicker topics={topics.topics} value={sourceTopic} onChange={setSourceTopic}/>
        <div className="fields">
          <NumberField label="Questões disponíveis" name="available" max={100000} defaultValue={15} required/>
          <Field label="Origem do total" name="source" maxLength={200} defaultValue="Banco R+ filtrado manualmente" required/>
        </div>
      </ReviewForm>}</Load>
    </Details>
    <Details title="Configurar frequência e limite">
      <ReviewForm prepare={f => {
        const frequency = num(f, 'frequency');
        return {token: data.token, sessions_per_week: frequency, questions: num(f, 'questions'),
          preferred_days: frequency === 2 ? [num(f, 'first'), num(f, 'second')] : [num(f, 'first')],
          daily_ceiling: num(f, 'ceiling'), start_day: opt(f, 'start')};
      }} save={p => study('rplus/settings', p)} summary={p => <p>{p.sessions_per_week} treinos por semana · {p.questions} questões por treino</p>}
        label="Salvar rotina R+" onSaved={() => done('Rotina R+ atualizada.')}>
        <div className="fields">
          <Choose label="Treinos por semana" name="frequency" options={[[0, 'Pausado'], [1, '1'], [2, '2']]}
            defaultValue={data.settings.sessions_per_week}/>
          <NumberField label="Questões por treino" name="questions" min={8} max={30} defaultValue={data.settings.questions}/>
          <Choose label="Dia preferido" name="first" options={weekDays.map((day, i) => [i, day])}
            defaultValue={data.settings.preferred_days[0]}/>
          <Choose label="Segundo dia" name="second" options={weekDays.map((day, i) => [i, day])}
            defaultValue={data.settings.preferred_days[1] ?? 3}/>
          <NumberField label="Limite combinado de questões por dia" name="ceiling" max={1000} defaultValue={data.settings.daily_ceiling}/>
          <Field label="Começar em" name="start" type="date" defaultValue={data.settings.start_day || data.day}/>
        </div>
      </ReviewForm>
    </Details>
    {edit && <Modal title="Corrigir treino R+" onClose={() => setEdit(null)}>
      <Load resource={catalog}>{topics => <ReviewForm prepare={f => ({
        path: topics.topics.find(t => t.id === f.get('topic'))?.path || edit.path,
        day: f.get('day'), questions: num(f, 'questions'), correct: num(f, 'correct'), source: f.get('source'),
        result_id: edit.result_id, expected_version: edit.version, token: data.token,
      })} save={p => study('rplus/result', p)} summary={p => <p>{p.path.at(-1)} · {p.correct}/{p.questions} acertos</p>}
        label="Salvar correção" onCancel={() => setEdit(null)} onSaved={() => {setEdit(null); done('Treino corrigido.');}}>
        <Choose label="Tema" name="topic" options={[[ '', labelPath(edit.path) ],
          ...topics.topics.filter(t => !t.members?.length && labelPath(t.path) !== labelPath(edit.path))
            .map(t => [t.id, labelPath(t.path)])]}/>
        <div className="fields">
          <Field label="Dia" name="day" type="date" defaultValue={edit.day} max={data.day} required/>
          <NumberField label="Questões" name="questions" min={1} max={1000} defaultValue={edit.questions} required/>
          <NumberField label="Acertos" name="correct" max={1000} defaultValue={edit.correct} required/>
          <Field label="Origem" name="source" maxLength={200} defaultValue={edit.source}/>
        </div>
      </ReviewForm>}</Load>
    </Modal>}
  </Section>}</Load>;
}
