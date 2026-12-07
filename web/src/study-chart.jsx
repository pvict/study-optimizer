import React, {useId} from 'react';
import {dayLabel, integer} from './study-ui.jsx';

const dayNumber = day => Date.parse(day) / 86_400_000;

function lineSegments(points) {
  const segments = [[]];
  for (const point of points) {
    if (Number.isFinite(point.value)) segments.at(-1).push(point);
    else if (segments.at(-1).length) segments.push([]);
  }
  return segments.filter(segment => segment.length);
}

export function TrendChart({title, series, maximum, format = integer.format}) {
  const caption = useId();
  const values = series.flatMap(line => line.points.filter(point => Number.isFinite(point.value)));
  if (!values.length) return <p className="muted">Sem dados para este gráfico.</p>;
  const first = Math.min(...values.map(point => dayNumber(point.date)));
  const last = Math.max(...values.map(point => dayNumber(point.date)));
  const peak = Math.max(...values.map(point => point.value), 1);
  const magnitude = 10 ** Math.floor(Math.log10(peak));
  const top = maximum ?? Math.ceil(peak / magnitude) * magnitude;
  const x = day => first === last ? 375 : 62 + 616 * (dayNumber(day)-first) / (last-first);
  const y = value => 215 - 185 * value / top;
  const levels = [...new Set([0, Math.round(top/2), top])];
  const dates = [...new Set([first, Math.round((first+last)/2), last])]
    .map(day => new Date(day*86_400_000).toISOString().slice(0, 10));
  return <figure className="study-chart">
    <figcaption id={caption}>{title}</figcaption>
    <svg viewBox="0 0 700 250" role="img" aria-labelledby={caption}>
      {levels.map(level => <g key={level}>
        <line className="chart-grid" x1="62" x2="678" y1={y(level)} y2={y(level)}/>
        <text x="52" y={y(level)+4} textAnchor="end">{format(level)}</text>
      </g>)}
      {dates.map(day => <text key={day} x={x(day)} y="239" textAnchor="middle">{dayLabel(day).slice(0, 5)}</text>)}
      {series.map(line => {
        const points = line.points.filter(point => Number.isFinite(point.value));
        return <g className={`chart-series ${line.style || ''}`} key={line.label}>
          {lineSegments(line.points).map(segment => <polyline key={segment[0].date}
            points={segment.map(point => `${x(point.date)},${y(point.value)}`).join(' ')}/>)}
          {points.length <= 16 && points.map((point, index) =>
            <circle key={index} cx={x(point.date)} cy={y(point.value)} r="3">
              <title>{dayLabel(point.date)} · {line.label} · {format(point.value)}</title>
            </circle>)}
        </g>;
      })}
    </svg>
    <ul className="chart-legend">{series.map(line =>
      <li className={line.style || ''} key={line.label}>{line.label}</li>)}</ul>
  </figure>;
}
