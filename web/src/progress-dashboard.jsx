import React, {useEffect, useState} from 'react';
import {TrendChart} from './study-chart.jsx';
import {
  Button, Choose, Details, Field, Load, Pager, Section, Tabs, dayLabel, integer, percentLabel, ratio, useResource,
} from './study-ui.jsx';

const periods = [['7', '7 dias'], ['30', '30 dias'], ['90', '3 meses'], ['365', '1 ano']];
const sources = [['all', 'Geral'], ['lists', 'Todas as listas'], ['new', 'Questões novas'], ['mixed', 'Questões mistas'],
  ['repeated', 'Questões repetidas'], ['exam', 'Simulados'], ['area', 'Treinos por área'], ['rplus', 'R+']];
const dateText = new Intl.DateTimeFormat('pt-BR', {weekday:'short', day:'numeric', month:'short', timeZone:'UTC'});
const dayText = day => dateText.format(new Date(day));
const quantity = (n, singular, plural) => `${integer.format(n)} ${n === 1 ? singular : plural}`;
const questions = n => quantity(n, 'questão', 'questões');
const cards = n => quantity(n, 'flashcard', 'flashcards');

export function PerformanceOverview() {
  const [days, setDays] = useState('7');
  const [source, setSource] = useState('all');
  const [chart, setChart] = useState('accuracy');
  const resource = useResource(`progress/summary?days=${days}&source=${source}`);
  return <Section className="progress-section" title="Sua evolução">
    <div className="progress-toolbar">
      <Tabs items={periods} value={days} onChange={setDays} label="Período da evolução"/>
      <Choose label="Atividade" value={source} onChange={e => setSource(e.target.value)} options={sources}/>
    </div>
    <Load resource={resource}>{data => {
      const {current, previous} = data;
      const delta = current.n && previous.n ? current.accuracy - previous.accuracy : null;
      return <>
        {source === 'all' && data.comparisons && <div className="progress-metrics" aria-label="Acertos por tipo de prática">
          {[[ 'exam', 'Provas completas' ], ['area', 'Treinos por área'], ['new', 'Questões novas']].map(([key, label]) => {
            const item = data.comparisons[key];
            return item && <div key={key}><small>{label}</small><strong>{percentLabel(item.accuracy)}</strong>
              <small>{item.n ? `${item.correct}/${item.n} acertos` : 'Sem amostra nesse período'}</small></div>;
          })}
        </div>}
        <div className="progress-metrics">
          <div><small>{source === 'all' ? 'Acerto geral' : 'Acerto'}</small><strong>{percentLabel(current.accuracy)}</strong>
            <small>{current.n ? `Em ${questions(current.n)} com acerto informado` : 'Sem acertos informados'}</small>
          </div>
          <div><small>Questões feitas</small><strong>{integer.format(current.volume)}</strong>
            <small>{quantity(data.study_days, 'dia com prática', 'dias com prática')}</small>
          </div>
          <div><small>Período anterior</small><strong>{percentLabel(previous.accuracy)}</strong>
            <small>{delta == null ? 'Sem comparação disponível' : `${delta > 0 ? '+' : ''}${ratio.format(delta)} p.p. no período atual`}</small>
          </div>
        </div>
        {!!current.volume && <>
          <Tabs label="Indicador do gráfico" items={[[ 'accuracy', 'Acerto' ], ['volume', 'Questões']]} value={chart} onChange={setChart}/>
          <TrendChart title={chart === 'accuracy' ? 'Acerto ao longo do período' : 'Questões ao longo do período'}
            maximum={chart === 'accuracy' ? 100 : undefined} format={chart === 'accuracy' ? percentLabel : integer.format}
            series={[{label: chart === 'accuracy' ? 'Acerto' : 'Questões',
              points: data.points.map(row => ({date:row.date, value:row[chart]}))}]}/>
        </>}
        <small>{dayLabel(data.start)} a {dayLabel(data.end)}{source === 'all' && ' · Listas, simulados e treinos por área'}</small>
      </>;
    }}</Load>
  </Section>;
}

export function PerformanceBreakdown({onStudy, onAttention}) {
  const [filter, setFilter] = useState({days:'30', source:'all', dimension:'area', order:'adjusted', search:'', area:'', minimum:'0'});
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  useEffect(() => {
    const timer = setTimeout(() => {setFilter(previous => ({...previous, search})); setPage(1);}, 240);
    return () => clearTimeout(timer);
  }, [search]);
  const resource = useResource(`progress/breakdown?${new URLSearchParams({...filter, page})}`);
  const choose = (key,value) => {
    setFilter(previous => ({...previous, [key]:value, ...(key === 'dimension' ? {area:''} : {})}));
    setPage(1);
  };
  const ranking = filter.order;
  const hint = {
    adjusted:'O acerto é exibido como foi registrado. Resultados com amostra pequena têm menos peso na ordem.',
    errors:'Ordenado pela quantidade de erros com contagem conhecida.',
    rate:'Ordenado pela porcentagem de erros. Confira quantas questões sustentam cada resultado.',
    practice:'Destaca lacunas abaixo da sua meta quando há mais questões sustentando o resultado.',
    contact:'Usa o último contato conhecido do tema. Na área, usa o contato mais recente entre seus temas.',
  };
  return <Section title="Desempenho" className="progress-section"
    actions={<Button className="text-button" onClick={onAttention}>Ver temas em atenção</Button>}>
    <div className="progress-toolbar">
      <Tabs label="Nível de análise" value={filter.dimension} onChange={value => choose('dimension', value)}
        items={[[ 'area', 'Grandes áreas' ], ['topic','Temas']]}/>
      <Choose label="Ordenar por" value={ranking} onChange={e => choose('order', e.target.value)}
        options={[[ 'adjusted', 'Menor acerto · ponderado' ], ['errors', 'Mais erros'], ['rate', 'Maior % de erros'],
          ['practice', 'Muita prática e baixo acerto'], ['contact', 'Mais tempo sem contato']]}/>
    </div>
    <Details title="Filtrar resultados">
      <div className="fields">
        <Choose label="Período" options={periods} value={filter.days} onChange={e => choose('days', e.target.value)}/>
        <Choose label="Atividade" options={sources} value={filter.source} onChange={e => choose('source', e.target.value)}/>
        <Choose label="Amostra com acerto informado" value={filter.minimum} onChange={e => choose('minimum', e.target.value)}
          options={[[ '0', 'Todas' ], ['10', '10 questões ou mais'], ['30', '30 questões ou mais'], ['50', '50 questões ou mais']]}/>
        {filter.dimension === 'topic' && <Choose label="Grande área" value={filter.area} onChange={e => choose('area', e.target.value)}
          options={[[ '', 'Todas' ], ...(resource.data?.areas || (filter.area ? [filter.area] : [])).map(area => [area, area])]}/>}
        <Field type="search" label="Buscar" value={search} onChange={e => setSearch(e.target.value)}/>
      </div>
    </Details>
    <small>{hint[ranking]}</small>
    <Load resource={resource}>{data => <>
      {ranking !== 'contact' && <small>Em provas e treinos, a análise usa as áreas e os temas com resultado detalhado.</small>}
      {!data.rows.length && <p className="muted">Nenhum resultado para esses filtros.</p>}
      <div className="progress-ranking">
        {data.rows.map(row => {
          const value = ranking === 'rate' ? (row.n ? 100 * row.errors / row.n : null) : row.accuracy;
          const result = ranking === 'contact'
            ? row.last ? quantity(row.days_without_contact, 'dia sem contato', 'dias sem contato') : 'Sem contato conhecido'
            : ranking === 'errors' ? row.n ? quantity(row.errors, 'erro', 'erros') : 'Sem acertos informados' : percentLabel(value);
          return <article className="progress-rank" key={row.path.join('›')}>
            <div className="progress-rank-top">
              <div className="study-subject"><strong>{row.path.at(-1)}</strong>
                {row.path.length > 1 && <small>{row.path.slice(0,-1).join(' › ')}</small>}</div>
              <strong className="progress-value">{result}</strong>
            </div>
            {value != null && !['contact','errors'].includes(ranking) && <progress value={value} max={100}
              aria-label={ranking === 'rate' ? 'Percentual de erros' : 'Percentual de acerto'}/>}
            <div className="progress-rank-bottom"><small>{questions(row.volume)}
              {row.n < row.volume && ` · ${row.n} com acerto informado`}
              {row.n > 0 && row.n < 10 && ' · amostra pequena'}
              {ranking === 'contact' && row.last && ` · ${dayLabel(row.last)}`}</small>
              {row.topic_id && <Button className="text-button" onClick={() => onStudy({id:row.topic_id,path:row.path})}>Registrar revisão</Button>}
            </div>
          </article>;
        })}
      </div>
      <Pager page={page} pages={Math.ceil(data.total/12)} onChange={setPage}/>
    </>}</Load>
  </Section>;
}

const statuses = {done:'Feito', closed:'Concluído com menos questões', waived:'Sem questões disponíveis', pending:'Pendente',
  rescheduled:'Reagendado', overdue:'Em atraso', later:'Praticado depois', missed:'Pendente no dia'};
const kinds = {list:'Lista registrada', contact:'Estudo sem questões', exam:'Simulado', area:'Treino por área', rplus:'Treino R+'};

function ActivityRow({row, onStudy, onArea, onAdd, onExams}) {
  const title = row.kind === 'area' && row.planned != null ? row.path.join(' · ') : row.path.at(-1);
  const label = row.status ? statuses[row.status] : kinds[row.kind];
  return <li className="progress-activity-row">
    <div className="study-subject">
      <strong>{title}</strong>
      <small>{row.planned != null ? `${row.volume} feitas · ${row.planned} previstas`
        : row.kind === 'exam' && !row.volume ? 'Simulado completo'
        : row.kind !== 'contact' ? questions(row.volume) : null}
      {row.accuracy != null && ` · ${percentLabel(row.accuracy)} de acerto`}
      {row.new_date && ` · ${dayLabel(row.new_date)}`}</small>
      {row.subtopics?.length > 0 && <Details title="Ver resultados por subtema">
        {row.subtopics.map((sub, i) => <small key={`${sub.path.join('›')}:${i}`}>
          {sub.path.at(-1)} · {sub.correct}/{sub.n} acertos
        </small>)}
      </Details>}
    </div>
    <div className="progress-row-actions">
      <span className={`progress-status ${row.status || ''}`}>{label}</span>
      {row.status === 'overdue' && row.kind === 'area' && onArea &&
        <Button className="text-button" onClick={onArea}>Abrir treinos</Button>}
      {row.status === 'overdue' && row.kind === 'exam' && onExams &&
        <Button className="text-button" onClick={onExams}>Abrir simulados</Button>}
      {row.manual && onAdd && <Button className="text-button" onClick={() => onAdd(row)}>Encaixar hoje</Button>}
      {row.volume > 0 && row.topic_id && onStudy &&
        <Button className="text-button" onClick={() => onStudy({id:row.topic_id,path:row.path})}>Registrar revisão</Button>}
    </div>
  </li>;
}

function DayActivity({data, today, writes, onStudy, onOverdue, onArea, onOpenCards, onAdd, onExams}) {
  const finished = data.planned.filter(row => ['done','closed'].includes(row.status));
  const pending = data.planned.filter(row => !['done','closed','waived'].includes(row.status));
  const waived = data.planned.filter(row => row.status === 'waived');
  const ids = [...new Set(pending.filter(row => row.reschedule).map(row => `review:${row.topic_id}`))];
  const renderRows = rows => <ul className="progress-activity-list">
    {rows.map((row, i) => <ActivityRow key={`${row.path.join('›')}:${i}`} row={row} onStudy={onStudy} onArea={onArea} onExams={onExams}
      onAdd={writes && onAdd ? item => onAdd(today, item) : null}/>)}
  </ul>;
  return <div className="stack progress-day">
    {!data.saved_plan && <small>Sem plano salvo para esta data. Os registros aparecem abaixo.</small>}
    {finished.length > 0 && <section><h3>Agendado e feito</h3>{renderRows(finished)}</section>}
    {pending.length > 0 && <section><div className="row progress-activity-heading"><h3>Pendências do plano</h3>
      {ids.length > 0 && onOverdue && <Button className="text-button" onClick={() => onOverdue(ids, writes)}>Reagendar atrasos</Button>}
    </div>{renderRows(pending)}</section>}
    {waived.length > 0 && <Details title="Atividades dispensadas">{renderRows(waived)}</Details>}
    {(data.other.length > 0 || data.cards > 0) && <section><h3>Outros registros</h3>{renderRows(data.other)}
      {data.cards > 0 && <div className="row progress-activity-row"><small>{cards(data.cards)} respondidos</small>
        {onOpenCards && <Button className="text-button" onClick={onOpenCards}>Abrir flashcards</Button>}
      </div>}
    </section>}
    {!data.planned.length && !data.other.length && !data.cards && <p className="muted">Nenhuma atividade registrada.</p>}
  </div>;
}

export function AgendaDayActivity({day, generation, ...actions}) {
  const resource = useResource(`progress/history?day=${day}&refresh=${generation}`);
  return <Load resource={resource}>{data => <DayActivity data={data.days[0]} today={data.today} writes={data.writes} {...actions}/>}</Load>;
}

export function ActivityHistory({generation, onResults, ...actions}) {
  const [view, setView] = useState('week');
  const [date, setDate] = useState('');
  const [open, setOpen] = useState(null);
  const week = view === 'week' || view === 'last';
  const offset = {week:0, last:7, yesterday:1, before:2, date:0}[view];
  const resource = useResource(`progress/history?period=${week ? 'week' : 'day'}&offset=${offset}${view === 'date' && date ? `&day=${date}` : ''}&refresh=${generation}`);
  return <Section title="Atividade por dia" actions={<Button className="text-button" onClick={onResults}>Gerenciar registros</Button>}
    className="progress-section">
    <Tabs label="Data da atividade" value={view} onChange={value => {setView(value); setOpen(null);}}
      items={[[ 'week', 'Esta semana' ], ['yesterday', 'Ontem'], ['before', 'Anteontem'], ['last', 'Semana passada'], ['date', 'Escolher dia']]}/>
    {view === 'date' && <Field type="date" label="Dia de estudo" value={date || resource.data?.today || ''}
      max={resource.data?.today} onChange={e => setDate(e.target.value)}/>}
    <Load resource={resource}>{data => <div className="progress-days">
      {data.days.map((row, i) => week
        ? <Details key={row.day} open={(open || data.days[0].day) === row.day}
          onClick={e => {if (e.target.closest('summary') === e.currentTarget.firstElementChild) {
            e.preventDefault(); setOpen((open || data.days[0].day) === row.day ? 'none' : row.day);
          }}}
          title={<span className="progress-day-summary"><strong>{dayText(row.day)}</strong><small>{questions(row.questions)}{row.cards > 0 && ` · ${cards(row.cards)}`}</small></span>}>
          {(open || data.days[0].day) === row.day && <DayActivity data={row} today={data.today} writes={data.writes} {...actions}/>}
        </Details>
        : <React.Fragment key={row.day}><h3>{dayText(row.day)}</h3><DayActivity data={row} today={data.today} writes={data.writes} {...actions}/></React.Fragment>)}
    </div>}</Load>
  </Section>;
}
