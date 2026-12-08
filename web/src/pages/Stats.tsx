/** A form's figures: views, answers and how many finished, day by day. */

import { useState } from 'preact/hooks';
import { api, type Form, type FormStats } from '../api';
import { EmptyState, Loading, useLoad } from '../ui';

const SPANS = [7, 30, 90] as const;
const dayFormat = new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short' });
const dayName = (day: string) => dayFormat.format(new Date(`${day}T12:00:00`));

export function Figures({ form }: { form: Form }) {
  const [days, setDays] = useState<number>(30);
  const [stats] = useLoad(() => api<FormStats>(`/forms/${form.id}/stats?days=${days}`), [form.id, days]);
  if (form.published_version === null) {
    return <EmptyState title="No figures yet"><p>Publish the form, and they’ll show here.</p></EmptyState>;
  }
  return (
    <div class="figures">
      <div class="segmented" role="group" aria-label="How far back">
        {SPANS.map((n) => (
          <button key={n} type="button" class={days === n ? 'is-active' : ''} aria-pressed={days === n} onClick={() => setDays(n)}>Last {n} days</button>
        ))}
      </div>
      <Loading result={stats}>{() => stats.state === 'ready' && <Chart stats={stats.data} />}</Loading>
    </div>
  );
}

function Chart({ stats: s }: { stats: FormStats }) {
  const top = Math.max(1, ...s.days.map((d) => Math.max(d.views, d.answers)));
  const width = 900;
  const height = 200;
  const step = width / s.days.length;
  const gap = Math.min(3, step / 6);
  return (
    <>
      <div class="stats">
        <div class="stat"><strong>{s.views.toLocaleString()}</strong><span>times it was opened</span></div>
        <div class="stat"><strong>{s.answers.toLocaleString()}</strong><span>answers sent</span></div>
        <div class="stat">
          <strong>{s.completion === null ? '—' : `${Math.round(s.completion * 100)}%`}</strong>
          <span>of views became answers</span>
        </div>
      </div>
      <figure class="stats-chart">
        <svg viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" role="img" aria-label={`Views and answers each day: ${s.views} views, ${s.answers} answers`}>
          {s.days.map((d, i) => (
            <g key={d.day}>
              <rect x={i * step + gap} y={height - (d.views / top) * height} width={step - gap * 2} height={(d.views / top) * height} class="stats-chart__views" />
              <rect x={i * step + gap} y={height - (d.answers / top) * height} width={step - gap * 2} height={(d.answers / top) * height} class="stats-chart__answers" />
              <rect x={i * step} y={0} width={step} height={height} fill="transparent"><title>{`${dayName(d.day)}: ${d.views} views, ${d.answers} answers`}</title></rect>
            </g>
          ))}
        </svg>
        <div class="stats-chart__days muted small"><span>{dayName(s.days[0]!.day)}</span><span>{dayName(s.days.at(-1)!.day)}</span></div>
        <figcaption class="muted small">
          <span class="key key--views" /> Views <span class="key key--answers" /> Answers. The tallest bar is {top.toLocaleString()}.
        </figcaption>
      </figure>
    </>
  );
}
