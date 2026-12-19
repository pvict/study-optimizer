import React, {useState} from 'react';
import {CardsImportForm, HtmlFields, htmlSource} from './flashcards.jsx';
import {ReportTools} from './reports.jsx';
import {RoutineForm} from './study-day.jsx';
import {GuideTools, Scenarios} from './tools.jsx';
import {
  Button, Choose, ConfirmAction, Details, Field, Load, Metrics, Modal, NumberField, PageTable, Pager, ReviewForm, Section,
  Tabs, Toggle, dayLabel, fold, integer, labelPath, num, opt, optionalNum, study, useResource,
} from './study-ui.jsx';

const groupingModes = [['osler', 'Temas separados'], ['balanced', 'Grupos recomendados'], ['custom', 'Escolher categorias']];

export function Settings({onSaved, section, onSectionChange}) {
  return <>
    <header><h1>Configuração e dados</h1></header>
    <div className="stack">
      <Tabs label="Configuração" value={section} onChange={onSectionChange} items={[
        ['routine', 'Rotina'], ['targets', 'Minhas provas'], ['groups', 'Agrupamentos'], ['institutions', 'Instituições'],
        ['data', 'Atualizar dados'], ['library', 'Biblioteca'], ['backup', 'Backup'],
      ]}/>
      {section === 'routine' && <div className="stack">
        <Section title="Meta e rotina"><RoutineForm onSaved={onSaved}/></Section>
        <ReviewStrategy onSaved={onSaved}/>
        <Section title="Parâmetros e calibração"><Parameters onSaved={onSaved}/></Section>
        <Details title="Roteiro simplificado"><GuideTools onSaved={onSaved}/></Details>
      </div>}
      {section === 'targets' && <div className="stack"><Targets onSaved={onSaved}/>
        <Section title="Pesos e revisão final"><ExamPreparation onSaved={onSaved}/></Section>
      </div>}
      {section === 'groups' && <Grouping onSaved={onSaved}/>}
      {section === 'institutions' && <Institutions onSaved={onSaved}/>}
      {section === 'data' && <DataUpdates onSaved={onSaved}/>}
      {section === 'library' && <Library onSaved={onSaved}/>}
      {section === 'backup' && <Backups onSaved={onSaved}/>}
    </div>
  </>;
}

function Parameters({onSaved}) {
  const [open, setOpen] = useState(false);
  const [showCalibration, setShowCalibration] = useState(false);
  const resource = useResource(open ? 'parameters' : null);
  const calibration = useResource(showCalibration ? 'parameters/calibration' : null);
  return <Details title="Versões de parâmetros" onToggle={e => setOpen(e.currentTarget.open)}>
    <Load resource={resource}>{data => <>
      <ReviewForm prepare={f => ({id: data.current.id, version: num(f, 'version')})} save={p => study('parameters', p)}
        summary={p => <p>Usar a versão {p.version} dos parâmetros do algoritmo.</p>}
        label="Aplicar versão" onSaved={() => {resource.refresh(); onSaved('Versão dos parâmetros atualizada.');}}>
        <Choose label="Versão cadastrada" name="version" defaultValue={data.current.parameters.version}
          options={data.versions.map(row => [row.version, `Versão ${row.version}`])}/>
      </ReviewForm>
      <Details title="Valores e histórico">
        <PageTable rows={Object.entries(data.current.parameters)} columns={[[ 'Parâmetro', ([name]) => name ], ['Valor', ([,value]) => value]]}/>
        <PageTable rows={data.history} columns={[[ 'Seleção', row => dayLabel(row.created_at) ], ['Versão', row => row.parameter_version]]}/>
      </Details>
      <Details title="Acerto por intervalo" onToggle={e => setShowCalibration(e.currentTarget.open)}>
        <Load resource={calibration}>{report => <PageTable rows={report.rows.filter(r => r.measurement === 'repeat_accuracy' && r.n_sessions)}
          columns={[[ 'Intervalo', r => `${r.lag_min_days}–${r.lag_max_days} dias` ], ['Acerto (%)', r => r.value ],
            ['Questões', r => r.n_attempts], ['Sessões', r => r.n_sessions], ['Amostra', r => r.warning || 'Descritiva']]}/>}</Load>
      </Details>
    </>}</Load>
  </Details>;
}

function ExamPreparation({onSaved}) {
  const targets = useResource('targets');
  const profile = useResource('profile');
  return <Load resource={targets}>{rows => <Load resource={profile}>{data => <>
    {rows.length === 0 ? <p className="muted">Cadastre uma prova para montar a revisão final.</p> : <>
      <Details title="Revisão final antes da prova">
        <ReviewForm prepare={f => study('final-review/preview', {
          target_id: f.get('target'), start: f.get('start'), questions: num(f, 'questions'),
        })} save={p => study('final-review/apply', {preview: p.preview})} label="Aplicar revisão final" reviewLabel="Ver prévia"
          summary={p => <>
            <p>Prova em {dayLabel(p.exam_date)} · descanso em {dayLabel(p.rest_day)}.</p>
            <PageTable rows={p.rows} columns={[[ 'Dia', r => dayLabel(r.date) ], ['Tema', r => r.path.at(-1)],
              ['Questões', r => r.questions], ['Critério', r => r.basis]]}/>
          </>} onSaved={() => onSaved('Revisão final programada.')}>
          <Choose label="Prova" name="target" options={rows.map(row => [row.target_id, row.target.institution])}/>
          <div className="fields">
            <Field label="Início da revisão final" name="start" type="date" required/>
            <NumberField label="Questões por dia" name="questions" min={1} max={1000}
              defaultValue={data.configured_profile.max_questions} required/>
          </div>
        </ReviewForm>
      </Details>
      <Details title="Comparar pesos das provas">
        <ReviewForm prepare={f => study('weights/preview', {
          approach_days: num(f, 'approach'), weights: Object.fromEntries(rows.map(r => [r.target_id, num(f, r.target_id)])),
        })} save={p => study('weights/apply', {preview: p.preview})} summary={p => <>
          <p>{p.rank_changes.length} temas com alteração de prioridade.</p>
          <PageTable rows={p.rank_changes.slice(0, 30)} columns={[[ 'Tema', r => labelPath(r.path) ],
            ['Antes', r => r.before_priority], ['Proposta', r => r.after_priority]]}/>
        </>} label="Aplicar pesos" reviewLabel="Ver prévia" onSaved={() => {profile.refresh(); onSaved('Pesos atualizados.');}}>
          <div className="fields">
            {rows.map(row => <NumberField key={row.target_id} label={row.target.institution} name={row.target_id} max={100}
              step="0.1" defaultValue={data.configured_profile.exam_weights[row.target_id] ?? 1} required/>)}
            <NumberField label="Janela de aproximação (dias)" name="approach" min={1} max={365}
              defaultValue={data.configured_profile.approach_days} required/>
          </div>
        </ReviewForm>
      </Details>
    </>}
  </>}</Load>}</Load>;
}

function ReviewStrategy({onSaved}) {
  const resource = useResource('profile');
  return <Section title="Estratégia de revisão">
    <Details title="Comparar estratégias e retornos">
      <Load resource={resource}>{data => <StrategyForm key={data.id} data={data} onSaved={() => {
        resource.refresh(); onSaved('Estratégia de revisão atualizada.');
      }}/>}</Load>
    </Details>
  </Section>;
}

function StrategyForm({data, onSaved}) {
  const profile=data.configured_profile;
  const [strategy,setStrategy]=useState(profile.review_strategy);
  const [weekly,setWeekly]=useState(profile.review_strategy==='coverage_v3' ? (profile.weekly_questions ?? 425) : (profile.weekly_questions || 425));
  return <ReviewForm prepare={f => study('strategy/preview', {strategy, return_mode: f.get('return_mode'),
    ...(strategy==='coverage_v3' ? {weekly_questions:Number(weekly)} : {})})}
    save={p => study('strategy/apply', {preview:p.preview})} summary={p => <StrategyPreview preview={p}/>}
    onSaved={onSaved} reviewLabel="Ver prévia" label="Aplicar estratégia">
    <Choose label="Política de revisão" name="strategy" value={strategy} onChange={e=>setStrategy(e.target.value)} options={[
      ['legacy_v1','Anterior · convicção'],['balanced_v2','Equilibrada · acerto e amostra'],['coverage_v3','Cobertura e retenção'],
    ]}/>
    <Choose label="Retornos de erros e chutes" name="return_mode" defaultValue={profile.return_mode} options={[
      ['linked','Retorno vinculado'],['theme','Revisão por tema'],
    ]}/>
    {strategy==='coverage_v3' && <>
      <NumberField label="Meta semanal de questões (0 desliga)" min={0} max={7000} value={weekly} onChange={e=>setWeekly(e.target.value)} required/>
      <Details title="Como funciona"><small>A meta inclui questões de listas e provas. A rotina distribui a carga até o limite de cada dia; compromissos e registros permanecem protegidos. Bons resultados com amostra suficiente permitem intervalos maiores.</small></Details>
    </>}
  </ReviewForm>;
}

function StrategyPreview({preview:p}) {
  const value=(r,key)=>`${integer.format(r.before[key])} → ${integer.format(r.after[key])}`;
  const [page,setPage]=useState(1), perPage=12;
  const week=p.after.weekly_routine;
  return <div className="stack">
    <Metrics items={[[ 'Unidades de estudo', `${p.before.planning_units} → ${p.after.planning_units}` ],
      ['Questões restantes hoje',`${p.before.today_questions} → ${p.after.today_questions}`]]}/>
    {week && <><Metrics items={[[ 'Meta semanal',week.goal ],['Carga possível nesta semana',week.planned]]}/>
      {week.shortfall>0 && <p className="notice">Faltam {week.shortfall} vagas para a meta semanal dentro da rotina atual. Os limites não serão ultrapassados.</p>}</>}
    <PageTable rows={p.horizons||[]} columns={[[ 'Horizonte',r=>`${r.days} dias`],
      ['Temas no escopo',r=>value(r,'individual_scope')],['Novos no escopo',r=>value(r,'new_individual_scope')],
      ['Reforços de prova',r=>value(r,'reinforced_topics')],['Questões de listas e treinos',r=>value(r,'questions')]]}/>
    <small>Prévia de próximos contatos, não resultados futuros. O escopo de um agrupamento não comprova que todos os subtemas foram praticados.</small>
    {p.new_groups?.length>0 && <Details title={`Novos agrupamentos (${p.new_groups.length})`}>
      <PageTable rows={p.new_groups.slice((page-1)*perPage,page*perPage)} columns={[
        ['Categoria',r=>labelPath(r.path.slice(0,-1))],['Subtemas',r=>r.members.map(m=>m.at(-1)).join(' · ')],
      ]}/><Pager page={page} pages={Math.ceil(p.new_groups.length/perPage)} onChange={setPage}/>
    </Details>}
  </div>;
}

function Institutions({onSaved}) {
  const resource = useResource('institutions');
  return <Load resource={resource}>{data => <Section title="Instituições e incidências">
    <ReviewForm prepare={f => ({id: data.id || 0, names: String(f.get('names')).split('\n').map(s => s.trim()).filter(Boolean)})}
      save={p => study('institutions', p)} summary={p => <p>{p.names.join(' · ') || 'Usar o conjunto original das tabelas.'}</p>}
      label="Salvar instituições" onSaved={() => {resource.refresh(); onSaved('Instituições atualizadas.');}}>
      <Field label="Instituições-alvo (uma por linha)"><textarea name="names" rows={6}
        defaultValue={data.settings.institutions.join('\n')}/></Field>
    </ReviewForm>
    <Details title="Fontes de incidência">
      <PageTable rows={data.sources} columns={[[ 'Captura', r => dayLabel(r.observed_date) ],
        ['Instituições', r => r.institutions.join(', ')], ['Unidade', r => r.unit], ['Arquivo', r => r.filename]]}/>
    </Details>
  </Section>}</Load>;
}

function Targets({onSaved}) {
  const resource = useResource('targets');
  const [edit, setEdit] = useState(null);
  const [busy, setBusy] = useState(false);
  function done(message) {setEdit(null); resource.refresh(); onSaved(message);}
  const target = edit?.target;
  return <Section title="Provas-alvo" actions={<Button primary onClick={() => setEdit({})}>Cadastrar prova</Button>}>
    <Load resource={resource}>{data => <PageTable rows={data} columns={[
      ['Instituição', row => row.target.institution], ['Data', row => dayLabel(row.target.exam_date)],
      ['Corte de referência', row => `${row.target.cutoff_score}/${row.target.max_score}`],
      ['Ações', row => <div className="button-list">
        <Button onClick={() => setEdit(row)}>Editar</Button>
        <ConfirmAction title="Desconsiderar" confirm={() => study('targets/void', {key: row.target_id, version: row.version})}
          onSaved={() => done('Prova desconsiderada.')}><p>{row.target.institution}</p></ConfirmAction>
      </div>],
    ]}/>}</Load>
    {edit && <Modal title={target ? 'Editar prova' : 'Cadastrar prova'} busy={busy} onClose={() => setEdit(null)}>
      <ReviewForm onBusy={setBusy} onCancel={() => setEdit(null)} label="Salvar prova" prepare={f => ({
        key: edit.target_id || null, version: edit.version || 0, institution: String(f.get('institution')).trim(),
        exam_date: f.get('exam_date'), cutoff_score: num(f, 'cutoff_score'), max_score: num(f, 'max_score'),
        cutoff_source: String(f.get('cutoff_source')).trim(), exam_year: optionalNum(f, 'exam_year'),
        registration_deadline: opt(f, 'deadline'), cutoff_confidence: f.get('confidence'), score_basis: f.get('basis'),
        notes: String(f.get('notes') || ''),
      })} save={p => study('targets', p)} onSaved={() => done('Prova salva.')}
      summary={p => <p>{p.institution} · {dayLabel(p.exam_date)} · corte {p.cutoff_score}/{p.max_score}</p>}>
        <Field label="Instituição" name="institution" maxLength={200} required defaultValue={target?.institution || ''}/>
        <div className="fields">
          <Field label="Data da prova" name="exam_date" type="date" defaultValue={target?.exam_date || ''} required/>
          <NumberField label="Nota de corte" name="cutoff_score" step="any" defaultValue={target?.cutoff_score ?? ''} required/>
          <NumberField label="Nota máxima" name="max_score" min={0.01} step="any" defaultValue={target?.max_score ?? 100} required/>
        </div>
        <Field label="Fonte do corte" name="cutoff_source" maxLength={200} defaultValue={target?.cutoff_source || ''} required/>
        <Details title="Inscrição, escala e observações">
          <div className="fields">
            <Field label="Prazo de inscrição" name="deadline" type="date" defaultValue={target?.registration_deadline || ''}/>
            <NumberField label="Ano da edição" name="exam_year" min={1900} max={9999} defaultValue={target?.exam_year ?? ''}/>
            <Choose label="Confiança na fonte" name="confidence" defaultValue={target?.cutoff_confidence || 'informado'}
              options={[[ 'informado', 'Informado' ], ['conferido', 'Conferido'], ['estimado', 'Estimado']]}/>
            <Choose label="Escala do corte" name="basis" defaultValue={target?.score_basis || 'nao_informada'}
              options={[[ 'nao_informada', 'Não informada' ], ['percentual_objetivo', 'Percentual objetivo'], ['pontuacao_ponderada', 'Ponderada']]}/>
          </div>
          <Field label="Observações"><textarea name="notes" rows={3} maxLength={2000} defaultValue={target?.notes || ''}/></Field>
        </Details>
      </ReviewForm>
    </Modal>}
  </Section>;
}

function Grouping({onSaved}) {
  const resource = useResource('groupings');
  return <Load resource={resource}>{data => <GroupingForm data={data} onSaved={() => {
    resource.refresh();
    onSaved('Divisão recalculada e backup salvo.');
  }}/>}</Load>;
}

function GroupingForm({data, onSaved}) {
  const [mode, setMode] = useState(data.mode);
  const [paths, setPaths] = useState(data.paths.map(labelPath));
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [groupPage,setGroupPage]=useState(1);
  const [groupSearch,setGroupSearch]=useState('');
  const rows = data.candidates.filter(r => fold(labelPath(r.path)).includes(fold(search)));
  const groups=(data.active_groups || []).filter(r => fold([...r.path,...r.members.map(m=>m.at(-1))].join(' ')).includes(fold(groupSearch)));
  return <Section title="Divisão das revisões">
    {!!data.active_groups?.length && <Details title={`${data.active_groups.length} grupos na agenda · ${data.planning_units} unidades`}>
      <Field label="Buscar grupo ou subtema" type="search" value={groupSearch} onChange={e=>{setGroupSearch(e.target.value);setGroupPage(1);}}/>
      <PageTable rows={groups.slice((groupPage-1)*12,groupPage*12)} columns={[
        ['Grupo',r=>labelPath(r.path)],['Subtemas',r=><Details title={`${r.members.length} subtemas`}>
          <ul>{r.members.map(path=><li key={labelPath(path)}>{path.at(-1)}</li>)}</ul>
        </Details>],
      ]}/><Pager page={groupPage} pages={Math.ceil(groups.length/12)} onChange={setGroupPage}/>
    </Details>}
    <ReviewForm prepare={() => study('groupings/preview', {mode, paths: mode === 'custom'
      ? data.candidates.filter(row => paths.includes(labelPath(row.path))).map(row => row.path) : []})}
      save={p => study('groupings/apply', {preview: p.preview})} label="Aplicar divisão" reviewLabel="Comparar calendário"
      onSaved={onSaved} summary={p => <>
        <Metrics items={[[ 'Unidades atuais', p.before_units ], ['Unidades propostas', p.after_units],
          ['Grupos', p.groups.length], ['Dias alterados', p.changes.length]]}/>
        <Details title="O que muda no calendário"><PageTable rows={p.changes} columns={[
          ['Data', r => dayLabel(r.date)], ['Antes', r => r.before.items.map(i => `${i.path.at(-1)} (${i.questions})`).join(' · ')],
          ['Depois', r => r.after.items.map(i => `${i.path.at(-1)} (${i.questions})`).join(' · ')],
        ]}/></Details>
        <p>Um backup integral será salvo antes de aplicar esta divisão.</p>
      </>}>
      <Choose label="Divisão das revisões" options={groupingModes} value={mode} onChange={event => setMode(event.target.value)}/>
      <Field label="Buscar categoria" type="search" value={search} onChange={event => {setSearch(event.target.value); setPage(1);}}/>
      <PageTable rows={rows.slice((page-1)*20, page*20)} columns={[
        ['Categoria', r => labelPath(r.path)], ['Sugestão', r => r.recommended ? 'Recomendado' : r.eligible ? 'Disponível' : 'Separado'],
        ['Subtemas', r => <Details title={`${r.member_paths.length} subtemas`}><p>{r.reason}</p>
          <ul>{r.member_paths.map(path => <li key={labelPath(path)}>{path.at(-1)}</li>)}</ul></Details>],
        ...(mode === 'custom' ? [['Agrupar', r => r.eligible && <Toggle label="Incluir" checked={paths.includes(labelPath(r.path))}
          onChange={event => setPaths(event.target.checked ? [...paths, labelPath(r.path)] : paths.filter(path => path !== labelPath(r.path)))}/>]] : []),
      ]}/>
      <Pager page={page} pages={Math.ceil(rows.length/20)} onChange={setPage}/>
    </ReviewForm>
    {data.history.length > 0 && <Details title="Alterações anteriores">
      <PageTable rows={data.history} columns={[
        ['Data', r => dayLabel(r.created_day)], ['Configuração anterior', r => groupingModes.find(([id]) => id === r.previous?.grouping_mode)?.[1]],
        ['Ação', r => r.previous && <Button onClick={() => {
          setMode(r.previous.grouping_mode); setPaths(r.previous.grouping_paths.map(labelPath));
        }}>Preparar reversão</Button>],
      ]}/>
    </Details>}
  </Section>;
}

function DataUpdates({onSaved}) {
  const resource = useResource('planner/import');
  const [section, setSection] = useState('planner');
  const [withIncidence, setWithIncidence] = useState(false);
  return <Section title="Atualizar dados">
    <Tabs label="Dados a atualizar" items={[[ 'planner', 'Planner de questões' ], ['cards', 'Flashcards de erros' ]]}
      value={section} onChange={setSection}/>
    <Load resource={resource}>{data => section === 'cards' ? <CardsImportForm day={data.day} onSaved={onSaved}/>
      : <div className="stack">
        <ReviewForm prepare={async f => study('planner/import/preview', {...await htmlSource(f), day: f.get('day'),
          include_incidence: withIncidence, institutions: String(f.get('institutions') || '').split(';').map(s => s.trim()).filter(Boolean),
          preserve_missing_incidence: f.has('preserve'),
        })} save={p => study('planner/import/apply', {preview: p.preview})}
          onSaved={() => {resource.refresh(); onSaved('Planner atualizado.');}} reviewLabel="Ver prévia" label="Atualizar Planner"
          summary={p => <>
            <Metrics items={[[ 'Temas recebidos', p.received_rows ], ['Reconhecidos', p.matched_rows],
              ['Temas anteriores preservados', p.preserved_topics]]}/>
            <small>Data usada para calcular o último contato · {dayLabel(p.observed_date)}</small>
            {p.duplicate_id && <p>Esta captura já consta no histórico.</p>}
            {p.warnings?.length > 0 && <Details title="Avisos da captura">
              <ul>{p.warnings.map(warning => <li key={warning}>{warning}</li>)}</ul>
            </Details>}
            {(p.comparison || []).length > 0 && <Details title="Comparar dados dos temas">
              <PageTable columns={Object.keys(p.comparison[0]).map(key => [key, row => row[key]])} rows={p.comparison}/>
            </Details>}
          </>}>
          <HtmlFields label="Tabela do Planner (HTML ou TXT)" day={data.day}/>
          <Toggle label="Atualizar também a incidência" checked={withIncidence} onChange={e => setWithIncidence(e.target.checked)}/>
          {withIncidence && <>
            <Field label="Instituições separadas por ponto e vírgula" name="institutions" defaultValue={data.institutions.join('; ')} required/>
            <Toggle label="Preservar a incidência dos temas ausentes nesta captura" name="preserve"/>
          </>}
        </ReviewForm>
        <Details title="Histórico de capturas do Planner"><PageTable rows={data.history} columns={[
          ['Captura', r => dayLabel(r.observed_date)], ['Arquivo', r => r.filename], ['Temas', r => r.received_rows],
        ]}/></Details>
      </div>}</Load>
  </Section>;
}

async function filePayload(form, allowed) {
  const file = form.get('file');
  if (!file?.size || !file.name.toLowerCase().endsWith(allowed)) throw new Error(`Escolha um arquivo ${allowed.toUpperCase()}.`);
  if (file.size > 19_000_000) throw new Error('O arquivo deve ter até 19 MB para este envio.');
  const url = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(new Error('Não foi possível ler o arquivo.'));
    reader.readAsDataURL(file);
  });
  return {filename: file.name, contents: url.slice(url.indexOf(',') + 1)};
}

function Library({onSaved}) {
  const resource = useResource('library');
  const [inspect, setInspect] = useState(null);
  return <Section title="Biblioteca de relatórios">
    <Load resource={resource}>{data => <PageTable rows={data} columns={[
      ['Nome', r => r.filename], ['Tipo', r => r.kind], ['Data do relatório', r => dayLabel(r.report_date)],
      ['Arquivo', r => <div className="button-list">
        <Button onClick={() => setInspect(r.file_sha256)}>Inspecionar</Button>
        <a className="text-button" href={`/api/study/library/${r.file_sha256}/pdf`}>PDF original</a>
      </div>],
    ]}/>}</Load>
    <Details title="Importar relatório PDF">
      <ReviewForm prepare={async f => study('library/preview', await filePayload(f, '.pdf'))}
        save={p => study('library/apply', {preview: p.preview})} label="Importar relatório" reviewLabel="Ver prévia"
        summary={p => <p>{p.filename} · {p.kind} · {p.pages} páginas · {p.rows} linhas · {dayLabel(p.day)}</p>}
        onSaved={() => {resource.refresh(); onSaved('Relatório processado.');}}>
        <Field label="Relatório PDF" name="file" type="file" accept=".pdf,application/pdf" required/>
      </ReviewForm>
    </Details>
    <Details title="Ferramentas de relatórios" open={new URLSearchParams(location.search).has('lote') || undefined}>
      <Load resource={resource}>{data => <ReportTools sources={data} onSaved={onSaved}/>}</Load>
    </Details>
    {inspect && <ReportDialog id={inspect} onClose={() => setInspect(null)}/>}
  </Section>;
}

function ReportDialog({id, onClose}) {
  const resource = useResource(`library/${id}`);
  const [page, setPage] = useState(1);
  return <Modal title="Inspecionar relatório" onClose={onClose}>
    <Load resource={resource}>{data => <>
      <p>{data.filename} · {dayLabel(data.day)} · {integer.format(data.rows.length)} linhas</p>
      <a className="text-button" href={`/api/study/library/${id}/csv`}>Baixar tabela CSV</a>
      {data.rows.length > 0 && <PageTable columns={Object.keys(data.rows[0]).slice(0, 8).map(key => [key, r => String(r[key] ?? '—')])}
        rows={data.rows.slice((page-1)*15, page*15)}/>}
      <Pager page={page} pages={Math.ceil(data.rows.length/15)} onChange={setPage}/>
    </>}</Load>
  </Modal>;
}

function Backups({onSaved}) {
  return <Section title="Backup e restauração">
    <a className="button primary" href="/api/study/backup">Baixar backup verificado</a>
    <Details title="Restaurar outro backup">
      <p>Baixe uma cópia atual. A restauração passa a valer em todos os dispositivos conectados.</p>
      <ReviewForm prepare={async f => study('backup/restore/preview', await filePayload(f, '.zip'))}
        save={p => study('backup/restore/apply', {preview: p.preview})}
        summary={p => <p>Backup verificado · {p.summary.file_count} arquivos.</p>}
        reviewLabel="Verificar backup" label="Restaurar histórico"
        onSaved={() => onSaved('Histórico restaurado.')}>
        <Field label="Backup ZIP" name="file" type="file" accept=".zip,application/zip" required/>
      </ReviewForm>
    </Details>
  </Section>;
}

export function Replanning({onSaved, onExams}) {
  const resource = useResource('replan');
  const [mode, setMode] = useState('replan');
  function done(message) {resource.refresh(); onSaved(message);}
  return <Section title="Reorganizar agenda">
    <Tabs label="Reorganização" items={[[ 'replan', 'Distribuir atrasos' ], ['prevention', 'Prevenir atrasos' ]]}
      value={mode} onChange={setMode}/>
    <Load resource={resource}>{data => <>
      <ReviewForm key={mode} prepare={f => study(`${mode}/preview`, {
        start: f.get('start'), days: num(f, 'days'), mode: f.get('mode'),
        selected: mode === 'replan' && f.getAll('topic').length ? f.getAll('topic') : null, extra_questions: num(f, 'extra'),
      })} save={p => study(`${mode}/apply`, {preview: p.preview})}
        summary={p => mode === 'replan' ? <PageTable rows={p.rows} columns={[
          ['Tema', r => r.path.at(-1)], ['Nova data', r => dayLabel(r.date)], ['Questões', r => r.questions],
        ]}/> : <PageTable rows={p.comparison_rows} columns={[
          ['Tema', r => r.path.at(-1)], ['Pendência atual', r => dayLabel(r.before_first_pending)],
          ['Na prévia', r => dayLabel(r.after_first_pending)], ['Próxima revisão', r => dayLabel(r.next_planned_review)],
        ]}/>} reviewLabel="Ver prévia" label="Aplicar distribuição"
        onSaved={() => done('Agenda reorganizada.')}>
        <div className="fields">
          <Field label="Início" name="start" type="date" min={data.day} defaultValue={data.day} required/>
          <NumberField label="Dias" name="days" min={1} max={90} defaultValue={14} required/>
          <Choose label="Estratégia" name="mode" options={[
            ['balanced', 'Manter a carga'], ['reviews', 'Priorizar revisões'], ['extra', 'Adicionar questões'],
          ]}/>
          <NumberField label="Questões adicionais (modo adicionar)" name="extra" max={300} defaultValue={20}/>
        </div>
        {mode === 'replan' && data.backlog.length > 0 && <Details title="Escolher temas atrasados">
          <small>Sem seleção, todos os temas atrasados entram na prévia.</small>
          {data.backlog.map(row => <Toggle key={row.topic_id} name="topic" value={row.topic_id}
            label={`${labelPath(row.path)} · ${row.questions} questões`}/>)}
        </Details>}
      </ReviewForm>
      {data.active.length > 0 && <Details title="Distribuições ativas">
        <PageTable rows={data.active} columns={[[ 'Registro', r => dayLabel(r.created_day) ],
          ['Início', r => dayLabel(r.start || Object.keys(r.overrides || {})[0])], ['Ação', r => <ConfirmAction
            title={r.scope === 'mock_day' ? 'Restaurar meta normal' : r.split_group ? 'Desfazer divisão' : 'Desfazer distribuição'}
            confirm={() => study('replan/cancel', {id: r.id, token: data.token})} onSaved={() => done('Distribuição desfeita.')}>
            <p>{r.scope === 'mock_day' ? 'Restaurar a meta deste dia e preservar o resultado do simulado.'
              : r.split_group ? `${r.split_group.path.at(-1)} volta à organização normal. Os registros feitos continuam no histórico.`
                : 'O planejamento desta distribuição será desfeito.'}</p>
          </ConfirmAction>]]}/>
      </Details>}
    </>}</Load>
    <Details title="Reorganizar minha retomada"><Recovery onSaved={onSaved}/></Details>
    <Details title="Plano de corte temporário"><Triage onSaved={onSaved}/></Details>
    <CapacityComparison day={resource.data?.day}/>
    <Details title="Simulação de tempo e capacidade"><Scenarios onSaved={onSaved}/></Details>
    {onExams && <Button onClick={onExams}>Programar ou reagendar simulados</Button>}
  </Section>;
}

function CapacityComparison({day}) {
  const [open, setOpen] = useState(false);
  const resource = useResource(open && day ? `capacity?start=${day}` : null);
  return <Details title="Equilíbrio dos próximos 14 dias" onToggle={e => setOpen(e.currentTarget.open)}>
    <Load resource={resource}>{data => <PageTable
      rows={[{...data.fixed, label:'Fixa'}, {...data.adaptive, label:'Adaptativa'}]} columns={[
        ['Rotina', r => r.label], ['Revisões em risco', r => r.risk_topics], ['Questões', r => r.planned_questions],
        ['Questões de temas novos', r => r.new_questions], ['Temas novos', r => r.new_topics],
        ['Dias com menos novos', r => r.adjusted_days],
      ]}/>}</Load>
  </Details>;
}

function Triage({onSaved}) {
  return <ReviewForm prepare={f => study('triage/preview', {
    days: num(f, 'days'), frequency_factor: num(f, 'factor'), defer_days: num(f, 'defer'),
  })} save={p => study('triage/apply', {preview: p.preview})} reviewLabel="Ver prévia" label="Aplicar política"
    summary={p => <>
      <Metrics items={[[ 'Déficit antes', p.before.deficit_questions ], ['Déficit na prévia', p.after.deficit_questions]]}/>
      <PageTable rows={p.rows.filter(r => r.action !== 'manter')} columns={[[ 'Tema', r => r.path.at(-1) ],
        ['Decisão', r => r.action], ['Intervalo atual', r => r.old_interval], ['Intervalo proposto', r => r.new_interval]]}/>
    </>} onSaved={() => onSaved('Plano de corte aplicado.')}>
    <div className="fields">
      <NumberField label="Horizonte (dias)" name="days" min={1} max={548} defaultValue={28} required/>
      <NumberField label="Ajuste do intervalo" name="factor" min={1} max={3} step="0.25" defaultValue={1.5} required/>
      <NumberField label="Adiamento máximo (dias)" name="defer" max={14} defaultValue={0} required/>
    </div>
  </ReviewForm>;
}

export function Recovery({onSaved}) {
  const resource = useResource('recovery');
  function done(message) {resource.refresh(); onSaved(message);}
  return <Load resource={resource}>{data => {
    const pending = Math.max(0, data.reserved - (data.current?.done_today || 0));
    const available = data.current?.due_now || 0;
    return <div className="stack">
      {data.current && <Metrics items={[[ 'Sugeridas hoje', pending ], ['Disponíveis', available], ['Registradas hoje', data.current.done_today],
        ['Saldo de revisões', data.current.remaining]]}/>}
      {available > 0 && <Details title="Registrar revisões feitas">
        <ReviewForm prepare={f => ({day: data.day, token: data.token, count: num(f, 'count'), returning: optionalNum(f, 'returning')})}
          save={p => study('recovery/record', p)} summary={p => <p>{p.count} revisões feitas
            {p.returning != null && ` · ${p.returning} retornos em sete dias`}</p>}
          label="Salvar revisões" onSaved={() => done('Revisões registradas.')}>
          <div className="fields">
            <NumberField label="Revisões feitas" name="count" min={1} max={available} defaultValue={pending || undefined} required/>
            <NumberField label="Dessas, quantas retornam?" name="returning" min={0} max={available}/>
          </div>
        </ReviewForm>
      </Details>}
      {data.settings && <Details title="Registrar retornos gerados em outras questões">
        <ReviewForm prepare={f => ({day: f.get('day'), token: data.token, count: num(f, 'count')})}
          save={p => study('recovery/generated', p)}
          summary={p => <p>{p.count} retornos para sete dias após {dayLabel(p.day)}.</p>}
          label="Agendar retornos" onSaved={() => done('Retornos agendados.')}>
          <div className="fields">
            <Field label="Dia em que fez as questões" name="day" type="date" min={data.settings.start} max={data.day}
              defaultValue={data.day} required/>
            <NumberField label="Retornos gerados" name="count" min={1} max={100000} required/>
          </div>
        </ReviewForm>
      </Details>}
      {data.current?.future_returns.length > 0 && <Details title="Retornos com vencimento futuro">
        <PageTable rows={data.current.future_returns} columns={[[ 'Vencimento', r => dayLabel(r.due) ], ['Questões', r => r.count]]}/>
      </Details>}
      <ReviewForm reviewLabel="Conferir organização" label="Salvar organização"
        prepare={async f => study('recovery/preview', {
          total: num(f, 'total'), daily: num(f, 'daily'), target: num(f, 'target'),
          ceiling: num(f, 'ceiling'), start: f.get('start'), ...(f.get('file')?.size ? await htmlSource(f) : {}),
        })} save={p => study('recovery/apply', {preview: p.preview})}
        onSaved={() => done('Organização salva com backup.')}
        summary={p => <>
          <p>{p.total} revisões externas · sugestão de {p.daily} por dia · decks completos.</p>
          <PageTable rows={p.deck_rows.slice(0, 14)} columns={[[ 'Dia', row => dayLabel(row.date) ],
            ['Cards', row => row.cards], ['Decks', row => row.decks.map(deck => deck.path.at(-1)).join(' · ')]]}/>
        </>}>
        <div className="fields">
          <NumberField label="Revisões externas pendentes" name="total" max={100000} defaultValue={data.current?.remaining || 0} required/>
          <NumberField label="Sugestão diária de revisões" name="daily" min={1} max={500} defaultValue={data.settings?.daily || 30} required/>
          <NumberField label="Referência diária de flashcards" name="target" min={1} max={2000}
            defaultValue={data.settings?.card_target || 50} required/>
          <NumberField label="Limite habitual de cards" name="ceiling" min={1} max={2000}
            defaultValue={data.settings?.card_ceiling || 70} required/>
          <Field label="Começar em" name="start" type="date" min={data.day} defaultValue={data.day} required/>
        </div>
        <Field label="HTML para uma nova passagem (opcional)" name="file" type="file" accept=".html,.htm,.txt"/>
      </ReviewForm>
    </div>;
  }}</Load>;
}
