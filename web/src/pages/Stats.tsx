/** The last 30 days of one form, above its answers: views, answers and how many finished. */

import { api, type FormStats } from '../api';
import { useLoad } from '../ui';

export function StatsStrip({ formId }: { formId: string }) {
  const [stats] = useLoad(() => api<FormStats>(`/forms/${formId}/stats?days=30`), [formId]);
  if (stats.state !== 'ready') return null;
  const s = stats.data;
  const top = Math.max(1, ...s.days.map((d) => Math.max(d.views, d.answers)));
  const width = 300;
  const height = 48;
  const step = width / s.days.length;
  return (
    <div class="stats-strip">
      <div class="stat"><strong>{s.views.toLocaleString()}</strong><span>views, last 30 days</span></div>
      <div class="stat"><strong>{s.answers.toLocaleString()}</strong><span>answers</span></div>
      <div class="stat">
        <strong>{s.completion === null ? '—' : `${Math.round(s.completion * 100)}%`}</strong>
        <span>of views became answers</span>
      </div>
      <figure class="stats-chart">
        <svg viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" role="img" aria-label={`Views and answers per day: ${s.views} views, ${s.answers} answers`}>
          {s.days.map((d, i) => (
            <g key={d.day}>
              <rect x={i * step + 1} y={height - (d.views / top) * height} width={step - 2} height={(d.views / top) * height}
                    rx="1.5" class="stats-chart__views"><title>{`${d.day}: ${d.views} views, ${d.answers} answers`}</title></rect>
              <rect x={i * step + 1} y={height - (d.answers / top) * height} width={step - 2} height={(d.answers / top) * height}
                    rx="1.5" class="stats-chart__answers" />
            </g>
          ))}
        </svg>
        <figcaption class="muted small"><span class="key key--views" /> views <span class="key key--answers" /> answers, per day</figcaption>
      </figure>
    </div>
  );
}
