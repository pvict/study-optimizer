import React, {useState} from 'react';
import {
  Button, Choose, ConfirmAction, Details, Field, Load, Metrics, Modal, NumberField, PageTable, Pager,
  ReviewForm, Section, Tabs, Toggle, TopicPicker, dayLabel, fold, integer, labelPath, num, opt, optionalNum,
  percentLabel, study, useResource,
} from './study-ui.jsx';

const modes = [['novas', 'Novas para mim'], ['mistas', 'Mistas'], ['repetidas', 'Repetidas']];
const kinds = [['bloco', 'Bloco de questões'], ['acumulado', 'Total acumulado anterior'], ['contato', 'Estudo sem questões']];
const dayKinds = [['normal', 'Dia normal'], ['plantao', 'Plantão'], ['descanso', 'Descanso']];

export function StudyRecord({selection, onClose, onSaved}) {
  const catalog = useResource('catalog');
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const editing = Boolean(selection.event);
  const grouped = !editing && !selection.reviewOf && !selection.parts && selection.group?.length > 1;
  const [format, setFormat] = useState(grouped ? 'items' : 'total');
  const groupContext = useResource(grouped && format === 'items' && !result ? 'day' : null);
  function saved(data) {setResult(data); onSaved(editing ? 'Registro corrigido.' : 'Resultado salvo.');}
  return <Modal title={result ? (editing ? 'Registro corrigido' : 'Registro concluído') : (editing ? 'Corrigir registro' : 'Registrar resultado')} onClose={onClose} busy={busy}>
    {result ? (result.grouped ? <GroupedResult result={result} onClose={onClose}/>
      : <RecordResult result={result} onClose={onClose} onSaved={onSaved}/>) : <>
      {grouped && <Tabs label="Tipo de resultado" items={[[ 'items','Por subtema' ],['total','Total do bloco']]}
        value={format} onChange={value => {if (!busy) setFormat(value);}}/>}
      {format === 'items' ? <Load resource={groupContext}>{data => data.groups[selection.id]
        ? <GroupForm data={data} initialGroup={selection.id} planned onCancel={onClose} onBusy={setBusy} onSaved={saved}/>
        : <p>Atualize o plano para conferir os subtemas deste bloco.</p>}</Load>
        : <Load resource={catalog}>{data =>
          <StudyForm selection={selection} data={data} onClose={onClose} onBusy={setBusy} onSaved={saved}/>}</Load>}
    </>}
  </Modal>;
}

function GroupedResult({result,onClose}) {
  return <div className="stack">
    <strong>{result.path.at(-1)}</strong>
    {result.items.map(row => <div className="row list-row" key={labelPath(row.path)}>
      <div className="study-subject"><strong>{row.path.at(-1)}</strong><small>{row.correct}/{row.questions} acertos</small></div>
      <strong>{percentLabel(100*row.correct/row.questions)}</strong>
    </div>)}
    <div className="actions"><Button primary onClick={onClose}>Voltar ao plano</Button></div>
  </div>;
}

function StudyForm({selection, data, onClose, onSaved, onBusy}) {
  const old = selection.event?.entry;
  const [topic, setTopic] = useState(selection.id || '');
  const [kind, setKind] = useState(old?.kind || 'bloco');
  const [method, setMethod] = useState(old?.percent != null ? 'percent' : 'correct');
  const [reviewOf, setReviewOf] = useState(old?.review_of || selection.reviewOf || null);
  const [mode, setMode] = useState(old?.mode || selection.mode || 'mistas');
  const [uuid] = useState(() => crypto.randomUUID());
  const selected = data.topics.find(row => row.id === topic);
  const path = selected?.path || selection.path;
  const members = selected?.members || selection.group || [];
  function prepare(fields) {
    if (!topic) throw new Error('Escolha o tema.');
    const entry = {
      request_id: uuid, topic_id: topic, day: fields.get('day'), mode, kind,
      questions: kind === 'contato' ? 0 : num(fields, 'questions'),
      correct: kind === 'contato' || method === 'percent' ? null : optionalNum(fields, 'correct'),
      confident_correct: kind === 'contato' || method === 'percent' ? null : optionalNum(fields, 'confident'),
      percent: kind === 'contato' || method === 'correct' ? null : optionalNum(fields, 'percent'),
      minutes: optionalNum(fields, 'minutes'), last_contact: opt(fields, 'last_contact'),
      cards_created: kind === 'bloco' ? num(fields, 'cards_created') : 0,
      review_of: reviewOf, session_id: selection.event?.session_id || null, version: selection.event?.version || 0,
      fragment_members: selected?.fragment || selection.fragment ? members : null,
    };
    if (entry.correct > entry.questions) throw new Error('Os acertos devem caber no total de questões.');
    if (entry.confident_correct > entry.correct) throw new Error('A convicção deve caber no total de acertos.');
    if (reviewOf && entry.questions > (selection.lotSize ?? Infinity)) {
      throw new Error('Este lote tem menos questões disponíveis. Confira o total ou registre como lista do tema.');
    }
    return entry;
  }
  return <ReviewForm prepare={prepare} save={payload => study('results', payload)} onSaved={onSaved}
    onBusy={onBusy} onCancel={onClose} label="Salvar resultado" reviewLabel="Revisar registro"
    summary={entry => <div className="stack"><strong>{path?.at(-1)}</strong>
      <p>{dayLabel(entry.day)} · {entry.kind === 'contato' ? 'Estudo sem questões'
        : `${entry.questions} questões · ${entry.correct ?? entry.percent}${entry.correct == null ? '% de acerto' : ' acertos'}`}</p>
      {entry.review_of && <small>Retorno vinculado ao lote original.</small>}
    </div>}>
    {path && <div className="study-subject"><strong>{path.at(-1)}</strong><small>{labelPath(path.slice(0, -1))}</small></div>}
    {!reviewOf && (selection.id ? <Details title="Trocar tema"><TopicPicker topics={data.topics} value={topic}
      onChange={setTopic} all={kind !== 'bloco'}/></Details>
      : <TopicPicker topics={data.topics} value={topic} onChange={setTopic} all={kind !== 'bloco'}/>)}
    {reviewOf && <div className="notice">
      <p>{selection.lotSize ? `Este retorno tem ${selection.lotSize} questões disponíveis.` : 'Registro vinculado a um lote de retorno.'}</p>
      <Button onClick={() => {setReviewOf(null); setMode('mistas');}}>Esta foi uma lista do tema</Button>
    </div>}
    {members.length > 0 && <Details title="Ver temas agrupados"><ul>{members.map(member =>
      <li key={labelPath(member)}>{member.at(-1)}</li>)}</ul></Details>}
    {kind !== 'contato' && <div className="fields">
      <NumberField label="Questões feitas" name="questions" min={1} defaultValue={old?.questions ?? selection.questions ?? 20} required/>
      {method === 'percent'
        ? <NumberField label="Acerto aproximado (%)" name="percent" max={100} step="0.1" defaultValue={old?.percent ?? ''} required/>
        : <>
          <NumberField label="Acertos" name="correct" defaultValue={old?.correct ?? ''} required/>
          <NumberField label="Acertos com convicção" name="confident" defaultValue={old?.confident_correct ?? ''} required={Boolean(reviewOf)}/>
        </>}
    </div>}
    <Details title="Data, modalidade e detalhes">
      <div className="fields">
        <Field label="Dia de estudo" name="day" type="date" defaultValue={old?.day || data.day} max={data.day} required/>
        <Choose label="Modalidade" options={modes} value={mode} disabled={Boolean(reviewOf)} onChange={event => setMode(event.target.value)}/>
        <NumberField label="Minutos gastos" name="minutes" min={0.1} max={1440} step="0.1" defaultValue={old?.minutes ?? ''}/>
      </div>
      {kind === 'acumulado' && <Field label="Último contato conhecido" name="last_contact" type="date" max={data.day}
        defaultValue={old?.last_contact ?? ''}/>}
      {kind === 'bloco' && !members.length && <NumberField label="Flashcards criados" name="cards_created" max={5000}
        defaultValue={old?.cards_created ?? 0}/>}
    </Details>
    {!reviewOf && <Details title="Outras formas de registrar" open={old && old.kind !== 'bloco' ? true : undefined}>
      <Choose label="Tipo de registro" options={kinds} value={kind} onChange={event => setKind(event.target.value)}/>
      {kind !== 'contato' && <Choose label="Como informar o acerto?" options={[
        ['correct', 'Contagem exata'], ['percent', 'Percentual aproximado'],
      ]} value={method} onChange={event => setMethod(event.target.value)}/>}
    </Details>}
  </ReviewForm>;
}

function RecordResult({result, onClose, onSaved}) {
  return <div className="stack">
    <div className="study-subject"><strong>{result.entry.path.at(-1)}</strong><small>{dayLabel(result.entry.day)}</small></div>
    <Metrics items={[['Acertos no bloco', percentLabel(result.accuracy_pct)],
      ['Acertos com convicção', percentLabel(result.conviction_pct)]]}/>
    {result.next_contact && <p>Próximo contato sugerido · {dayLabel(result.next_contact)}
      {result.next_questions != null && ` · ${result.next_questions} questões`}</p>}
    <Details title="Detalhes do resultado"><p>{result.message}</p><p>{result.next_action}</p>
      {result.pending && <p>{result.pending.questions} respostas com retorno em {dayLabel(result.pending.due_date)}.</p>}
    </Details>
    {result.entry.kind === 'bloco' && <ErrorNote session={result.event.session_id} onSaved={onSaved}/>}
    <div className="actions"><Button primary onClick={onClose}>Voltar ao plano</Button></div>
  </div>;
}

export function DayAdjust({day, target, onClose, onSaved}) {
  const context = useResource(`day?day=${day}`);
  const [busy, setBusy] = useState(false);
  const [section, setSection] = useState('day');
  return <Modal title="Ajustar o dia" onClose={onClose} busy={busy}>
    <Tabs label="Ajustes do dia" items={[[ 'day', 'Meta do dia' ], ['routine', 'Divisão da rotina']]}
      value={section} onChange={value => {if (!busy) setSection(value);}}/>
    {section === 'day' ? <Load resource={context}>{data => <ReviewForm onCancel={onClose} onBusy={setBusy}
      prepare={f => study('day/goal/preview', {day, questions: num(f, 'questions'), kind: f.get('kind')})}
      save={p => study('day/goal/apply', {preview: p.preview})}
      onSaved={() => {onClose(); onSaved('Meta do dia atualizada.');}} label="Aplicar meta" reviewLabel="Ver prévia"
      summary={p => <><Metrics items={[['Meta anterior', p.before.total], ['Nova meta', p.after.total],
        ['Questões de temas', p.after.themes], ['Treino por área', p.after.area]]}/>
        <PageTable rows={p.after.items} columns={[[ 'Tema', r => r.path.at(-1) ], ['Questões', r => r.questions]]}/></>}>
      <div className="fields">
        <NumberField label="Questões no dia" name="questions" min={1} max={1000}
          defaultValue={target || data.extra.settings.questions} required/>
        <Choose label="Tipo de dia" name="kind" options={dayKinds} defaultValue={data.extra.settings.kind}/>
      </div>
    </ReviewForm>}</Load> : <RoutineForm compact onSaved={onSaved} onBusy={setBusy}/>}
  </Modal>;
}

export function RoutineForm({compact = false, onSaved, onBusy}) {
  const resource = useResource('profile');
  return <Load resource={resource}>{data => {
    const model = data.configured_profile;
    return <ReviewForm onBusy={onBusy} onSaved={() => {resource.refresh(); onSaved('Rotina atualizada.');}}
      label="Salvar rotina"
      prepare={f => ({
        id: data.id || 0, token: data.token, exam_date: opt(f, 'exam_date') || model.exam_date,
        start_date: compact ? model.start_date : opt(f, 'start_date'),
        max_questions: compact ? model.max_questions : num(f, 'max_questions'),
        max_topics: num(f, 'max_topics'), new_share: num(f, 'new_share') / 100,
        minimum_new_share: num(f, 'minimum_new_share') / 100, workload_mode: f.get('workload_mode'),
        target_accuracy: compact ? model.target_accuracy : num(f, 'target_accuracy'),
        minutes_per_question: compact ? model.minutes_per_question : num(f, 'minutes_per_question'),
        mock_cadence_days: compact ? null : num(f, 'mock_cadence_days'),
      })}
      save={p => study('profile', p)} summary={p => <Metrics items={[
        ['Questões por dia', p.max_questions], ['Temas por dia', p.max_topics],
        ['Questões de temas novos', percentLabel(p.new_share * 100)], ['Piso de novos', percentLabel(p.minimum_new_share * 100)],
      ]}/>}>
      {!compact && <div className="fields">
        <Field label="Início da preparação" name="start_date" type="date" defaultValue={model.start_date || ''}/>
        <Field label="Data de referência da prova" name="exam_date" type="date" defaultValue={model.exam_date} required/>
        <NumberField label="Questões por dia" name="max_questions" min={1} max={1000} defaultValue={model.max_questions} required/>
        <NumberField label="Meta de acerto (%)" name="target_accuracy" max={100} step="0.1" defaultValue={model.target_accuracy} required/>
        <NumberField label="Minutos por questão" name="minutes_per_question" min={0.1} max={1440}
          step="0.1" defaultValue={model.minutes_per_question} required/>
      </div>}
      {!compact && <Details title="Frequência de simulados">
        <NumberField label="Lembrete a cada quantos dias? (0 desliga)" name="mock_cadence_days" max={365}
          defaultValue={model.mock_cadence_days} required/>
      </Details>}
      <div className="fields">
        <NumberField label="Máximo de temas por dia" name="max_topics" min={1} max={10} defaultValue={model.max_topics} required/>
        <NumberField label="Questões de temas novos (%)" name="new_share" max={100} defaultValue={Math.round(model.new_share*100)} required/>
        <NumberField label="Piso de temas novos (%)" name="minimum_new_share" max={100}
          defaultValue={Math.round(model.minimum_new_share*100)} required/>
        <Choose label="Distribuição" name="workload_mode" options={[['fixed', 'Fixa'], ['adaptive', 'Adaptativa']]} defaultValue={model.workload_mode}/>
      </div>
    </ReviewForm>;
  }}</Load>;
}

export function ExtraList({day, initialTopic, initialQuestions, onClose, onSaved}) {
  const context = useResource(`day?day=${day}`);
  const catalog = useResource('catalog');
  const [section, setSection] = useState('extra');
  const [busy, setBusy] = useState(false);
  function done(message) {onClose(); onSaved(message);}
  return <Modal title="Lista extra" onClose={onClose} busy={busy}>
    <Tabs label="Tipo de lista extra" items={[['extra', 'Adicionar ao plano'], ['group', 'Registrar agrupamento']]}
      value={section} onChange={value => {if (!busy) setSection(value);}}/>
    <Load resource={context}>{data => section === 'extra'
      ? <Load resource={catalog}>{catalogData => <ExtraForm data={data} topics={catalogData.topics}
        initialTopic={initialTopic} initialQuestions={initialQuestions} onCancel={onClose} onBusy={setBusy}
        onSaved={() => done('Tema adicionado ao plano.')}/>}</Load>
      : <GroupForm data={data} onCancel={onClose} onBusy={setBusy} onSaved={() => done('Resultados dos subtemas salvos.')}/>}
    </Load>
  </Modal>;
}

function ExtraForm({data, topics, initialTopic = '', initialQuestions = 20, onCancel, onBusy, onSaved}) {
  const [topic, setTopic] = useState(initialTopic);
  return <ReviewForm onCancel={onCancel} onBusy={onBusy} onSaved={onSaved} label="Adicionar ao plano" reviewLabel="Ver prévia"
    prepare={f => ({day: data.day, topic_id: topic, questions: num(f, 'questions'),
      revision: data.extra.revision, over_limit: f.has('over_limit')})}
    save={payload => study('day/extra', payload)}
    summary={p => <p><strong>{topics.find(t => t.id === p.topic_id)?.path.at(-1)}</strong> · {p.questions} questões
      {p.over_limit && ' · além dos limites do plano'}</p>}>
    <TopicPicker topics={topics} value={topic} onChange={setTopic} all/>
    <NumberField label="Questões extras" name="questions" min={1} defaultValue={initialQuestions} required/>
    <Toggle label="Permitir ultrapassar os limites do dia" name="over_limit"/>
  </ReviewForm>;
}

export function ErrorNote({session, onSaved}) {
  const [open, setOpen] = useState(false);
  const resource = useResource(open ? 'errors' : null);
  const [version, setVersion] = useState(0);
  return <Details title="Anotar um erro deste bloco" onToggle={event => setOpen(event.currentTarget.open)}>
    <Load resource={resource}>{data =>
      <ReviewForm key={version} prepare={f => ({session_id: session, cause: f.get('cause'), note: f.get('note'), critical: f.has('critical')})}
        save={p => study('errors', p)} onSaved={() => {setVersion(value => value + 1); onSaved('Erro anotado.');}} label="Salvar erro"
        summary={p => <p>{p.note} · {data.causes[p.cause]}{p.critical && ' · Crítico'}</p>}>
        <Choose label="Motivo do erro" name="cause" options={Object.entries(data.causes)}/>
        <Field label="Conceito que faltou" name="note" maxLength={280}/>
        <Toggle label="Erro crítico para mim" name="critical"/>
      </ReviewForm>
    }</Load>
  </Details>;
}

function GroupForm({data, initialGroup = '', planned = false, onCancel, onBusy, onSaved}) {
  const groups = Object.entries(data.groups);
  const [groupId, setGroupId] = useState(initialGroup);
  const [search, setSearch] = useState('');
  const [members, setMembers] = useState([]);
  const [uuid] = useState(() => crypto.randomUUID());
  const group = data.groups[groupId];
  return <ReviewForm onCancel={onCancel} onBusy={onBusy} onSaved={onSaved} disabled={!members.length}
    label="Salvar resultados" reviewLabel="Revisar registro"
    prepare={f => {
      const results = Object.fromEntries(members.map(id => {
        const questions = num(f, `q_${id}`), correct = num(f, `a_${id}`), confident = optionalNum(f, `c_${id}`);
        if (correct > questions || confident > correct) {
          throw new Error(`${group.members[id].at(-1)}. Confira o total, os acertos e a convicção.`);
        }
        return [id, {questions, correct, confident_correct:confident}];
      }));
      return {group_id:groupId, day:data.day, mode:f.get('mode'), request_id:uuid, token:data.token, results};
    }}
    save={payload => study(planned ? 'day/grouped-result' : 'day/grouped-extra', payload)}
    summary={p => <PageTable rows={Object.entries(p.results)} columns={[
      ['Subtema', ([id]) => group.members[id].at(-1)], ['Questões', ([, value]) => value.questions],
      ['Acertos', ([, value]) => value.correct],
    ]}/>}>
    {planned ? <div className="study-subject"><strong>{group.path.at(-1)}</strong>
      <small>Selecione os subtemas que você fez. As questões entram no total deste bloco.</small></div> : <>
    <Field label="Buscar agrupamento" type="search" value={search} onChange={event => setSearch(event.target.value)}/>
    <Choose label="Agrupamento" placeholder="Selecione" value={groupId} options={groups
      .filter(([id, row]) => id === groupId || fold(labelPath(row.path)).includes(fold(search.trim())))
      .map(([id, row]) => [id, labelPath(row.path)])}
      onChange={event => {setGroupId(event.target.value); setMembers([]);}} required/>
    </>}
    {group && <fieldset className="inline-fieldset"><legend>Subtemas feitos</legend>
      {Object.entries(group.members).map(([id, path]) => <Toggle key={id} label={path.at(-1)} checked={members.includes(id)}
        onChange={event => setMembers(event.target.checked ? [...members, id] : members.filter(value => value !== id))}/>)}
    </fieldset>}
    {members.map(id => <fieldset key={id} className="inline-fieldset"><legend>{group.members[id].at(-1)}</legend>
      <div className="fields"><NumberField label="Questões" name={`q_${id}`} min={1} required/>
        <NumberField label="Acertos" name={`a_${id}`} required/>
        <NumberField label="Com convicção" name={`c_${id}`}/></div>
    </fieldset>)}
    {members.length > 0 && <Choose label="Modalidade das questões" name="mode" options={modes} defaultValue="mistas"/>}
  </ReviewForm>;
}

export function BlockTools({item, day, onSaved, onStudy, optional}) {
  const [trajectory, setTrajectory] = useState(false);
  const roadmap = useResource(trajectory ? `trajectory?topic_id=${encodeURIComponent(item.id)}` : null);
  const screening = new Map((item.group_screening || []).map(row => [labelPath(row.path), row.questions]));
  return <Details title="Opções do bloco" data-block-tools>
    {item.signals.length > 0 && <p>{item.signals.join(' · ')}</p>}
    {item.selection && <Details title="Por que este tema entrou?">
      <p>{item.selection.reason}.</p>
      <small>{item.selection.general} questões no banco geral</small>
      {(item.selection.sources || []).map(source => <small key={source.institutions.join('|')}>
        {source.unit === 'questoes' ? `${source.value} questões` : percentLabel(source.value)}
        {' · '}{source.institutions.join(', ')} · {dayLabel(source.observed_date)}
      </small>)}
      {!item.selection.sources?.length && <small>Sem contagem específica disponível para as bancas-alvo.</small>}
    </Details>}
    {item.group.length > 0 && <Details title="Ver temas agrupados"><ul>{item.group.map(path =>
      <li key={labelPath(path)}>{path.at(-1)}{screening.has(labelPath(path)) && <small> · {screening.get(labelPath(path))} de referência</small>}</li>)}</ul></Details>}
    {item.parts && <div className="button-list">
      {item.parts.lots.map(lot => <Button key={lot.session_id} onClick={() => onStudy({
        ...item, mode: 'repetidas', questions: lot.questions, lotSize: lot.questions, reviewOf: lot.session_id,
      })}>Registrar lote de {lot.questions} respostas</Button>)}
      {item.parts.complement > 0 && <Button onClick={() => onStudy({
        ...item, mode: 'mistas', questions: item.parts.complement,
      })}>Registrar complemento de {item.parts.complement} questões</Button>}
    </div>}
    {!optional && <PlanChanges item={item} day={day} onSaved={onSaved}/>}
    <Details title="Ver próximas revisões" onToggle={event => setTrajectory(event.currentTarget.open)}>
      <Load resource={roadmap}>{data => <>
        <p>{data.reason}</p>
        <PageTable rows={data.steps} columns={[[ 'Encontro', r => r.stage ],
          ['Data indicativa', r => r.date ? dayLabel(r.date) : 'Após o resultado anterior'], ['Questões', r => r.questions]]}/>
      </>}</Load>
    </Details>
  </Details>;
}

function PlanChanges({item, day, onSaved}) {
  const [open, setOpen] = useState(null);
  const [busy, setBusy] = useState(false);
  const context = useResource(open && ['complete', 'remove', 'skip'].includes(open) ? `day?day=${day}` : null);
  const options = useResource(open === 'swap' ? `day/swap?day=${day}&topic_id=${encodeURIComponent(item.id)}` : null);
  const selection = {day, topic_id: item.id};
  const close = () => setOpen(null);
  function done(message) {close(); onSaved(message);}
  const actions = {
    complete: ['Concluir bloco com menos questões', 'day/complete', p => ({...selection, token: p.token})],
    skip: ['Dispensar complemento', 'day/complement/skip', p => ({...selection, token: p.token})],
    remove: ['Retirar revisão extra', 'day/extra/remove', p => ({...selection, revision: p.extra.revision})],
  };
  return <>
    <div className="button-list">
      {item.swappable && <Button onClick={() => setOpen('swap')}>Trocar tema</Button>}
      {item.can_split && <Button onClick={() => setOpen('split')}>Dividir agrupamento</Button>}
      {item.return_available && <Button onClick={() => setOpen('return')}>Retorno indisponível hoje</Button>}
      {item.partial?.completed > 0 && <Button onClick={() => setOpen('complete')}>{actions.complete[0]}</Button>}
      {item.skip_complement && <Button onClick={() => setOpen('skip')}>{actions.skip[0]}</Button>}
      {item.extra && <Button onClick={() => setOpen('remove')}>{actions.remove[0]}</Button>}
    </div>
    {open && <Modal title={actions[open]?.[0] || ({swap:'Trocar tema',split:'Dividir agrupamento',return:'Adiar retorno'}[open])}
      onClose={close} busy={busy}>
      {open === 'split' ? <SplitGroup item={item} day={day} onBusy={setBusy} onCancel={close}
        onSaved={() => done('Subtemas distribuídos na agenda.')}/>
        : open === 'return' ? <ReviewForm onCancel={close} onBusy={setBusy} reviewLabel="Ver prévia" label="Adiar retorno"
        prepare={() => study('day/return/preview', selection)} save={p => study('day/return/apply', {preview: p.preview})}
        onSaved={() => done('Retorno adiado e plano atualizado.')}
        summary={p => <><p>Disponível a partir de {dayLabel(p.available_from)}.</p>
          {p.replacements.map(row => <p key={row.topic_id}>{row.path.at(-1)} · {row.questions} questões no lugar</p>)}</>}>
        <p>{item.path.at(-1)}</p>
      </ReviewForm> : open === 'swap' ? <Load resource={options}>{p => <ReviewForm onCancel={close} onBusy={setBusy}
        prepare={f => ({...selection, token: p.token, target_id: f.get('target')})} save={value => study('day/swap', value)}
        onSaved={() => done('Tema trocado.')} label="Trocar tema"
        summary={value => <p>{item.path.at(-1)} → {labelPath(p.manual.find(row => row.topic_id === value.target_id)?.path || [])}</p>}>
        <Choose label="Substituir por" name="target" placeholder="Selecione" required
          options={p.manual.map(row => [row.topic_id, labelPath(row.path)])}/>
      </ReviewForm>}</Load> : <Load resource={context}>{p => <ReviewForm onCancel={close} onBusy={setBusy}
        prepare={() => actions[open][2](p)} save={value => study(actions[open][1], value)}
        onSaved={() => done('Plano atualizado.')} summary={() => <p>O histórico de resultados do tema será preservado.</p>}>
        <p>{item.path.at(-1)}</p>
      </ReviewForm>}</Load>}
    </Modal>}
  </>;
}

function SplitGroup({item, day, onBusy, onCancel, onSaved}) {
  const [ready, setReady] = useState(false);
  return <ReviewForm onCancel={onCancel} onBusy={onBusy} onSaved={onSaved}
    reviewLabel="Ver distribuição" label="Confirmar divisão" disableConfirm={!ready}
    prepare={async f => {
      const p = await study('day/group-split/preview', {topic_id:item.id, start:f.get('start'),
        questions:num(f,'questions'), per_day:num(f,'per_day')});
      setReady(p.can_apply);
      return p;
    }} save={p => study('day/group-split/apply', {preview:p.preview})}
    summary={p => <>
      <p><strong>{p.before} questões no bloco original</strong> · {p.after} na divisão</p>
      {p.rows.filter(r => r.items.length || r.before !== r.after).map(row => <section key={row.date} className="split-day">
        <div className="row"><h3>{row.date === day ? 'Hoje' : dayLabel(row.date)}</h3>
          <small>{row.before} → {row.after} questões em blocos</small></div>
        <ul>{row.items.map(topic => <li className="row" key={topic.topic_id}>
          <span>{topic.path.at(-1)}{topic.limited_bank && <small> · limite do acervo</small>}</span>
          <strong>{topic.questions}</strong>
        </li>)}</ul>
        {row.changes.length > 0 && <Details title={`${row.changes.length} ${row.changes.length === 1 ? 'bloco previsto muda' : 'blocos previstos mudam'} neste dia`}>
          <ul>{row.changes.map(path => <li key={labelPath(path)}>{path.at(-1)}</li>)}</ul>
        </Details>}
      </section>)}
      {p.unassigned.length > 0 && <p role="status">Sem vaga no período para {p.unassigned.map(r => r.path.at(-1)).join(', ')}.</p>}
      {p.conflicts.length > 0 && <p role="status">Esta distribuição conflita com blocos já previstos. Use menos subtemas por dia ou escolha outra data inicial.</p>}
      {p.changed_dates.length > 0 && <Details title="Outras datas com mudança na previsão">
        <small>{p.changed_dates.map(dayLabel).join(' · ')}</small>
      </Details>}
    </>}>
    <p><strong>{item.path.at(-1)}</strong> · {item.group.length} subtemas</p>
    <div className="fields">
      <Field type="date" label="Começar a partir de" name="start" min={day} defaultValue={day} required/>
      <NumberField label="Questões por subtema" name="questions" min={4} max={30} defaultValue={8} required/>
      <NumberField label="Até quantos subtemas por dia" name="per_day" min={1} max={4} defaultValue={2} required/>
    </div>
    <small>A prévia procura datas disponíveis nas próximas quatro semanas. O total pode aumentar conforme a quantidade escolhida por subtema.</small>
  </ReviewForm>;
}

export function ResultsList({onStudy, onSaved}) {
  const [page, setPage] = useState(1);
  const [filter, setFilter] = useState('');
  const catalog = useResource('catalog');
  const results = useResource(`results?page=${page}${filter ? `&day=${filter}` : ''}`);
  return <Section title="Histórico de registros" actions={<Button onClick={() => onStudy({})}>Registrar outro estudo</Button>}>
    <Field label="Filtrar por dia" type="date" value={filter} onChange={e => {setFilter(e.target.value); setPage(1);}}/>
    <Load resource={results}>{data => <>
      <PageTable rows={data.rows} columns={[
        ['Dia', r => dayLabel(r.entry.day)], ['Tema', r => labelPath(r.entry.path)],
        ['Questões', r => integer.format(r.entry.questions)], ['Acertos', r => r.entry.correct ?? percentLabel(r.entry.percent)],
        ['Ações', r => <div className="button-list">
          <Button disabled={!catalog.data} onClick={() => {
            const item = catalog.data?.topics.find(t => labelPath(t.path) === labelPath(r.entry.path));
            if (item) onStudy({...item, event: r});
          }}>Corrigir</Button>
          <ConfirmAction title="Desconsiderar" confirm={() => study('results/void', {key: r.session_id, version: r.version})}
            onSaved={() => {results.refresh(); onSaved('Registro desconsiderado.');}}>
            <p>{r.entry.path.at(-1)} · {dayLabel(r.entry.day)}</p>
          </ConfirmAction>
        </div>],
      ]}/>
      <Pager page={page} pages={Math.ceil(data.total/30)} onChange={setPage}/>
    </>}</Load>
    <Details title="Importar vários resultados">
      <ReviewForm label="Importar resultados" prepare={f => ({text: f.get('text')})}
        save={p => study('results/import', p)} onSaved={() => {results.refresh(); onSaved('Resultados importados.');}}
        summary={() => <p>O app validará as linhas e registrará os dados aceitos.</p>}>
        <Field label="Tabela de resultados"><textarea name="text" rows={6} required placeholder="Cole a tabela no formato CSV ou TSV"/></Field>
      </ReviewForm>
    </Details>
  </Section>;
}
