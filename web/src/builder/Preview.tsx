/**
 * The form preview: the server renders the form exactly as visitors will see it, and
 * it's shown in an iframe. Clicking a field in the preview selects it.
 *
 * The iframe runs no scripts (sandboxed). It shares the app's origin so the builder can
 * listen for clicks and outline the selected field inside it. It's as tall as the form,
 * and the canvas around it scrolls.
 */

import { toCss } from '@studioapps/ui';
import type { ComponentChildren } from 'preact';
import { useEffect, useRef, useState } from 'preact/hooks';
import { api, type FormDefinition } from '../api';
import { describe } from '../ui';

const RENDER_DELAY_MS = 250;

const BUILDER_STYLES = `
  html, body { overflow: hidden !important; }
  body.fs-page { background: transparent; }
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
  /** The title, the words under it or the send button was clicked. */
  onForm: () => void;
  /** Buttons shown beside the selected question. */
  tools?: ComponentChildren;
}

export function Preview({ formId, definition, device, selected, onSelect, onForm, tools }: Props) {
  const frame = useRef<HTMLIFrameElement>(null);
  const [html, setHtml] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [height, setHeight] = useState<number | null>(null);
  const resize = useRef<ResizeObserver | null>(null);
  const onSelectRef = useRef(onSelect);
  onSelectRef.current = onSelect;
  const onFormRef = useRef(onForm);
  onFormRef.current = onForm;
  const selectedRef = useRef(selected);
  selectedRef.current = selected;
  const [spot, setSpot] = useState<{ top: number; right: number } | null>(null);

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
      setHeight(Math.ceil(contentHeight(doc)) + borders);
      if (el) setSpot(spotOf(el, selectedRef.current));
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
      else onFormRef.current();
    });
    doc.addEventListener('submit', (event) => event.preventDefault());
  };

  useEffect(() => () => resize.current?.disconnect(), []);

  useEffect(() => {
    const doc = frame.current?.contentDocument;
    if (doc) paintSelection(doc, selected);
    if (frame.current) setSpot(spotOf(frame.current, selected));
  }, [selected, html]);

  // The canvas can change width without the form changing height.
  useEffect(() => {
    const el = frame.current;
    if (!el) return;
    const watch = new ResizeObserver(() => setSpot(spotOf(el, selectedRef.current)));
    watch.observe(el.parentElement!);
    return () => watch.disconnect();
  }, [html === null, device]);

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
      {tools && spot && <div class="block-tools" style={{ top: `${spot.top}px`, left: `${spot.right}px` }}>{tools}</div>}
    </div>
  );
}

/** The form's height: the bottom of its content, which (unlike the page's scroll height) shrinks
 * again when the form gets shorter. */
function contentHeight(doc: Document): number {
  return Math.max(0, ...[...doc.body.children].map((el) => el.getBoundingClientRect().bottom));
}

/** The selected question's top right corner, measured from the preview's top left. */
function spotOf(frame: HTMLIFrameElement, selected: string | null): { top: number; right: number } | null {
  const el = selected ? frame.contentDocument?.querySelector(`[data-key="${CSS.escape(selected)}"]`) : null;
  const box = el?.getBoundingClientRect();
  if (!box?.width) return null;
  return { top: frame.offsetTop + frame.clientTop + box.top - 6, right: frame.offsetLeft + frame.clientLeft + box.right + 4 };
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
  // In the app's own pixels: the frame and canvas are measured on the screen, which differs
  // when the app is scaled to fit; what's inside the frame is in its own (the same as the app's).
  const rect = canvas.getBoundingClientRect();
  const view = { top: toCss(rect.top), bottom: toCss(rect.bottom) };
  const top = toCss(frame.getBoundingClientRect().top) + el.getBoundingClientRect().top;
  const bottom = top + el.getBoundingClientRect().height;
  const margin = 32;
  if (top < view.top + margin) canvas.scrollBy({ top: top - view.top - margin, behavior: 'smooth' });
  else if (bottom > view.bottom - margin) canvas.scrollBy({ top: Math.min(bottom - view.bottom + margin, top - view.top - margin), behavior: 'smooth' });
}
