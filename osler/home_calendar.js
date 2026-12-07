export default function mount({parentElement, data}) {
  const root = parentElement.querySelector('.o-ritmo-calendar-month');
  if (!root || !data) return;
  const title = document.createElement('h4');
  title.textContent = data.title;
  const grid = document.createElement('div');
  grid.className = 'o-ritmo-calendar';
  for (const text of ['Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb', 'Dom']) {
    const weekday = document.createElement('span');
    weekday.className = 'o-ritmo-weekday';
    weekday.textContent = text;
    grid.append(weekday);
  }
  const popup = document.createElement('div');
  popup.className = 'o-ritmo-day-preview';
  popup.id = 'ritmo-calendar-day-preview';
  popup.setAttribute('role', 'tooltip');
  popup.hidden = true;
  let active;
  let pinned = false;
  function close() {
    active?.removeAttribute('aria-describedby');
    active = undefined;
    pinned = false;
    popup.hidden = true;
  }
  function open(button, cell) {
    close();
    active = button;
    const heading = document.createElement('strong');
    heading.textContent = cell.heading;
    const list = document.createElement('ul');
    for (const line of cell.lines.slice(0, 4)) {
      const row = document.createElement('li');
      row.textContent = line;
      list.append(row);
    }
    if (cell.lines.length > 4) {
      const more = document.createElement('li');
      more.textContent = '+' + (cell.lines.length - 4) + ' na agenda';
      list.append(more);
    }
    popup.replaceChildren(heading, list);
    button.setAttribute('aria-describedby', popup.id);
    popup.hidden = false;
    const bounds = root.getBoundingClientRect();
    const roomBelow = window.innerHeight - bounds.bottom;
    const showAbove = roomBelow < popup.offsetHeight && bounds.top > popup.offsetHeight;
    popup.style.top = (showAbove ? -popup.offsetHeight : root.offsetHeight) + 'px';
  }
  for (const cell of data.cells) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'o-ritmo-day';
    button.classList.toggle('o-ritmo-booked', cell.booked);
    button.classList.toggle('o-ritmo-outside', cell.outside);
    button.classList.toggle('o-ritmo-today', cell.today);
    if (cell.today) button.setAttribute('aria-current', 'date');
    button.dataset.date = cell.date;
    button.setAttribute('aria-label', cell.label + (cell.booked ? ' · com atividades' : ''));
    button.textContent = cell.day;
    button.addEventListener('pointerenter', event => {
      if (event.pointerType === 'mouse' && !pinned) open(button, cell);
    });
    button.addEventListener('pointerleave', event => {
      if (!pinned && active === button && !popup.contains(event.relatedTarget) &&
          !button.matches(':focus-visible')) close();
    });
    button.addEventListener('focus', () => open(button, cell));
    button.addEventListener('blur', () => { if (active === button) close(); });
    button.addEventListener('click', () => {
      if (pinned && active === button) close();
      else {
        open(button, cell);
        pinned = true;
      }
    });
    grid.append(button);
  }
  root.replaceChildren(title, grid, popup);
  const onKey = event => {
    if (event.key === 'Escape' && active) {
      close();
      event.stopPropagation();
    }
  };
  const outside = event => { if (!root.contains(event.target)) close(); };
  const leave = event => {
    if (!pinned && !active?.matches(':focus-visible') && !root.contains(event.relatedTarget)) close();
  };
  document.addEventListener('keydown', onKey);
  document.addEventListener('pointerdown', outside);
  root.addEventListener('pointerleave', leave);
  return () => {
    document.removeEventListener('keydown', onKey);
    document.removeEventListener('pointerdown', outside);
    root.removeEventListener('pointerleave', leave);
  };
}
