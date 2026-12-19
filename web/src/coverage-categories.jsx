import React, {useState} from 'react';
import {Button, Choose, Details, Field, Load, Metrics, Toggle, dayLabel, fold, percentLabel, useResource} from './study-ui.jsx';

const number = new Intl.NumberFormat('pt-BR');
const quantity = (value, singular, plural) => `${number.format(value)} ${value === 1 ? singular : plural}`;
const pageSize = 10;

function CategoryTopic({topic}) {
  const label = topic.reasons.length ? 'Bloco próprio' : topic.group ? 'Em agrupamento' : 'Individual no plano';
  return <Details title={<span className="category-item-label">
    <span>{topic.path.at(-1)}</span>
    <small className={topic.reasons.length ? 'category-own' : undefined}>{label}</small>
  </span>}>
    <div className="category-topic-facts">
      <small>{topic.path.slice(0, -1).join(' › ')}</small>
      {topic.reasons.length > 0 && <p>{topic.reasons.join(' · ')}</p>}
      <small>{topic.exposure ? quantity(topic.exposure, 'questão no histórico', 'questões no histórico') : 'Sem prática registrada'}</small>
      {topic.contact_status === 'partial' && <small>Primeiro contato em andamento</small>}
      {topic.contact_status === 'small_bank' && <small>Prática registrada em acervo menor que 10 questões</small>}
      {topic.sample && <small>{topic.sample.join('/')} acertos em questões novas ou mistas</small>}
      {topic.bank > 0 && <small>{quantity(topic.bank, 'questão no acervo', 'questões no acervo')}</small>}
      {topic.incidences.map(item => <small key={item.institutions.join('|')}>
        {item.unit === 'questoes' ? quantity(item.value, 'questão', 'questões') : percentLabel(item.value)} · {item.institutions.join(', ')}
      </small>)}
      {topic.last_contact && <small>Último contato em {dayLabel(topic.last_contact)}</small>}
      {topic.reserved && <small>Reserva em {dayLabel(topic.reserved)}</small>}
      {topic.group && <small>Agrupamento atual · {topic.group.slice(1).join(' › ')}</small>}
    </div>
  </Details>;
}

function Category({data, topics, initiallyOpen}) {
  const [open, setOpen] = useState(initiallyOpen);
  return <Details open={open} onToggle={event => setOpen(event.currentTarget.open)}
    title={<span className="category-item-label">
      <span>{data.path.slice(1).join(' › ') || data.path[0]}</span>
      <small>{number.format(data.practiced)}/{number.format(data.total)} com 10+ questões
        {data.individual > 0 && ` · ${quantity(data.individual, 'bloco próprio', 'blocos próprios')}`}
      </small>
    </span>}>
    {open && <>
      <div className="category-overview">
        <small>{data.path[0]} · {quantity(data.incident_remaining, 'tema incidente abaixo de 10', 'temas incidentes abaixo de 10')}</small>
        {data.incidence_pct !== null && <>
          <small>{percentLabel(data.incidence_pct)} da incidência conhecida coberta</small>
          <progress value={data.incidence_pct} max={100} aria-label="Incidência conhecida coberta"/>
        </>}
      </div>
      <div className="category-subtopics">{topics.map(topic => <CategoryTopic key={topic.topic_id} topic={topic}/>)}</div>
    </>}
  </Details>;
}

function CategoryBrowser({data}) {
  const [query, setQuery] = useState('');
  const [area, setArea] = useState('');
  const [onlyIndividual, setOnlyIndividual] = useState(false);
  const [shown, setShown] = useState(pageSize);
  if (!data.total) return <p>Importe o Planner para ver os subtemas por categoria.</p>;
  const search = fold(query.trim());
  const areas = [...new Set(data.categories.map(category => category.path[0]))].sort((a, b) => a.localeCompare(b, 'pt-BR'));
  const filtered = data.categories.filter(category => !area || area === category.path[0]).flatMap(category => {
    const whole = fold(category.path.join(' ')).includes(search);
    const topics = category.topics.filter(topic =>
      (!onlyIndividual || topic.reasons.length) && (whole || fold(topic.path.join(' ')).includes(search)));
    return topics.length ? [{category, topics}] : [];
  });
  const matchingTopics = filtered.reduce((sum, item) => sum + item.topics.length, 0);
  return <div className="stack">
    <Metrics items={[
      ['Categorias', number.format(data.categories.length)],
      ['Subtemas com 10+ questões', `${number.format(data.practiced)} de ${number.format(data.total)}`],
      ['Para bloco próprio', number.format(data.individual)],
    ]}/>
    <div className="fields category-filters">
      <Field label="Buscar categoria ou subtema" type="search" value={query} placeholder="Ex. infecções congênitas"
        onChange={event => {setQuery(event.target.value); setShown(pageSize);}}/>
      <Choose label="Grande área" value={area} options={[[ '', 'Todas' ], ...areas.map(name => [name, name])]}
        onChange={event => {setArea(event.target.value); setShown(pageSize);}}/>
    </div>
    <Toggle label="Apenas subtemas para bloco próprio" checked={onlyIndividual}
      onChange={event => {setOnlyIndividual(event.target.checked); setShown(pageSize);}}/>
    <small role="status">{filtered.length
      ? quantity(filtered.length, 'categoria', 'categorias') + ' · ' + quantity(matchingTopics, 'subtema', 'subtemas')
      : 'Nenhum subtema com esses filtros.'}</small>
    <div className="category-list">
      {filtered.slice(0, shown).map(({category, topics}, index) =>
        <Category key={JSON.stringify([category.path, search, onlyIndividual])} data={category} topics={topics}
          initiallyOpen={Boolean(search) && index === 0}/>)}
    </div>
    {shown < filtered.length &&
      <Button className="category-more" onClick={() => setShown(value => value + pageSize)}>Mostrar mais categorias</Button>}
  </div>;
}

export function CoverageCategories({revision}) {
  const [opened, setOpened] = useState(false);
  const resource = useResource(opened ? 'mentor/coverage-categories?revision=' + encodeURIComponent(revision) : null);
  return <Details title="Cobertura por categorias" onToggle={event => {
    if (event.currentTarget.open) setOpened(true);
  }}>
    {opened && <Load resource={resource}>{data => <CategoryBrowser data={data}/>}</Load>}
  </Details>;
}
