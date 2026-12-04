/**
 * The form preview: the server renders the form exactly as visitors will see it, and
 * it's shown in an iframe. Clicking a field in the preview selects it.
 *
 * The iframe runs no scripts (sandboxed). It shares the app's origin so the builder can
 * listen for clicks and outline the selected field inside it. It's as tall as the form,
 * and the canvas around it scrolls.
 */

import { useEffect, useRef, useState } from 'preact/hooks';
import { api, type FormDefinition } from '../api';
import { describe } from '../ui';

const RENDER_DELAY_MS = 250;

const BUILDER_STYLES = `
  html, body { overflow: hidden !important; }
  [data-key] { cursor: pointer; border-radius: 6px; }
  [data-key]:hover { outline: 2px dashed rgba(71, 104, 218, .45); outline-offset: 4px; }
  .fs-wrap { padding-top: 32px; padding-bottom: 32px; }
`;

interface Props {
  formId: string;
  definition: FormDefinition;
  device: 'desktop' | 'mobile';
  selected: string | null;
  onSelect: (key: string) => void;
}

export function Preview({ formId, definition, device, selected, onSelect }: Props) {
  const frame = useRef<HTMLIFrameElement>(null);
  const [html, setHtml] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [height, setHeight] = useState<number | null>(null);
  const resize = useRef<ResizeObserver | null>(null);
  const onSelectRef = useRef(onSelect);
  onSelectRef.current = onSelect;

  // Re-render shortly after the last change.
  useEffect(() => {
    const timer = setTimeout(() => {
      api<{ html: string }>(`/forms/${formId}/preview`, 'POST', { definition })
        .then((rendered) => {
          setError(null);
          setHtml(rendered.html);
        })
        .catch((e: unknown) => setError(describe(e)));
    }, RENDER_DELAY_MS);
    return () => clearTimeout(timer);
  }, [formId, definition]);

  const onLoad = () => {
    const doc = frame.current?.contentDocument;
    if (!doc) return;
    const style = doc.createElement('style');
    style.textContent = BUILDER_STYLES;
    doc.head.append(style);
    const marker = doc.createElement('style');
    marker.id = 'builder-selection';
    doc.head.append(marker);
    paintSelection(doc, selected);

    const measure = () => {
      const el = frame.current;
      const borders = el ? el.offsetHeight - el.clientHeight : 0;
      setHeight(Math.ceil(doc.documentElement.scrollHeight) + borders);
    };
    measure();
    resize.current?.disconnect();
    resize.current = new ResizeObserver(measure);
    resize.current.observe(doc.body);

    doc.addEventListener('click', (event) => {
      const target = event.target as Element | null;
      if (target?.closest('a, button')) event.preventDefault();
      const field = target?.closest('[data-key]');
      const key = field?.getAttribute('data-key');
      if (key) onSelectRef.current(key);
    });
    doc.addEventListener('submit', (event) => event.preventDefault());
  };

  useEffect(() => () => resize.current?.disconnect(), []);

  useEffect(() => {
    const doc = frame.current?.contentDocument;
    if (doc) paintSelection(doc, selected);
  }, [selected, html]);

  useEffect(() => {
    if (selected && frame.current) reveal(frame.current, selected);
  }, [selected]);

  return (
    <div class={`preview preview--${device}`}>
      {error && <div class="notice notice--error preview__error">{error}</div>}
      {html === null && !error && <p class="muted preview__loading">Rendering…</p>}
      {html !== null && (
        <iframe
          ref={frame}
          title="Form preview"
          class="preview__frame"
          style={{ height: height === null ? undefined : `${height}px` }}
          scrolling="no"
          sandbox="allow-same-origin"
          srcdoc={html}
          onLoad={onLoad}
        />
      )}
    </div>
  );
}

function paintSelection(doc: Document, selected: string | null): void {
  const marker = doc.getElementById('builder-selection');
  if (!marker) return;
  marker.textContent = selected
    ? `[data-key="${CSS.escape(selected)}"] { outline: 3px solid #4768da !important; outline-offset: 4px; }`
    : '';
}

/** Scroll the canvas just enough to show the selected field. */
function reveal(frame: HTMLIFrameElement, selected: string): void {
  const el = frame.contentDocument?.querySelector(`[data-key="${CSS.escape(selected)}"]`);
  const canvas = frame.closest('.editor__canvas');
  if (!el || !canvas) return;
  const view = canvas.getBoundingClientRect();
  const top = frame.getBoundingClientRect().top + el.getBoundingClientRect().top;
  const bottom = top + el.getBoundingClientRect().height;
  const margin = 32;
  if (top < view.top + margin) canvas.scrollBy({ top: top - view.top - margin, behavior: 'smooth' });
  else if (bottom > view.bottom - margin) canvas.scrollBy({ top: Math.min(bottom - view.bottom + margin, top - view.top - margin), behavior: 'smooth' });
}
