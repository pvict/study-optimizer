import React, {useEffect, useState} from 'react';
import {CoverageActions, CoverageMentor} from './coverage.jsx';
import {MentorCards, MentorCharacter} from './mentor-cards.jsx';
import {TrendChart} from './study-chart.jsx';
import {ExtraList, ResultsList} from './study-day.jsx';
import {ActivityHistory, PerformanceBreakdown, PerformanceOverview} from './progress-dashboard.jsx';
import {
  Button, Choose, ConfirmAction, Details, Field, Load, Metrics, NumberField, PageTable, Pager, ReviewForm, Section,
  Tabs, Toggle, dayLabel, fold, integer, labelPath, num, percentLabel, study, useResource,
} from './study-ui.jsx';

const attentionGroups = ['Atenção', 'Pouca prática e alta incidência', 'Fora do intervalo', 'Nunca praticados', 'Sem contato', 'Todos'];

const more = [['topics','Catálogo de temas'], ['results','Gerenciar registros'], ['detailed','Histórico e cenários'],
  ['errors','Erros abertos'], ['goal','Minha meta']];

export function Progress({onStudy, onSaved, go, generation, initialTab = 'history', ...activityActions}) {
  const [section, setSection] = useState(initialTab);
  const extraSection = more.some(([id]) => id === section);
  return <>
    <header><h1>Progresso</h1></header>
    <div className="stack">
      <Tabs label="Progresso" value={extraSection ? 'more' : section} onChange={setSection} items={[
        ['history', 'Evolução'], ['performance', 'Desempenho'], ['activity', 'Por dia'], ['attention', 'Em atenção'],
        ['mentor', 'Mentor'], ['more', 'Mais'],
      ]}/>
      {(section === 'more' || extraSection) && <Tabs label="Outras opções de progresso"
        items={more} value={section} onChange={setSection}/>}
      {section === 'more' && <p className="muted">Selecione uma opção para abrir.</p>}
      {section === 'history' && <PerformanceOverview key={generation}/>}
      {section === 'performance' && <PerformanceBreakdown onStudy={onStudy} onAttention={() => setSection('attention')} key={generation}/>}
      {section === 'activity' && <ActivityHistory generation={generation} onStudy={onStudy}
        onResults={() => setSection('results')} {...activityActions}/>}
      {section === 'detailed' && <Evolution key={generation}/>}
      {section === 'attention' && <Attention onStudy={onStudy} key={generation}/>}
      {section === 'topics' && <TopicStats onStudy={onStudy} onSaved={onSaved} key={generation}/>}
      {section === 'mentor' && <Mentor onSaved={onSaved} onStudy={onStudy} generation={generation}
        go={go} onAttention={() => setSection('attention')}/>}
      {section === 'results' && <ResultsList onStudy={onStudy} onSaved={onSaved} key={generation}/>}
      {section === 'errors' && <StudyErrors onSaved={onSaved} key={generation}/>}
      {section === 'goal' && <Goal/>}
    </div>
  </>;
}

function Goal() {
  const resource = useResource('goal');
  return <Section title="Minha meta">
    <Load resource={resource}>{data => <>
      <p className="muted">{data.notice}</p>
      {!data.targets.length && <p>Cadastre suas provas em Configuração e dados para acompanhar o corte de referência.</p>}
      {data.targets.map(row => <Details key={row.target_id} title={`${row.institution} · ${row.label}`}>
        <Metrics items={[[ 'Data da prova', dayLabel(row.exam_date) ], ['Corte de referência', percentLabel(row.cutoff_pct)]]}/>
        <PageTable rows={row.mocks} columns={[[ 'Resultado', r => r.name ], ['Data', r => dayLabel(r.day)],
          ['Acerto', r => percentLabel(r.accuracy_pct)], ['Comparação', r => r.label]]}/>
        <PageTable rows={row.areas} columns={[[ 'Área', r => r.area ], ['Amostra de novas', r => r.n], ['Acerto', r => percentLabel(r.accuracy_pct)]]}/>
      </Details>)}
    </>}</Load>
  </Section>;
}

function TopicStats({onStudy, onSaved}) {
  const [filter, setFilter] = useState({search: '', area: '', period: 'Todo o período', mode: 'Todas', state: ''});
  const [snapshot, setSnapshot] = useState(true);
  const [layout, setLayout] = useState('table');
  const [calendar, setCalendar] = useState(false);
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(1);
  const [extra, setExtra] = useState(null);
  useEffect(() => {
    const timer = setTimeout(() => {setQuery(filter.search); setPage(1);}, 240);
    return () => clearTimeout(timer);
  }, [filter.search]);
  const resource = useResource(`topics?${new URLSearchParams({...filter, search: query, with_snapshot: snapshot, calendar, page})}`);
  const select = (key, value) => {setFilter({...filter, [key]: value}); setPage(1);};
  const contact = row => calendar ? row['Próxima revisão'] : dayLabel(row['Próxima revisão']);
  const actions = (row, canAdvance = true) => <div className="button-list">
    <Button disabled={!row.catalog_available} onClick={() => onStudy({
      id: row.topic_id, path: row.Caminho.split(' → '), questions: 10,
    })}>Registrar</Button>
    {canAdvance && <Button disabled={!row.catalog_available} onClick={() => setExtra(row.topic_id)}>Adiantar</Button>}
  </div>;
  return <Section title="Temas e desempenho">
    <Field label="Buscar tema" type="search" value={filter.search}
      onChange={e => setFilter({...filter, search: e.target.value})}/>
    <Tabs value={layout} label="Exibição dos temas" onChange={setLayout} items={[[ 'table', 'Tabela' ], ['list', 'Lista' ]]}/>
    <Details title="Filtros dos resultados">
      <div className="fields">
        <Choose label="Área" value={filter.area} onChange={e => select('area', e.target.value)}
          options={[[ '', 'Todas' ], ...(resource.data?.areas || (filter.area ? [filter.area] : [])).map(name => [name, name])]}/>
        <Choose label="Período" value={filter.period} onChange={e => select('period', e.target.value)}
          options={['Dia','Semana','Mês','Todo o período'].map(value => [value, value])}/>
        <Choose label="Modalidade" value={filter.mode} onChange={e => select('mode', e.target.value)}
          options={['Todas','Novas','Repetidas','Mistas'].map(value => [value, value])}/>
        <Choose label="Estado" value={filter.state} onChange={e => select('state', e.target.value)}
          options={[[ '', 'Todos' ], ...['Dominado','Aprendendo','Em alerta','Não visto'].map(value => [value, value])]}/>
      </div>
      <Toggle label="Mostrar também o histórico importado" checked={snapshot} onChange={e => {setSnapshot(e.target.checked); setPage(1);}}/>
      <Toggle label="Consultar vagas previstas no calendário" checked={calendar} onChange={e => setCalendar(e.target.checked)}/>
    </Details>
    <Load resource={resource}>{data => <>
      <small>{integer.format(data.total)} temas no recorte
        {data.coverage && ` · ${data.coverage.scheduled} de ${data.coverage.total} com vaga prevista`}</small>
      {layout === 'table' ? <PageTable rows={data.rows} columns={[
        ['Tema', r => <><strong>{r.Tema}</strong><small>{r.Área}</small></>], ['Estado', r => r.Estado],
        [calendar ? 'Vaga prevista' : 'Revisão indicada', contact], ['Questões no app', r => integer.format(r['Questões'])],
        ['Acerto no app', r => percentLabel(r['Acerto (%)'])],
        ['Convicção', r => <>{percentLabel(r['Convicção principal (%)'])}<small>{r['Base da convicção']}</small></>],
        ...(snapshot ? [['Questões no histórico', r => r['Questões realizadas']]] : []), ['Ações', actions],
      ]}/> : <div className="record-list">{data.rows.map(row => <article className="list-row record-row" key={row.topic_id}>
        <div className="study-subject"><strong>{row.Tema}</strong><small>{row.Área} · {row.Estado}</small>
          <small>{contact(row)} · {percentLabel(row['Acerto (%)'])} de acerto</small></div>
        {actions(row)}
      </article>)}</div>}
      <Pager page={page} pages={Math.ceil(data.total/25)} onChange={setPage}/>
      {extra && <ExtraList day={data.day} initialTopic={extra} onClose={() => setExtra(null)}
        onSaved={message => {resource.refresh(); onSaved(message);}}/>}
    </>}</Load>
  </Section>;
}

function Incidence({values}) {
  if (!values.length) return '—';
  const first = values.find(row => row.unit === 'questoes') || values[0];
  const multiple = values.length > 1;
  const value = row => row.unit === 'questoes' ? `${integer.format(row.value)} questões` : percentLabel(row.value);
  return multiple || !first.exact ? <Details title={value(first)}>
    {values.map(row => <p key={row.dataset_id}>{value(row)} · {row.institutions.join(', ')}
      {!row.exact && ' · incidência da categoria'}</p>)}
  </Details> : value(first);
}

function Attention({onStudy}) {
  const [search, setSearch] = useState('');
  const [filter, setFilter] = useState('Atenção');
  const [order, setOrder] = useState('priority');
  const [page, setPage] = useState(1);
  const [layout, setLayout] = useState('first');
  const resource = useResource(`attention?${new URLSearchParams({search, mode: filter, page, order})}`);
  return <Section title="Temas em atenção">
    <Tabs label="Prioridades de estudo" value={layout} onChange={setLayout}
      items={[[ 'first', 'Estude primeiro' ], ['all', 'Lista completa']]}/>
    {layout === 'all' && <div className="fields">
      <Field label="Buscar tema" type="search" value={search} onChange={e => {setSearch(e.target.value); setPage(1);}}/>
      <Choose label="Mostrar" value={filter} options={attentionGroups.map(item => [item, item])}
        onChange={e => {setFilter(e.target.value); setPage(1);}}/>
      <Choose label="Ordenar por" value={order} options={[
        ['priority', 'Prioridade'], ['incidence_desc', 'Questões nas bancas · maior primeiro'],
        ['incidence_asc', 'Questões nas bancas · menor primeiro'],
      ]} onChange={e => {setOrder(e.target.value); setPage(1);}}/>
    </div>}
    <Load resource={resource}>{data => layout === 'first' ? <>
      <MentorCards items={data.highlights}>{row => <AttentionCard row={row} onStudy={onStudy}/>}</MentorCards>
    </> : <>
      <p className="muted">{integer.format(data.total)} temas no recorte</p>
      <div className="attention-grid">{data.rows.map(row => <article key={row.topic_id} className="attention-card">
        <AttentionCard row={row} onStudy={onStudy}/>
      </article>)}</div>
      <Pager page={page} pages={Math.ceil(data.total/25)} onChange={setPage}/>
    </>}</Load>
  </Section>;
}

function AttentionCard({row, onStudy}) {
  const accuracy = row.transfer.n ? `${row.transfer.correct}/${row.transfer.n} acertos recentes` :
    row.accuracy.rate == null ? 'Acerto ainda sem medição' : `${percentLabel(100*row.accuracy.rate)} · ${row.accuracy.n} questões`;
  return <>
    <div className="study-subject"><small>{row.path.slice(0,-1).join(' › ')}</small><h3>{row.path.at(-1)}</h3></div>
    <p>{row.priority_reasons?.[0] || (row.followup ? 'Melhora recente registrada' : accuracy)}</p>
    <div className="button-list"><Button className="text-button"
      onClick={() => onStudy({id:row.topic_id,path:row.path,questions:row.questions})}>Abrir tema</Button></div>
    <Details title="Ver evidência">
      <small>{accuracy}</small>
      {row.priority_reasons?.slice(1).map(reason => <small key={reason}>{reason}</small>)}
      <small>{row.days_without_contact == null ? 'Contato sem data conhecida' : `${row.days_without_contact} dias sem contato`}</small>
      {row.next_review && <small>Revisão indicada em {dayLabel(row.next_review)}</small>}
      {row.incidences.length > 0 && <Incidence values={row.incidences}/>}
    </Details>
  </>;
}

function Evolution() {
  const [section, setSection] = useState('observed');
  const [period, setPeriod] = useState('8');
  const [spacing, setSpacing] = useState('progressive');
  const [selected, setSelected] = useState('');
  const [chart, setChart] = useState('coverage');
  const [questions, setQuestions] = useState(null);
  const history = useResource(section === 'observed' ? `performance?period=${period}` : null);
  const forecast = useResource(section === 'scenarios' ? `evolution?scenario=${spacing}${questions ? `&questions=${questions}` : ''}` : null);
  return <Section title="Sua evolução" actions={<a className="text-button" href="/api/study/history.csv">Exportar histórico</a>}>
    <Tabs label="Evolução" value={section} onChange={setSection} items={[[ 'observed', 'Histórico' ], ['scenarios', 'Cenários' ]]}/>
    {section === 'observed' ? <>
      <Choose label="Histórico de" value={period} onChange={e => setPeriod(e.target.value)}
        options={[[ '4', '4 semanas' ], ['8', '8 semanas'], ['all', 'Todo o período']]}/>
      <Load resource={history}>{data => <>
      <Metrics items={[[ 'Questões registradas', integer.format(data.history.volume) ],
        ['Acerto em novas', percentLabel(data.history.accuracy)], ['Dias com estudo', data.history.study_days]]}/>
      <div className="chart-pair">
        <TrendChart title="Acerto e convicção em questões novas" maximum={100} format={percentLabel} series={[
          {label:'Acerto', points: chartPoints(data.history.weeks, 'accuracy')},
          {label:'Com convicção', style:'secondary', points:chartPoints(data.history.weeks, 'conviction')},
        ]}/>
        <TrendChart title="Questões por semana" series={[
          {label:'Registradas', points:chartPoints(data.history.weeks, 'volume')},
          {label:'Referência atual', style:'projected', points:chartPoints(data.history.weeks, 'target')},
        ]}/>
      </div>
      <Details title="Acerto por área">
        <PageTable rows={data.history.areas} columns={[[ 'Área', r => r.area ], ['Questões novas', r => r.n ],
          ['Acerto', r => percentLabel(r.rate)], ['Faixa de 95% (Wilson)', r => `${percentLabel(r.lower)} a ${percentLabel(r.upper)}`]]}/>
      </Details>
      <PageTable rows={data.weeks} columns={[
        ['Semana', w => `${dayLabel(w.start)} a ${dayLabel(w.end)}`], ['Questões', w => w.total_questions],
        ['Novas', w => w.new_questions], ['Por área', w => w.area_questions], ['Em simulados', w => w.mock_questions],
        ['Acerto em novas', w => w.new_exact.n ? `${percentLabel(w.new_exact.accuracy_pct)} · n=${w.new_exact.n}` : '—'],
        ['Cards', w => w.card_responses],
      ]}/>
      </>}</Load>
    </> : <>
      <Choose label="Cenário de espaçamento" value={spacing} onChange={e => setSpacing(e.target.value)}
        options={[[ 'progressive', 'Atingindo a meta nas revisões' ], ['unchanged', 'Mantendo os intervalos atuais' ]]}/>
      <Load resource={forecast}>{data => {
        const point = data.snapshot.points.find(row => row.date === selected) || data.snapshot.points.at(-1);
        const points = data.snapshot.points.filter(row => row.date <= point.date);
        const outlook = data.outlooks[point.date];
        const weekly = data.performance.weekly;
        const accuracy = weekly.map(row => ({date:row.date, value:100*row.accuracy}));
        return <>
          <Field label="Data do cenário" type="date" min={data.as_of} max={data.end}
            value={selected || data.end} onChange={event => setSelected(event.target.value)}/>
          <Metrics items={[[ 'Temas com questões individuais', point.covered ], ['Cobertura dos temas', percentLabel(point.coverage_pct)],
            ['Questões previstas', integer.format(point.future_attempts)], ['Revisões na fila', point.reviews_waiting]]}/>
          <Tabs label="Gráfico do cenário" value={chart} onChange={setChart}
            items={[[ 'coverage','Cobertura' ], ['volume','Questões'], ['accuracy','Rendimento']]}/>
          {chart === 'coverage' && <TrendChart title="Cobertura individual dos temas" maximum={100} format={percentLabel} series={[
            {label:'Hoje', points:chartPoints(points.slice(0,1), 'coverage_pct')},
            {label:'Prevista', style:'projected', points:chartPoints(points, 'coverage_pct')},
          ]}/>}
          {chart === 'volume' && <TrendChart title="Respostas acumuladas no app" series={[
            {label:'Registradas', points:chartPoints(data.snapshot.history, 'attempts')},
            {label:'Previstas', style:'projected', points:chartPoints(points, 'attempts')},
          ]}/>}
          {chart === 'accuracy' && <>
            <TrendChart title="Rendimento em questões novas" maximum={100} format={percentLabel} series={[
              {label:'Acerto', points:accuracy},
              {label:'Com convicção', style:'secondary', points:weekly.map(row =>
                ({date:row.date, value:row.conviction == null ? null : 100*row.conviction}))},
              ...(outlook.estimate == null || !accuracy.length ? [] : [{label:'Cenário condicional', style:'projected',
                points:[{date:data.as_of, value:accuracy.at(-1).value}, {date:point.date, value:100*outlook.estimate}]}]),
            ]}/>
            <small>{outlook.estimate == null ? outlook.reason
              : `${outlook.method} · ${percentLabel(100*outlook.estimate)} · faixa de ${percentLabel(100*outlook.lower)} a ${percentLabel(100*outlook.upper)}`}</small>
          </>}
          <Details title="Comparar outra carga de questões">
            <form className="study-form" onSubmit={e => {e.preventDefault(); setQuestions(num(new FormData(e.currentTarget), 'questions'));}}>
              <NumberField label="Questões por dia no cenário" name="questions" min={1} max={1000}
                defaultValue={questions || data.profile.max_questions} required/>
              <div className="button-list">
                <Button type="submit">Projetar com esta carga</Button>
                {questions && <Button onClick={() => setQuestions(null)}>Voltar à rotina atual</Button>}
              </div>
            </form>
          </Details>
          <Details title="Marcos do estudo">
            <PageTable rows={data.snapshot.achievements} columns={[[ 'Marco', r => r.title ],
              ['Estado', r => r.earned ? 'Realizado' : r.projected_date ? 'Previsto' : 'Ainda sem data'],
              ['Data', r => dayLabel(r.earned_date || r.projected_date)], ['Critério', r => r.description]]}/>
          </Details>
        </>;
      }}</Load>
    </>}
  </Section>;
}

function chartPoints(rows, field) {
  return rows.map(row => ({date:row.date, value:row[field]}));
}

function Mentor({onSaved, onStudy, onAttention, go, generation}) {
  const [tab,setTab] = useState('guidance');
  const resource = useResource(`mentor?refresh=${generation}`);
  return <Load resource={resource}>{data => <div className="stack">
    <section className="mentor-intro card"><MentorCharacter/><div className="study-subject">
      <h2>Mentor</h2><p>Seu próximo passo, a partir do que você estudou.</p>
    </div></section>
    <Tabs label="Seções do Mentor" items={[[ 'guidance','Orientações' ],['topics','Temas prioritários'],
      ['coverage','Cobertura'],['routine','Rotina']]} value={tab} onChange={setTab}/>
    {tab === 'guidance' && <Section title="Por onde começar">
      <MentorCards items={data.recommendations}>{row => <>
        <h3>{row.title}</h3><p>{row.detail}</p>
        <div className="button-list">
          {row.topic?.questions > 0 && <Button onClick={() => onStudy({id:row.topic.topic_id,path:row.topic.path,questions:row.topic.questions})}>Abrir tema</Button>}
          {row.topic?.retest_on && !row.topic.questions && <small>Reavalie a partir de {dayLabel(row.topic.retest_on)}.</small>}
          {row.route === 'Resultados' && <Button onClick={() => go('exams', 'results')}>Abrir resultados</Button>}
          {row.route === 'Simulados' && <Button onClick={() => go('exams',row.id === 'feedback_details' ? 'correction' : 'results')}>Abrir provas</Button>}
          {row.route === 'Calendário' && <Button onClick={() => go('agenda')}>Abrir agenda</Button>}
          {row.route === 'Temas em atenção' && <Button onClick={onAttention}>Ver temas em atenção</Button>}
          {row.route === 'Mentor' && <Button onClick={() => setTab('routine')}>Ver rotina</Button>}
          {row.route === 'Meu dia' && <Button onClick={() => go('today')}>Ver plano de hoje</Button>}
          {['Configuração e dados','Minhas provas'].includes(row.route) &&
            <Button onClick={() => go('settings',row.route === 'Minhas provas' ? 'targets' : '')}>Abrir ajustes</Button>}
        </div>
      </>}</MentorCards>
      {!!data.recoveries?.length && <Details title="Melhora confirmada em revisão espaçada">
        <div className="attention-grid">{data.recoveries.map(row => <div className="attention-card" key={labelPath(row.path)}>
          <strong>{row.path.at(-1)}</strong><small>{row.correct}/{row.n} acertos após o último erro em prova ou treino</small>
        </div>)}</div>
      </Details>}
    </Section>}
    {tab === 'topics' && <Section title="Onde agir primeiro">
      <CoverageActions data={data.exam_coverage} onStudy={onStudy}/>
      <Button className="text-button" onClick={onAttention}>Ver todos os temas em atenção</Button>
    </Section>}
    {tab === 'coverage' && <CoverageMentor data={data.exam_coverage} revision={data.token}/>}
    {tab === 'routine' && <>
    <Section title="Ritmo da semana">
      {data.weekly_routine && <div className="stack">
        <Metrics items={[[ 'Questões nesta semana', `${data.weekly_routine.actual} / ${data.weekly_routine.goal}` ],
          ['Carga possível',data.weekly_routine.planned],['Provas completas',data.readiness.exams.length]]}/>
        <Details title="Distribuição da semana">
          <PageTable rows={data.weekly_routine.days} columns={[[ 'Dia',r=>dayLabel(r.day)],['Feitas',r=>r.actual],['Previstas',r=>r.planned],
            ['Atividade',r=>r.estimated_mock?'Simulado · estimativa':({protegido:'Programação protegida',flexivel:'Estudo',realizado:'Realizado',descanso:'Descanso',externo:'Externo',simulado:'Simulado'}[r.kind]||r.kind)]]}/>
        </Details>
      </div>}
      <Details title="Resumo da semana">
        <Metrics items={[[ 'Questões', data.week.total_questions ], ['Em simulados', data.week.mock_questions],
          ['Em treinos por área', data.week.area_questions], ['Respostas em cards', data.week.card_responses]]}/>
      </Details>
    </Section>
    <Section title="Tempo de estudo">
      <ReviewForm prepare={f => ({token: data.token, questions: num(f, 'questions'), cards: num(f, 'cards'), theory: num(f, 'theory')})}
        save={p => study('mentor/checkin', p)} onSaved={() => {resource.refresh(); onSaved('Tempo de estudo atualizado.');}}
        summary={p => <Metrics items={[[ 'Questões (min)', p.questions ], ['Cards (min)', p.cards], ['Teoria (min)', p.theory]]}/>}
        label="Salvar acompanhamento">
        <div className="fields">
          <NumberField label="Minutos em questões" name="questions" max={10080} defaultValue={data.checkin?.questions_minutes || 0} required/>
          <NumberField label="Minutos em flashcards" name="cards" max={10080} defaultValue={data.checkin?.cards_minutes || 0} required/>
          <NumberField label="Minutos em teoria" name="theory" max={10080} defaultValue={data.checkin?.theory_minutes || 0} required/>
        </div>
      </ReviewForm>
    </Section>
    </>}
  </div>}</Load>;
}

function StudyErrors({onSaved}) {
  const [term, setTerm] = useState('');
  const resource = useResource('errors');
  return <Section title="Erros abertos" actions={<a className="text-button" href="/api/study/errors.csv">Exportar erros</a>}>
    <Field label="Buscar tema" value={term} type="search" onChange={event => setTerm(event.target.value)}/>
    <Load resource={resource}>{data => <PageTable rows={data.active.filter(row => fold(labelPath(row.path)).includes(fold(term)))}
      columns={[[ 'Tema', r => labelPath(r.path) ], ['Dia', r => dayLabel(r.day)], ['Motivo', r => data.causes[r.cause]],
        ['Conceito', r => r.note], ['Ações', r => <div className="button-list">
          {[['resolve', 'Marcar como resolvido'], ['void', 'Desconsiderar']].map(([action, label]) => <ConfirmAction key={action}
            title={label} confirm={() => study('errors/close', {key: r.error_key, version: r.version, action})}
            onSaved={() => {resource.refresh(); onSaved('Erro atualizado.');}}><p>{r.path.at(-1)}</p></ConfirmAction>)}
        </div>]]}/>}</Load>
  </Section>;
}
