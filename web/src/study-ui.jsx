import React, {useEffect, useId, useRef, useState} from 'react';

export const dayLabel = value => value ? value.slice(0, 10).split('-').reverse().join('/') : '—';
export const labelPath = path => path.join(' › ');
export const integer = new Intl.NumberFormat('pt-BR');
export const ratio = new Intl.NumberFormat('pt-BR', {maximumFractionDigits: 1});
export const percentLabel = value => value == null ? '—' : `${ratio.format(value)}%`;
export const fold = value => value.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase();
export const num = (fields, name) => Number(fields.get(name));
export const optionalNum = (fields, name) => fields.get(name) ? num(fields, name) : null;
export const opt = (fields, name) => String(fields.get(name) || '').trim() || null;

export async function request(path, body, signal) {
  const response = await fetch(`/api/${path}`, {
    signal,
    ...(body === undefined ? {} : {
      method: 'POST',
      headers: {'Content-Type': 'application/json', 'X-Ritmo-Request': '1'},
      body: JSON.stringify(body),
    }),
  });
  const result = await response.json().catch(() => null);
  if (!response.ok || result === null) {
    const validation = Array.isArray(result?.detail) && result.detail[0];
    const detail = typeof result?.detail === 'string' ? result.detail
      : validation ? `Confira o campo ${validation.loc.at(-1)} e tente de novo.`
      : 'Não foi possível concluir. Confira sua conexão e tente novamente.';
    throw Object.assign(new Error(detail), {status: response.status});
  }
  return result;
}

export const study = (path, body, signal) => request(`study/${path}`, body, signal);

export function useResource(path) {
  const [state, setState] = useState({path: null});
  const [generation, setGeneration] = useState(0);
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    study(path, undefined, controller.signal)
      .then(data => {if (!controller.signal.aborted) setState({path, data, generation});})
      .catch(error => {if (!controller.signal.aborted) setState({path, error: error.message, generation});});
    return () => controller.abort();
  }, [path, generation]);
  return {
    ...(state.path === path && state.generation === generation ? state : {}),
    refresh: () => setGeneration(value => value + 1),
  };
}

export function Load({resource, children}) {
  if (resource.error) return <div className="notice" role="alert">
    <p>{resource.error}</p><Button onClick={resource.refresh}>Tentar novamente</Button>
  </div>;
  if (!resource.data) return <p className="muted" role="status">Carregando…</p>;
  return children(resource.data);
}

export function Button({children, primary = false, className = '', type = 'button', ...props}) {
  return <button type={type} className={`button ${primary ? 'primary' : ''} ${className}`} {...props}>{children}</button>;
}

export function Section({title, actions, children, className = ''}) {
  return <section className={`card section ${className}`}>
    {title && <div className="row section-heading"><h2>{title}</h2>{actions}</div>}
    {children}
  </section>;
}

export function Tabs({items, value, onChange, label}) {
  return <div className="tabs" role="group" aria-label={label}>
    {items.map(([id, text]) => <button key={id} type="button" aria-pressed={value === id}
      onClick={() => onChange(id)}>{text}</button>)}
  </div>;
}

export function Details({title, children, ...props}) {
  return <details className="more" {...props}><summary><span className="chevron" aria-hidden="true"/>{title}</summary>
    <div className="stack">{children}</div>
  </details>;
}

export function Modal({title, onClose, children, busy = false}) {
  const ref = useRef(null);
  const id = useId();
  useEffect(() => {
    const dialog = ref.current;
    const previous = document.activeElement;
    dialog.showModal();
    return () => {
      dialog.close();
      if (previous?.isConnected) previous.focus();
    };
  }, []);
  return <dialog className="study-modal" ref={ref} aria-labelledby={id}
    onCancel={event => {event.preventDefault(); if (!busy) onClose();}}>
    <div className="row">
      <h2 id={id}>{title}</h2>
      <Button aria-label="Fechar" className="close" disabled={busy} onClick={onClose}>×</Button>
    </div>
    {children}
  </dialog>;
}

export function Field({label, children, ...input}) {
  return <label>{label}{children || <input {...input}/>}</label>;
}

export function NumberField({label, min = 0, max = 1000000, step = 1, ...input}) {
  return <Field label={label} {...input} type="number" inputMode={step === 1 ? 'numeric' : 'decimal'}
    min={min} max={max} step={step}/>;
}

export function Choose({label, options, placeholder, ...props}) {
  return <Field label={label}><select {...props}>
    {placeholder && <option value="">{placeholder}</option>}
    {options.map(([value, text]) => <option key={value} value={value}>{text}</option>)}
  </select></Field>;
}

export function Toggle({label, ...props}) {
  return <label className="toggle"><input type="checkbox" {...props}/>{label}</label>;
}

export function TopicPicker({topics, value, onChange, label = 'Tema', all = false, required = true}) {
  const id = useId();
  const [search, setSearch] = useState('');
  const term = fold(search.trim());
  const allowed = topics.filter(t => all || t.registered);
  const filtered = allowed.filter(t => fold(labelPath(t.path)).includes(term)).slice(0, 60);
  const chosen = allowed.find(t => t.id === value);
  const options = chosen && !filtered.includes(chosen) ? [chosen, ...filtered] : filtered;
  return <div className="topic-picker">
    <Field label={`Buscar ${label.toLowerCase()}`} type="search" value={search} aria-controls={id}
      onChange={event => setSearch(event.target.value)} placeholder="Digite o nome"/>
    <Choose label={label} id={id} required={required} value={value} placeholder="Selecione"
      onChange={event => onChange(event.target.value)} options={options.map(t => [t.id, labelPath(t.path)])}/>
    {term && !filtered.length && <small>Nenhum resultado.</small>}
  </div>;
}

export function ErrorMessage({children}) {
  return children ? <p className="field-error" role="alert">{children}</p> : null;
}

export function ReviewForm({children, prepare, save, summary, onSaved, label = 'Salvar', reviewLabel = 'Conferir',
                            onCancel, onBusy, disabled = false, disableConfirm = false}) {
  const [pending, setPending] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const heading = useRef(null);
  const lock = useRef(false);
  useEffect(() => {if (pending) heading.current?.focus();}, [pending]);

  async function submit(event) {
    event.preventDefault();
    if (lock.current) return;
    const fields = new FormData(event.currentTarget);
    lock.current = true;
    setBusy(true);
    onBusy?.(true);
    setError('');
    try {
      if (pending) {
        const result = await save(pending);
        setPending(null);
        onSaved?.(result);
      } else {
        setPending(await prepare(fields));
      }
    } catch (failure) {
      if (pending && failure.status === 409 && failure.message.includes('prévia expirou')) setPending(null);
      setError(failure.message);
    } finally {
      lock.current = false;
      setBusy(false);
      onBusy?.(false);
    }
  }

  async function revise(build) {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    onBusy?.(true);
    setError('');
    try {
      setPending(await build(pending));
    } catch (failure) {
      setError(failure.message);
    } finally {
      lock.current = false;
      setBusy(false);
      onBusy?.(false);
    }
  }

  return <form className="study-form" onSubmit={submit}>
    <fieldset hidden={Boolean(pending)} disabled={Boolean(pending) || busy}>{children}</fieldset>
    {pending && <div className="review-summary stack"><h3 tabIndex={-1} ref={heading}>Confira antes de aplicar</h3>
      {summary(pending, {revise, busy})}
    </div>}
    <ErrorMessage>{error}</ErrorMessage>
    <div className="actions">
      {pending ? <Button disabled={busy} onClick={() => {setPending(null); setError('');}}>Voltar</Button>
        : onCancel && <Button disabled={busy} onClick={onCancel}>Cancelar</Button>}
      <Button primary type="submit" disabled={busy || disabled || Boolean(pending && disableConfirm)}>{busy ? 'Aguarde…' : pending ? label : reviewLabel}</Button>
    </div>
  </form>;
}

export function ConfirmAction({title, children, confirm, onSaved, primary = false, disabled}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const inFlight = useRef(false);
  async function apply() {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setError('');
    try {
      await confirm();
      setOpen(false);
      onSaved?.();
    } catch (failure) {
      setError(failure.message);
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }
  return <><Button primary={primary} disabled={disabled} onClick={() => {setError(''); setOpen(true);}}>{title}</Button>
    {open && <Modal title={title} onClose={() => setOpen(false)} busy={busy}>
      {children}<ErrorMessage>{error}</ErrorMessage>
      <div className="actions"><Button disabled={busy} onClick={() => setOpen(false)}>Cancelar</Button>
        <Button primary disabled={busy} onClick={apply}>{busy ? 'Aguarde…' : 'Confirmar'}</Button></div>
    </Modal>}
  </>;
}

export function PageTable({columns, rows, empty = 'Nenhum registro neste recorte.'}) {
  if (!rows.length) return <p className="muted">{empty}</p>;
  return <div className="table-scroll" tabIndex={0} role="region" aria-label="Resultados em tabela">
    <table><thead><tr>{columns.map(([label]) => <th scope="col" key={label}>{label}</th>)}</tr></thead>
      <tbody>{rows.map((row, index) => <tr key={row.id ?? index}>
        {columns.map(([label, cell]) => <td key={label}>{cell(row) ?? '—'}</td>)}
      </tr>)}</tbody>
    </table>
  </div>;
}

export function Pager({page, pages, onChange}) {
  if (pages < 2) return null;
  return <div className="pager">
    <Button disabled={page <= 1} onClick={() => onChange(page - 1)}>Anterior</Button>
    <small>Página {page} de {pages}</small>
    <Button disabled={page >= pages} onClick={() => onChange(page + 1)}>Próxima</Button>
  </div>;
}

export function Metrics({items}) {
  return <dl className="metrics">
    {items.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value ?? '—'}</dd></div>)}
  </dl>;
}
