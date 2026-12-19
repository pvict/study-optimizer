import React, {useRef, useState} from 'react';
import {Button} from './study-ui.jsx';

export function MentorCharacter() {
  return <div className="mentor-character" aria-hidden="true">
    <span className="mentor-face"><i/><i/><b/></span>
  </div>;
}

export function MentorCards({items, children, label = 'Orientações por prioridade'}) {
  const [index, setIndex] = useState(0);
  const touch = useRef(null);
  if (!items.length) return <p className="muted">Nenhuma prioridade neste recorte.</p>;
  const current = Math.min(index, items.length - 1);
  const move = step => setIndex(Math.max(0, Math.min(current + step, items.length - 1)));
  return <section className="mentor-deck" aria-label={label}>
    <div className="mentor-slide" aria-live="polite" onTouchStart={e => {
      touch.current = [e.touches[0].clientX, e.touches[0].clientY];
    }} onTouchEnd={e => {
      if (!touch.current) return;
      const dx = e.changedTouches[0].clientX - touch.current[0];
      const dy = e.changedTouches[0].clientY - touch.current[1];
      if (Math.abs(dx) > 48 && Math.abs(dx) > Math.abs(dy) * 1.4) move(dx < 0 ? 1 : -1);
      touch.current = null;
    }}>
      <div className="stack" key={items[current].id || items[current].topic_id}>
        {children(items[current])}
      </div>
    </div>
    {items.length > 1 && <div className="mentor-nav">
      <Button aria-label="Anterior" className="mentor-prev" disabled={current === 0} onClick={() => move(-1)}>
        <span className="chevron" aria-hidden="true"/>
      </Button>
      <small aria-live="polite">{current + 1} de {items.length}</small>
      <Button aria-label="Próximo" className="mentor-next" disabled={current === items.length - 1} onClick={() => move(1)}>
        <span className="chevron" aria-hidden="true"/>
      </Button>
    </div>}
  </section>;
}
