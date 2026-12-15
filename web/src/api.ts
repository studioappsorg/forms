/**
 * Talking to the Forms API from the browser.
 *
 * The session cookie travels automatically. Every change also carries the
 * session's CSRF token, which the server checks so other websites can't act
 * on the user's behalf. Errors arrive as RFC 9457 problem details and are
 * thrown as ApiError.
 */

import { BASE, HUB } from './router';

/** An API address, wherever the app lives: `/api/v1/…`, or `/forms/api/v1/…` behind StudioHub. */
export function apiUrl(path: string): string {
  return `${BASE}/api/v1${path}`;
}

export interface FieldError {
  location: string;
  message: string;
}

export class ApiError extends Error {
  readonly status: number;
  readonly type: string;
  readonly detail: string | undefined;
  readonly errors: FieldError[];

  constructor(status: number, body: Record<string, unknown> | null) {
    super(String(body?.title ?? `Request failed (${status})`));
    this.status = status;
    this.type = String(body?.type ?? '');
    this.detail = typeof body?.detail === 'string' ? body.detail : undefined;
    this.errors = Array.isArray(body?.errors) ? (body.errors as FieldError[]) : [];
  }

  /** One line suitable for showing to a person. */
  get summary(): string {
    if (this.errors.length) return this.errors.map((e) => e.message).join(' ');
    return this.detail ? `${this.message}. ${this.detail}` : this.message;
  }
}

let csrfToken: string | null = null;
let onSignedOut: (() => void) | null = null;

export function setCsrfToken(token: string | null): void {
  csrfToken = token;
}

/** Called when the server says the session has ended (expired, or logged out elsewhere). */
export function onSessionEnded(handler: () => void): void {
  onSignedOut = handler;
}

type Method = 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE';

export async function api<T>(path: string, method: Method = 'GET', body?: unknown): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (method !== 'GET' && csrfToken) headers['X-CSRF-Token'] = csrfToken;

  const response = await fetch(apiUrl(path), {
    method,
    headers,
    credentials: 'same-origin',
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (response.status === 204) return undefined as T;

  const data: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const problem = (data && typeof data === 'object' ? data : null) as Record<string, unknown> | null;
    // Behind StudioHub, reloading takes the browser through the hub's sign-in.
    if (response.status === 401 && HUB) location.reload();
    else if (response.status === 401 && !path.startsWith('/auth/')) onSignedOut?.();
    throw new ApiError(response.status, problem);
  }
  return data as T;
}

// ---------------------------------------------------------------------------
// Shapes returned by the API (the parts the app uses)

export type Role = 'owner' | 'member';

export interface User {
  id: string;
  email: string;
  name: string;
  role: Role;
  active?: boolean;
  signs_in_with?: 'password' | 'studiohub';
  created_at: string;
  last_login_at: string | null;
}

export interface Session {
  user: User;
  csrf_token: string;
}

export interface AuthStatus {
  setup_required: boolean;
  /** Behind StudioHub: it signs people in, and manages who can use Forms. */
  hub?: boolean;
  user: Session | null;
}

export interface Page<T> {
  data: T[];
  next_cursor: string | null;
}

export interface ApiKey {
  id: string;
  name: string;
  prefix: string;
  scopes: string[];
  created_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
  /** Only in the response that creates the key. */
  token?: string;
}

export interface Business {
  name: string;
  time_zone: string;
}

export interface Settings extends SendingSettings {
  business: Business;
  base_url: string;
}

/** Every page of a list endpoint, for small collections. */
export async function all<T>(path: string): Promise<T[]> {
  const items: T[] = [];
  let cursor: string | null = null;
  do {
    const sep = path.includes('?') ? '&' : '?';
    const page: Page<T> = await api<Page<T>>(`${path}${sep}limit=200${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ''}`);
    items.push(...page.data);
    cursor = page.next_cursor;
  } while (cursor);
  return items;
}

// ---------------------------------------------------------------------------
// Forms

export type InputType =
  | 'short_text' | 'long_text' | 'email' | 'phone' | 'number' | 'date'
  | 'single_choice' | 'multiple_choice' | 'yes_no' | 'consent' | 'hidden' | 'file';
export type LayoutType = 'heading' | 'paragraph' | 'divider' | 'page_break';
export type FileKind = 'images' | 'pdf' | 'documents' | 'any';
export type FieldType = InputType | LayoutType;
export type ContactRole = '' | 'name' | 'first_name' | 'last_name' | 'email' | 'phone' | 'company' | 'source';

export interface FormField {
  key: string;
  type: FieldType;
  label: string;
  help: string;
  placeholder: string;
  required: boolean;
  width: 'full' | 'half';
  max_length: number | null;
  min: number | null;
  max: number | null;
  step: number | null;
  min_date: string | null;
  max_date: string | null;
  options: string[];
  display: 'radio' | 'dropdown';
  text: string;
  default: string;
  contact: ContactRole;
  accept: FileKind[];
  max_files: number;
  max_size_mb: number;
  show_if: { field: string; value: string } | null;
}

export interface Success {
  kind: 'message' | 'redirect';
  message: string;
  redirect_url: string;
}

export interface Theme {
  preset: 'light' | 'dark';
  accent: string;
  page: string;
  card: string;
  text: string;
  radius: number;
  font: 'system' | 'serif' | 'rounded' | 'mono';
}

export interface FormDefinition {
  title: string;
  intro: string;
  fields: FormField[];
  submit_label: string;
  success: Success;
  theme: Theme;
}

export type FormStatus = 'draft' | 'open' | 'closed';

export interface FormSummary {
  id: string;
  name: string;
  slug: string;
  status: FormStatus;
  title: string;
  fields: number;
  published_version: number | null;
  unpublished_changes: boolean;
  submissions: number | null;
  new_submissions: number | null;
  created_at: string;
  updated_at: string;
}

export interface Form extends FormSummary {
  revision: number;
  url: string;
  definition: FormDefinition;
  published_at: string | null;
  published_by: string | null;
}

export interface FormVersion {
  version: number;
  published_at: string;
  published_by: string;
  submissions: number;
}

// ---------------------------------------------------------------------------
// Submissions

export type SubmissionStatus = 'new' | 'read' | 'done' | 'spam';
export type InboxView = 'inbox' | 'new' | 'read' | 'done' | 'spam' | 'starred' | 'all';
export interface FileAnswer { id: string; name: string; size: number; type: string }
export type AnswerValue = string | number | boolean | string[] | FileAnswer[] | null;

export interface Submission {
  id: string;
  form_id: string;
  version: number;
  status: SubmissionStatus;
  spam_reason: string;
  starred: boolean;
  name: string;
  email: string;
  answers: Record<string, AnswerValue>;
  created_at: string;
  updated_at: string;
}

export interface Note {
  id: string;
  author: string;
  body: string;
  created_at: string;
}

export interface SubmissionDetail extends Submission {
  fields: Array<{ key: string; label: string; type: FieldType }>;
  notes: Note[];
  jobs: Job[];
  consents: Array<{ field_key: string; wording: string; created_at: string }>;
  files: Array<{ id: string; field_key: string; name: string; content_type: string; size: number }>;
  ip: string | null;
  user_agent: string;
  referrer: string;
}

export type InboxCounts = Record<'inbox' | 'new' | 'read' | 'done' | 'spam' | 'starred', number>;

export interface SubmissionPage extends Page<Submission> {
  counts: InboxCounts;
  /** How many there are altogether, when asked for by `offset`. */
  total: number;
}

export function answerText(value: AnswerValue | undefined): string {
  if (value === null || value === undefined) return '';
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  if (Array.isArray(value)) return value.map((v) => (typeof v === 'string' ? v : v.name)).join(', ');
  return String(value);
}

// ---------------------------------------------------------------------------
// Email

export type ProviderName = 'postmark' | 'mailgun' | 'smtp2go' | 'authsmtp' | 'smtp';

export interface SendingSettings {
  sender: { from_name: string; from_email: string | null; reply_to: string | null };
  provider: { active: ProviderName | '' };
  postmark: { message_stream: string; server_token_set: boolean };
  mailgun: { domain: string; region: 'us' | 'eu'; api_key_set: boolean };
  smtp2go: { api_key_set: boolean };
  relay: { host: string; port: number; username: string; security: 'starttls' | 'tls' | 'none'; password_set: boolean };
  captcha: { provider: '' | 'turnstile' | 'hcaptcha'; site_key: string; secret_set: boolean };
  storage: { uploads_limit_mb: number };
  campaign: { url: string; api_key_set: boolean };
  ledger: { url: string; api_key_set: boolean };
}

export interface SendingStatus {
  provider: ProviderName | null;
  label: string | null;
  configured: boolean;
  ready: boolean;
  problems: string[];
  last_check: { ok: boolean; message: string; checked_at: string } | null;
  unsent: number;
  /** Behind StudioHub: emails go through the hub, with the account's sending setup. */
  through_hub: boolean;
}

export interface FormSettings {
  notifications: { enabled: boolean; to: string[]; subject: string };
  autoreply: { enabled: boolean; subject: string; body: string; include_answers: boolean };
  spam: { challenge: 'none' | 'proof_of_work' | 'captcha' };
  privacy: { retention_days: number | null };
  limits: { close_at: string | null; max_submissions: number | null; closed_message: string };
  routing: {
    campaign: { enabled: boolean; list_id: string; list_name: string; consent_field: string; covered_by?: string };
    ledger: { enabled: boolean; title: string };
    webhooks: Array<{ url: string; secret: string; enabled: boolean }>;
  };
}

export interface Check { ok: boolean; message: string; checked_at: string }

export interface SetupStatus {
  steps: Array<{ key: string; done: boolean }>;
  complete: boolean;
  studio_apps: boolean;
  first_form: { id: string; slug: string } | null;
  published_form: { id: string; slug: string } | null;
}

export interface FormStats {
  days: Array<{ day: string; views: number; answers: number }>;
  views: number;
  answers: number;
  completion: number | null;
}

export interface FormTemplate {
  id: string;
  name: string;
  description: string;
}

export interface Job {
  id: string;
  kind: string;
  template: string | null;
  to: string | null;
  status: 'queued' | 'running' | 'done' | 'failed';
  attempts: number;
  last_error: string;
  run_at: string;
  updated_at: string;
}
