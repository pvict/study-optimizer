import React, {useState} from 'react';
import {DocumentReduction} from './document-reduction.jsx';
import {
  Button, Choose, ConfirmAction, Details, Field, Load, Metrics, Modal, NumberField, PageTable, Pager,
  ReviewForm, Section, Tabs, Toggle, dayLabel, fold, integer, labelPath, num, optionalNum, study, useResource,
} from './study-ui.jsx';

const scopes = [
  ['pending', 'Somente pendentes'], ['inventory', 'Inventário de todos os cards'], ['pass', 'Nova passagem por todos'],
];

export function Flashcards({onSaved}) {
  const cards = useResource('cards');
  const [section, setSection] = useState('today');
  const [deck, setDeck] = useState(null);
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [reschedule, setReschedule] = useState(false);
  function changed(message) {cards.refresh(); onSaved(message);}
  return <>
    <header><h1>Flashcards</h1></header>
    <Load resource={cards}>{data => {
      const topics = data.topics.filter(row => fold(labelPath(row.path)).includes(fold(search.trim())));
      return <div className="stack">
        <Section title="Seus cards de erros">
          <Metrics items={[['Respostas hoje', integer.format(data.done_today)],
            ['Saldo da primeira passagem', integer.format(data.remaining)], ['Referência para hoje', integer.format(data.budget)]]}/>
          {data.active && data.remaining + data.covered > 0 && <progress value={data.covered} max={data.covered + data.remaining}
            aria-label="Progresso da primeira passagem"/>}
          <Details title="Entender o saldo e a carga"><p>{data.budget_reason}.</p>
            <p>O saldo conta cards diferentes nesta passagem. As repetições contam no total de respostas do dia.</p>
          </Details>
        </Section>
        <Tabs label="Flashcards" value={section} onChange={setSection} items={[
          ['today', 'Hoje'], ['topics', 'Temas'], ['forecast', 'Próximos dias'], ['settings', 'Importar e ajustar'],
          ['reduction', 'Reduzir outras revisões'],
        ]}/>
        {section === 'today' && data.active && data.remaining > 0 && <Section
          title={data.overdue.length ? 'Flashcards em atraso' : 'Programação de flashcards'}
          actions={<Button onClick={() => setReschedule(true)}>{data.overdue.length ? 'Reagendar' : 'Organizar próximos dias'}</Button>}>
          {data.overdue.length ? <>
            <p className="muted">{data.overdue.length === 1 ? '1 deck em atraso' : `${data.overdue.length} decks em atraso`}.</p>
            <Details title="Ver decks em atraso"><PageTable rows={data.overdue} columns={[
              ['Deck', r => labelPath(r.path)], ['Atrasado desde', r => dayLabel(r.due)],
              ['Cards pendentes', r => r.overdue_cards],
            ]}/></Details>
          </> : <p className="muted">{data.scheduled_until && data.scheduled_until >= data.day
            ? `Programação confirmada até ${dayLabel(data.scheduled_until)}.`
            : 'Confirme uma programação para acompanhar as datas dos decks.'}</p>}
        </Section>}
        {section === 'today' && <Section title="Fila de hoje">
          {!data.items.length && <p className="muted">{data.active ? 'Nenhum deck previsto para hoje.' : 'Importe a árvore de cards para montar sua fila.'}</p>}
          <DeckList items={data.items} onDeck={setDeck}/>
          {Object.keys(data.recovery_deck_dates || {}).length > 0 && <Details title="Datas previstas dos decks">
            <PageTable rows={data.topics.filter(t => data.recovery_deck_dates[t.topic_id]).slice(0, 100)}
              columns={[[ 'Deck', r => labelPath(r.path) ], ['Data', r => dayLabel(data.recovery_deck_dates[r.topic_id])]]}/>
          </Details>}
          <Details title="Histórico de respostas">
            <PageTable rows={data.history.filter(row => row.day === data.day).toReversed()} columns={[
              ['Deck', r => r.path.at(-1)], ['Diferentes', r => r.covered], ['Repetições', r => r.repeats],
              ['Lembrados', r => r.recalled],
              ['Registro', r => <ConfirmAction title="Desfazer" confirm={() => study('cards/undo', {id: r.id, token: data.token})}
                onSaved={() => changed('Registro de flashcards desfeito.')}><p>{r.path.at(-1)}</p></ConfirmAction>],
            ]}/>
          </Details>
        </Section>}
        {section === 'topics' && <Section title="Temas dos cards">
          <Field label="Buscar deck" type="search" value={search} onChange={event => {setSearch(event.target.value); setPage(1);}}/>
          <small>{integer.format(topics.length)} temas</small>
          <DeckList items={topics.slice((page-1)*16, page*16)} onDeck={data.active ? setDeck : undefined}/>
          <Pager page={page} pages={Math.ceil(topics.length/16)} onChange={setPage}/>
          {data.unallocated > 0 && <Details title={`${data.unallocated} cards sem subtema visível`}>
            <PageTable rows={data.unresolved} columns={[['Grupo', r => labelPath(r.path)], ['Cards', r => r.count]]}/>
          </Details>}
        </Section>}
        {section === 'forecast' && <CardsForecast/>}
        {section === 'reduction' && <Reduction onSaved={onSaved}/>}
        {section === 'settings' && <div className="stack">
          <Section title="Trazer ou atualizar a fila"><CardsImportForm day={data.day} onSaved={changed}/>
            {data.snapshot.filename && <small>Última captura em {dayLabel(data.snapshot.observed_day)} · {data.snapshot.filename}</small>}
          </Section>
          <Section title="Carga de flashcards"><CardsSettings data={data} onSaved={changed}/></Section>
        </div>}
        {deck && <CardRecord deck={deck} data={data} onClose={() => setDeck(null)}
          onSaved={() => {setDeck(null); changed('Bloco de flashcards salvo.');}}/>}
        {reschedule && <CardReschedule onClose={() => setReschedule(false)}
          onSaved={() => {setReschedule(false); changed('Programação de flashcards salva.');}}/>}
      </div>;
    }}</Load>
  </>;
}

function CardReschedule({onClose, onSaved}) {
  const [busy, setBusy] = useState(false);
  return <Modal title="Organizar flashcards" onClose={onClose} busy={busy}>
    <ReviewForm onBusy={setBusy} onCancel={onClose} onSaved={onSaved}
      reviewLabel="Ver prévia" label="Confirmar programação"
      prepare={() => study('cards/reschedule/preview', {})}
      save={p => study('cards/reschedule/apply', {preview: p.preview})}
      summary={p => <>
        <p className="muted">Até {dayLabel(p.end)}{p.unassigned > 0 && ` · ${p.unassigned} sem vaga`}.</p>
        {p.moves.length > 0 && <Details title="Novas datas dos atrasos" open><PageTable rows={p.moves} columns={[
          ['Deck', r => r.path.at(-1)], ['Data anterior', r => dayLabel(r.due)],
          ['Nova data', r => r.date ? dayLabel(r.date) : 'Sem vaga'],
        ]}/></Details>}
        <Details title="Carga por dia" open><PageTable rows={p.rows.filter(r => r.date > p.day)} columns={[
          ['Dia', r => dayLabel(r.date)], ['Cards', r => r.items.reduce((sum, i) => sum + i.planned, 0)],
          ['Decks', r => r.items.map(i => i.path.at(-1)).join(' · ')],
        ]}/></Details>
      </>}>
      <p>A prévia distribui os decks inteiros pelos próximos 28 dias dentro da sua carga. A prioridade considera incidência, dificuldade e tempo de espera.</p>
    </ReviewForm>
  </Modal>;
}

function Reduction({onSaved}) {
  const resource = useResource('reduction');
  function changed() {resource.refresh(); onSaved('Acompanhamento atualizado.');}
  return <Section title="Sugestões de pausa seletiva">
    <p className="muted">O app registra as escolhas que você executa na Osler. Preserve High Yield e os conceitos em que ainda erra.</p>
    <Load resource={resource}>{data => <>
      <Metrics items={[[ 'Sugestões', data.all_suggestions.length ], ['Confirmar com questões', data.confirmation_candidates.length],
        ['Pausas acompanhadas', data.active_pauses.length]]}/>
      <FlashcardLoad data={data} onSaved={changed}/>
      {data.all_suggestions.length > 0 && <ReviewForm prepare={f => ({
        kind: f.get('kind'), topic_ids: f.getAll('topic'), day: data.date, signature: data.signature, expected_id: data.event_id,
      })} save={p => study('reduction', p)} summary={p => <p>{p.topic_ids.length} temas selecionados.</p>}
        label="Salvar acompanhamento" onSaved={changed}>
        <PageTable rows={data.all_suggestions} columns={[
          ['Tema', r => <Toggle name="topic" value={r.topic_id} label={labelPath(r.path)}/>],
          ['Reavaliar', r => dayLabel(r.review_on)], ['Cards estudados', r => r.studied_cards],
          ['Base', r => r.evidence_kind === 'objetiva' ? 'Questões inéditas' : 'Segurança acumulada'],
        ]}/>
        <Choose label="Sua decisão" name="kind" options={[[ 'aplicado', 'Já fiz a redução seletiva na Osler' ],
          ['manter', 'Mantive os cards na revisão']]}/>
      </ReviewForm>}
      {data.confirmation_candidates.length > 0 && <Details title="Confirmar facilidade com questões">
        <PageTable rows={data.confirmation_candidates} columns={[[ 'Tema', r => labelPath(r.path) ],
          ['Cards estudados', r => r.studied_cards], ['Incidência relativa', r => r.incidence_strength == null
            ? '—' : `${Math.round(100*r.incidence_strength)}%`]]}/>
      </Details>}
      {data.active_pauses.length > 0 && <Details title="Pausas em acompanhamento">
        <PageTable rows={data.active_pauses} columns={[
          ['Tema', r => labelPath(r.path)], ['Reavaliar', r => dayLabel(r.review_on)],
          ['Motivo', r => r.reasons?.join(' ')],
          ['Ações manuais', r => <div className="button-list">
            <ConfirmAction title="Já reativei na Osler" confirm={() => study('reduction', {
              kind: 'reativado', topic_ids: [r.topic_id], day: data.date, signature: data.signature, expected_id: data.event_id,
            })} onSaved={changed}><p>{r.path.at(-1)}</p></ConfirmAction>
            {r.decision === 'estender' && <ConfirmAction title="Estender a reavaliação" confirm={() => study('reduction', {
              kind: 'estender', topic_ids: [r.topic_id], day: data.date, signature: data.signature, expected_id: data.event_id,
            })} onSaved={changed}><p>Nova conferência em {dayLabel(r.next_review_on)}.</p></ConfirmAction>}
          </div>],
        ]}/>
      </Details>}
    </>}</Load>
    <DocumentReduction onSaved={onSaved}/>
  </Section>;
}

function FlashcardLoad({data, onSaved}) {
  const load = data.load;
  return <Details title="Carga sustentável de flashcards">
    <Metrics items={[[ 'Limite total por dia', load.limit ], ['Programadas por dia', load.scheduled_limit],
      ['Reserva para retornos', load.return_reserve]]}/>
    {load.excess_daily > 0 && <p className="notice">A previsão média excede a referência em {Math.round(load.excess_daily)} revisões por dia.</p>}
    <ReviewForm prepare={f => ({
      token: data.planning_token, limit: num(f, 'limit'), forecast_days: num(f, 'days'),
      forecast_count: num(f, 'average')*num(f, 'days'), other_daily: num(f, 'other'), peak_daily: optionalNum(f, 'peak'),
      responses: optionalNum(f, 'responses'), returns: optionalNum(f, 'returns'),
    })} save={p => study('reduction/load', p)} summary={p => <p>{p.limit} respostas por dia · média prevista de{' '}
      {p.forecast_count/p.forecast_days} revisões em {p.forecast_days} dias.</p>} label="Salvar previsão" onSaved={onSaved}>
      <div className="fields">
        <NumberField label="Limite total por dia" name="limit" min={1} max={10000} defaultValue={load.limit} required/>
        <Choose label="Horizonte" name="days" options={[[7,'7 dias'],[30,'30 dias'],[60,'60 dias']]}
          defaultValue={load.latest?.forecast_days || 30}/>
        <NumberField label="Média diária prevista" name="average" max={16000} defaultValue={load.forecast_daily == null
          ? '' : Math.round(load.forecast_daily)} required/>
        <NumberField label="Maior dia (opcional)" name="peak" max={100000} defaultValue={load.latest?.peak_daily ?? ''}/>
        <NumberField label="Cards fora da previsão por dia" name="other" max={10000} defaultValue={load.other_daily} required/>
        <NumberField label="Respostas em uma amostra recente" name="responses" min={1} max={100000}/>
        <NumberField label="Dessas, quantas retornam?" name="returns" max={100000}/>
      </div>
    </ReviewForm>
  </Details>;
}

function DeckList({items, onDeck}) {
  return <div className="record-list">{items.map(item => <article className="list-row record-row" key={item.topic_id}>
    <div className="study-subject">
      <strong>{item.path.at(-1)}</strong><small>{labelPath(item.path.slice(0, -1))}</small>
      <small>{item.planned || item.remaining} cards · {item.priority}</small>
      {item.reason && <Details title="Por que este deck?"><p>{item.reason}</p></Details>}
    </div>
    {onDeck && <Button onClick={() => onDeck(item)}>Registrar cards</Button>}
  </article>)}</div>;
}

function CardRecord({deck, data, onClose, onSaved}) {
  const [id] = useState(() => crypto.randomUUID());
  const [busy, setBusy] = useState(false);
  return <Modal title="Registrar flashcards" onClose={onClose} busy={busy}>
    <div className="study-subject"><strong>{deck.path.at(-1)}</strong><small>{deck.remaining} cards diferentes restantes</small></div>
    <ReviewForm onBusy={setBusy} onCancel={onClose} onSaved={onSaved} label="Salvar bloco de cards"
      prepare={f => ({day: f.get('day'), topic_id: deck.topic_id, covered: num(f, 'covered'),
        repeats: num(f, 'repeats'), recalled: optionalNum(f, 'recalled'), token: data.token, request_id: id})}
      save={p => study('cards/record', p)} summary={p => <p>{dayLabel(p.day)} · {p.covered} diferentes e {p.repeats} repetições</p>}>
      <div className="fields">
        <NumberField label="Cards diferentes" name="covered" max={Math.min(5000, deck.remaining)}
          defaultValue={Math.min(5000, deck.planned || deck.remaining)} required/>
        <NumberField label="Respostas repetidas" name="repeats" max={5000} defaultValue={deck.remaining ? 0 : 10} required/>
        <NumberField label="Respostas lembradas" name="recalled" max={5000}/>
        <Field label="Dia de estudo" name="day" type="date" min={data.queue_start || undefined} max={data.day}
          defaultValue={data.day} required/>
      </div>
    </ReviewForm>
  </Modal>;
}

function CardsForecast() {
  const [horizon, setHorizon] = useState('30');
  const [page, setPage] = useState(1);
  const resource = useResource(`cards/forecast?days=${horizon}`);
  return <Section title="Primeira passagem">
    <Choose label="Horizonte" options={[[30, '30 dias'], [60, '60 dias'], [120, '120 dias'], [548, 'Até a prova']]}
      value={horizon} onChange={event => {setHorizon(event.target.value); setPage(1);}}/>
    <Load resource={resource}>{report => <>
      {report.completion && <p>Data estimada neste cenário: {dayLabel(report.completion)}.</p>}
      <PageTable rows={report.days.slice((page-1)*14, page*14)} columns={[
        ['Dia', r => dayLabel(r.date)], ['Previstos', r => r.cards], ['Saldo', r => r.remaining],
        ['Decks', r => r.items.map(t => t.path.at(-1)).join(' · ') || r.reason],
      ]}/>
      <Pager page={page} pages={Math.ceil(report.days.length/14)} onChange={setPage}/>
      <small>Cenário de primeira passagem na carga atual. Os retornos individuais da Osler ficam à parte.</small>
    </>}</Load>
  </Section>;
}

function CardsSettings({data, onSaved}) {
  return <div className="stack">
    <ReviewForm prepare={f => ({daily: num(f, 'daily'), days: data.settings.days, token: data.token})}
      save={p => study('cards/settings', p)} summary={p => <p>Referência de {p.daily} cards por dia.</p>}
      label="Salvar carga" onSaved={() => onSaved('Carga de flashcards atualizada.')}>
      <NumberField label="Cards de erros por dia" name="daily" max={2000} defaultValue={data.settings.daily} required/>
    </ReviewForm>
    <Details title="Ajustar somente um dia">
      <ReviewForm prepare={f => {
        const day = f.get('day');
        const days = {...data.settings.days};
        if (f.has('reset')) delete days[day];
        else days[day] = num(f, 'count');
        return {token: data.token, daily: data.settings.daily, days, day};
      }} save={({day, ...payload}) => study('cards/settings', payload)} label="Atualizar o dia"
      summary={p => <p>{dayLabel(p.day)} · {p.days[p.day] ?? 'Carga automática'}</p>} onSaved={() => onSaved('Dia atualizado.')}>
        <Field label="Dia" name="day" type="date" min={data.day} defaultValue={data.day} required/>
        <NumberField label="Referência de cards nesse dia" name="count" max={2000} defaultValue={data.settings.daily} required/>
        <Toggle label="Voltar à carga automática nesse dia" name="reset"/>
      </ReviewForm>
    </Details>
  </div>;
}

export async function htmlSource(fields) {
  const pasted = String(fields.get('html') || '');
  const file = fields.get('file');
  if (file?.size > 8_000_000) throw new Error('O arquivo deve ter até 8 MB. Exporte um recorte menor.');
  if (!pasted.trim() && !file?.size) throw new Error('Escolha um arquivo ou cole o HTML.');
  return {html: file?.size ? await file.text() : pasted, filename: file?.size ? file.name : 'html-colado.html'};
}

export function HtmlFields({label, day}) {
  return <>
    <Field label={label} name="file" type="file" accept=".html,.htm,.txt,text/html,text/plain"/>
    <Details title="Colar HTML"><Field label="HTML completo"><textarea name="html" rows={5}/></Field></Details>
    <Field label="Data da captura" name="day" type="date" defaultValue={day} max={day} required/>
  </>;
}

export function CardsImportForm({day, onSaved}) {
  const [allow, setAllow] = useState(true);
  return <ReviewForm prepare={async f => {
    const preview = await study('cards/import/preview', {...await htmlSource(f), day: f.get('day'), scope: f.get('scope'),
      carry_schedule: f.has('carry_schedule')});
    setAllow(!(preview.summary.missing_roots.length || preview.summary.duplicate_id));
    return preview;
  }} save={p => study('cards/import/apply', {preview: p.preview})}
    disableConfirm={!allow} onSaved={() => onSaved('Árvore de flashcards importada.')} label="Importar arquivo" reviewLabel="Ver prévia"
    summary={p => <>
      <Metrics items={[[ 'Cards no arquivo', p.summary.tree.total ], ['Saldo depois da importação', p.summary.pending_after],
        ['Cards sem subtema visível', p.summary.tree.unallocated]]}/>
      {p.summary.schedule_summary && <Metrics items={[
        ['Decks com data preservada', p.summary.schedule_summary.future_decks],
        ['Decks com atraso preservado', p.summary.schedule_summary.overdue_decks],
        ['Decks da agenda sem correspondência', p.summary.schedule_summary.unmatched_decks],
      ]}/>}
      <Details title="Mudanças por deck">
        <PageTable rows={p.summary.comparison} columns={[
          ['Deck', r => r.Tema], ['Saldo atual', r => r['Saldo atual']],
          ['No arquivo', r => r['No arquivo'] ? r['Cards no arquivo'] : 'Ausente'],
          ['Saldo após importar', r => r['Saldo após atualização'] ?? '—'],
        ]}/>
      </Details>
      {p.summary.duplicate_id ? <p>Este arquivo já foi importado com essa finalidade.</p> : p.summary.missing_roots.length > 0 &&
        <Toggle label={`O arquivo contém a fila que quero acompanhar. Grupos ausentes: ${p.summary.missing_roots.join(', ')}`}
          checked={allow} onChange={event => setAllow(event.target.checked)}/>}
    </>}>
    <HtmlFields label="Árvore de cards de erros" day={day}/>
    <Choose label="O que esse arquivo representa?" name="scope" options={scopes} placeholder="Selecione" required/>
    <Toggle label="Manter datas e atrasos de decks correspondentes ao atualizar a fila pendente" name="carry_schedule"/>
  </ReviewForm>;
}
