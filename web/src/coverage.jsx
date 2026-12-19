import React, {useState} from 'react';
import {CoverageCategories} from './coverage-categories.jsx';
import {MentorCards} from './mentor-cards.jsx';
import {Button, Details, Load, Metrics, PageTable, Section, Tabs, dayLabel, percentLabel, useResource} from './study-ui.jsx';

const number = new Intl.NumberFormat('pt-BR');
const actions = {
  reinforce: 'Reforçar', start: 'Começar', measure: 'Ampliar amostra', review: 'Revisar',
};

export function CoverageWidget({data, openMentor}) {
  if (!data?.total) return null;
  return <section className="card coverage-widget" aria-label="Cobertura das provas">
    <div className="row coverage-heading"><h2>Cobertura das provas</h2><strong>{percentLabel(data.practiced_pct)}</strong></div>
    <small>{number.format(data.practiced)} de {number.format(data.total)} temas com pelo menos {data.first_contact_questions ?? 10} questões</small>
    <progress value={data.practiced} max={data.total} aria-label="Temas com primeiro contato completo"/>
    {data.incident_remaining > 0 && <p>{number.format(data.incident_remaining)} temas das bancas ainda abaixo desse limiar.</p>}
    {data.focus && <small className="coverage-focus">{actions[data.focus.action]} · {data.focus.path.at(-1)}</small>}
    <button className="text-button coverage-link" onClick={openMentor}>Ver cobertura e prioridades <span className="chevron" aria-hidden="true"/></button>
  </section>;
}

function CoverageForecast({revision}) {
  const [open, setOpen] = useState(false);
  const forecast = useResource(open ? 'mentor/coverage-forecast?revision=' + encodeURIComponent(revision) : null);
  return <Details title="Previsão para 30, 60 e 90 dias" onToggle={e => setOpen(e.currentTarget.open)}>
    {open && <Load resource={forecast}>{data => data.horizons.length ? <>
      <PageTable rows={data.horizons} columns={[
        ['Até', row => `${dayLabel(row.until)} · ${row.days} dias`],
        ['Temas na agenda', row => row.scope],
        ['Novos individuais', row => row.new_direct],
        ['Novos em grupo', row => row.new_grouped],
        ['Incidentes abaixo de 10 e sem vaga', row => row.incident_without_slot],
        ['Com vaga prevista', row => percentLabel(row.potential_pct)],
        ['Podem atingir 10 questões', row => percentLabel(row.projected_complete_pct)],
      ]}/>
      <small>A previsão usa a quantidade disponível em cada vaga. Subtemas de blocos agrupados contam como vaga e só entram na estimativa de 10 questões quando a distribuição individual está disponível.</small>
      <Details title="Por especialidade">
        {data.rotation_start && <small>Rodízio de cobertura a partir de {dayLabel(data.rotation_start)}. A previsão é recalculada com novos resultados.</small>}
        <PageTable rows={data.specialties || []} columns={[
          ['Especialidade', row => row.path.join(' › ')],
          ['Sem prática', row => row.unpracticed],
          ['1–9 questões', row => row.limited],
          ['Vaga individual', row => row.planned_individual],
          ['Vaga em grupo', row => row.planned_group],
          ['Primeira vaga', row => row.first_gap_date ? dayLabel(row.first_gap_date) : '—'],
          [`Sem vaga até ${dayLabel(data.until)}`, row => row.unplanned],
        ]}/>
      </Details>
    </> : <p>Nenhuma janela futura disponível na rotina atual.</p>}</Load>}
  </Details>;
}

export function CoverageActions({data, onStudy}) {
  const [selected, setSelected] = useState(null);
  const available = Object.keys(actions).filter(id => data.counts[id]);
  const active = available.includes(selected) ? selected : data.focus?.action;
  if (!active) return <p>Nenhum tema com prioridade identificada nesta base.</p>;
  const rows = data.actions[active];
  return <div className="stack">
    <Tabs label="Tipo de prioridade" items={available.map(id => [id, `${actions[id]} (${data.counts[id]})`])}
      value={active} onChange={setSelected}/>
    <MentorCards key={active} items={rows} label={actions[active]}>{row => <>
        <div className="row coverage-action">
          <div className="coverage-topic-name">
            <strong>{row.path.at(-1)}</strong>
            <small>{row.path.slice(0, -1).join(' › ')}</small>
          </div>
          {row.questions > 0 && <Button onClick={() => onStudy({id: row.topic_id, path: row.path, questions: row.questions})}>Abrir tema</Button>}
        </div>
        <p>{row.reason}</p>
        <Details title="Ver evidência" data-coverage-evidence>
          <div className="coverage-evidence">
            <small>{row.exposure ? `${number.format(row.exposure)} questões no histórico` : 'Sem questões no histórico'}</small>
            {row.sample > 0 && <small>{row.correct}/{row.sample} acertos em novas ou mistas ({percentLabel(row.accuracy_pct)})</small>}
            {row.errors > 0 && <small>Erros em {row.errors} {row.errors === 1 ? 'prova ou treino' : 'provas ou treinos'}</small>}
            {row.incidences.map(item => <small key={item.institutions.join('|')}>
              {item.unit === 'questoes' ? `${number.format(item.value)} ${item.value === 1 ? 'questão' : 'questões'}` : percentLabel(item.value)} · {item.institutions.join(', ')}
            </small>)}
            <small>{row.age === null ? 'Último contato sem data' : `${row.age} dias sem contato`}</small>
            {row.scheduled && <small>Na agenda em {dayLabel(row.scheduled)}</small>}
            {row.retest_on && <small>Confirme em revisão espaçada a partir de {dayLabel(row.retest_on)}</small>}
            {row.questions > 0 && <small>Bloco sugerido de {row.questions} questões</small>}
          </div>
        </Details>
    </>}</MentorCards>
  </div>;
}

export function CoverageMentor({data, revision}) {
  if (!data?.total) return <Section title="Cobertura das provas"><p>Importe o Planner para medir a cobertura por tema.</p></Section>;
  return <Section title="Cobertura das provas">
    <Metrics items={[
      ['Primeiro contato completo', `${number.format(data.practiced)} de ${number.format(data.total)}`],
      ['Incidência coberta com 10+ questões', data.incidence_pct === null ? 'Sem dados' : percentLabel(data.incidence_pct)],
      ['Temas incidentes abaixo de 10', number.format(data.incident_remaining)],
    ]}/>
    <CoverageCategories revision={revision}/>
    <Details title="Cobertura por área e por banca">
      <PageTable rows={data.areas} columns={[
        ['Grande área', row => row.area],
        ['Com 10+ questões', row => `${row.practiced}/${row.total} (${percentLabel(row.practiced_pct)})`],
        ['Incidência coberta', row => percentLabel(row.incidence_pct)],
        ['Incidentes abaixo de 10', row => row.incident_remaining],
      ]}/>
      {data.sources.length > 0 && <PageTable rows={data.sources} columns={[
        ['Banca ou conjunto', row => row.institutions.join(', ')],
        ['Temas na fonte', row => row.matched],
        ['Incidência coberta', row => percentLabel(row.incidence_pct)],
        ['Incidentes abaixo de 10', row => row.incident_remaining],
        ['Fonte de', row => dayLabel(row.observed_date)],
      ]}/>}
      <small>O percentual usa a incidência específica das tabelas importadas. Uma tabela conjunta só permite avaliar as bancas em conjunto.</small>
    </Details>
    <Details title="O que já foi confirmado">
      <Metrics items={[
        ['Sem questões registradas', data.unseen], ['Prática de 1 a 9 questões', data.partial],
        ['Prática em acervos abaixo de 10', data.small_bank],
        ['1ª revisão medida', data.first_review], ['2ª revisão medida', data.second_review],
        ['Temas fortes com revisão em dia', data.maintenance],
        ['Histórico sem ciclo datado', data.history_without_cycle],
      ]}/>
      <small>O primeiro contato exige {data.first_contact_questions ?? 10} questões registradas. Revisões medidas exigem registros espaçados. A referência geral para triagem do Mentor é {percentLabel(data.triage_accuracy)}.</small>
    </Details>
    <CoverageForecast revision={revision}/>
  </Section>;
}
