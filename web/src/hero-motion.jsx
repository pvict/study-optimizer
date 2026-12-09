import React, {useEffect, useRef} from 'react';

const motionQuery = '(hover: hover) and (pointer: fine) and (prefers-reduced-motion: no-preference)';
const clamp = value => Math.max(-1, Math.min(1, value));
const axis = () => ({value: 0, velocity: 0, target: 0});

// Analytic critically damped spring: retarget from the current position/velocity,
// independent of refresh rate, without overshoot or queued hover transitions.
function step(spring, dt) {
  const omega = 22;
  const distance = spring.value - spring.target;
  const rate = spring.velocity + omega * distance;
  const decay = Math.exp(-omega * dt);
  spring.value = spring.target + (distance + rate * dt) * decay;
  spring.velocity = (spring.velocity - omega * rate * dt) * decay;
  if (Math.abs(spring.value - spring.target) < .001 && Math.abs(spring.velocity) < .025) {
    spring.value = spring.target;
    spring.velocity = 0;
    return false;
  }
  return true;
}

export function HeroMotion({children}) {
  const stage = useRef(null);
  const card = useRef(null);

  useEffect(() => {
    const surface = stage.current;
    const panel = card.current;
    const media = matchMedia(motionQuery);
    const x = axis(), y = axis(), glow = axis();
    let frame = 0, previous = 0;
    const vars = ['--hero-glint', '--hero-light-x', '--hero-light-y', '--hero-ring-x'];

    function clear() {
      cancelAnimationFrame(frame);
      frame = previous = 0;
      for (const spring of [x, y, glow]) Object.assign(spring, axis());
      panel.style.removeProperty('transform');
      for (const name of vars) panel.style.removeProperty(name);
    }

    function render(time) {
      frame = 0;
      const dt = previous ? Math.min((time - previous) / 1000, .05) : 1 / 60;
      previous = time;
      const movingX = step(x, dt), movingY = step(y, dt), movingGlow = step(glow, dt);
      if (!movingX && !movingY && !movingGlow && glow.target === 0) {
        clear();
        return;
      }
      panel.style.transform = `perspective(1150px) rotateX(${(-y.value * 2.25).toFixed(3)}deg) rotateY(${(x.value * 2.8).toFixed(3)}deg)`;
      panel.style.setProperty('--hero-glint', Math.max(0, Math.min(1, glow.value)).toFixed(3));
      panel.style.setProperty('--hero-light-x', `${(50 + 50 * x.value).toFixed(2)}%`);
      panel.style.setProperty('--hero-light-y', `${(50 + 50 * y.value).toFixed(2)}%`);
      panel.style.setProperty('--hero-ring-x', `${(78 + 22 * x.value).toFixed(2)}%`);
      if (movingX || movingY || movingGlow) frame = requestAnimationFrame(render);
      else previous = 0;
    }

    function wake() {
      if (!frame) frame = requestAnimationFrame(render);
    }

    function settle() {
      if (!frame && glow.value === 0) return;
      x.target = y.target = glow.target = 0;
      wake();
    }

    function move(event) {
      if (!media.matches || event.pointerType !== 'mouse' ||
          panel.querySelector('[data-block-tools][open], :focus-visible')) {
        settle();
        return;
      }
      // Use the stationary stage, not the tilted surface, to avoid edge jitter.
      const bounds = surface.getBoundingClientRect();
      if (!bounds.width || !bounds.height) return;
      x.target = clamp(2 * (event.clientX - bounds.left) / bounds.width - 1);
      y.target = clamp(2 * (event.clientY - bounds.top) / bounds.height - 1);
      glow.target = 1;
      wake();
    }

    function toggle(event) {
      if (event.target.matches('[data-block-tools][open]')) settle();
    }

    function focus(event) {
      if (event.target.matches(':focus-visible')) settle();
    }

    function visibility() {
      if (document.hidden) clear();
    }

    surface.addEventListener('pointerenter', move);
    surface.addEventListener('pointermove', move);
    surface.addEventListener('pointerleave', settle);
    surface.addEventListener('pointercancel', settle);
    surface.addEventListener('toggle', toggle, true);
    surface.addEventListener('focusin', focus);
    window.addEventListener('blur', settle);
    document.addEventListener('visibilitychange', visibility);
    media.addEventListener('change', clear);
    return () => {
      clear();
      surface.removeEventListener('pointerenter', move);
      surface.removeEventListener('pointermove', move);
      surface.removeEventListener('pointerleave', settle);
      surface.removeEventListener('pointercancel', settle);
      surface.removeEventListener('toggle', toggle, true);
      surface.removeEventListener('focusin', focus);
      window.removeEventListener('blur', settle);
      document.removeEventListener('visibilitychange', visibility);
      media.removeEventListener('change', clear);
    };
  }, []);

  return <div className="hero-stage" ref={stage}>
    <section className="hero" ref={card}>
      <div className="hero-optics" aria-hidden="true">
        <div className="hero-sheen"/>
        <div className="hero-rings"/>
      </div>
      {children}
    </section>
  </div>;
}
