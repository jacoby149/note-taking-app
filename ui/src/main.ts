import './tokens.css';
import './styles.css';

import {
  ApiClient,
  ApiError,
  Note,
  NoteRevision,
  Team,
  User,
  clearToken,
  currentClient,
  loadToken,
  saveToken,
} from './api';
import { runDemo } from './demo';
import type { Choice } from './compare';
import { icon } from './icons';
import type { NoteImageAccess } from './note-markdown';

// ---------------------------------------------------------------------------
// State & helpers
// ---------------------------------------------------------------------------

let me: User | null = null;
let documentDraft: { pending: () => boolean; canLeave: () => boolean; dispose: () => void } | undefined;

const root = () => document.getElementById('app') as HTMLElement;

function esc(value: string): string {
  return value
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

function fmt(iso: string): string {
  return parseDate(iso).toLocaleString([], {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function parseDate(iso: string): Date {
  // ClickHouse can return a UTC datetime without a timezone suffix.
  return new Date(/(?:Z|[+-]\d{2}:\d{2})$/i.test(iso) ? iso : `${iso}Z`);
}

function timeAgo(iso: string): string {
  const seconds = Math.round((Date.now() - parseDate(iso).getTime()) / 1000);
  if (seconds < 60) return 'just now';
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = Math.round(hours / 24);
  if (days < 7) return `${days} d ago`;
  return fmt(iso);
}

function toast(message: string, kind: 'error' | 'ok' = 'error'): void {
  document.querySelector('.toast')?.remove();
  const el = document.createElement('div');
  el.className = `toast toast-${kind}`;
  el.role = kind === 'error' ? 'alert' : 'status';
  el.textContent = message;
  document.body.appendChild(el);
  window.setTimeout(() => el.remove(), kind === 'error' ? 6000 : 3000);
}

function apiErr(e: unknown): string {
  if (e instanceof ApiError) return `${e.detail} (HTTP ${e.status})`;
  return e instanceof Error ? e.message : String(e);
}

// ---------------------------------------------------------------------------
// Routing
// ---------------------------------------------------------------------------

type Route =
  | { name: 'notes' }
  | { name: 'note'; id: string }
  | { name: 'teams' }
  | { name: 'team'; id: string };

function notesUrl({ teamIds = [], q = '', sort = 'recent' }: {
  teamIds?: Iterable<string>; q?: string; sort?: string;
} = {}): string {
  const params = new URLSearchParams();
  for (const id of teamIds) params.append('team_id', id);
  if (q) params.set('q', q);
  if (sort === 'team') params.set('sort', sort);
  return params.size ? `/notes?${params}` : '/notes';
}

function parseRoute(): Route {
  const parts = window.location.pathname.split('/').filter(Boolean);
  if (parts[0] === 'notes' && parts[1]) return { name: 'note', id: parts[1] };
  if (parts[0] === 'teams' && parts[1]) return { name: 'team', id: parts[1] };
  if (parts[0] === 'teams') return { name: 'teams' };
  return { name: 'notes' };
}

async function render(): Promise<void> {
  documentDraft?.dispose();
  const app = root();
  app.innerHTML = '';

  if (!loadToken()) {
    renderAuth(app);
    return;
  }
  try {
    me = await currentClient().me();
  } catch {
    clearToken();
    me = null;
    renderAuth(app);
    return;
  }
  renderShell(app, parseRoute());
}

// ---------------------------------------------------------------------------
// Auth view
// ---------------------------------------------------------------------------

function renderAuth(app: HTMLElement): void {
  app.innerHTML = `
    <div class="auth-wrap">
      <div class="auth-card">
        <h1 class="auth-brand"><img src="/nothing-notes-wordmark.png" alt="Nothing Notes" /></h1>
        <p class="tagline">Git for notes. When edits collide, bring them together.</p>
        <p class="muted auth-sub">Capture, share, and keep the whole history of your team's notes — even the deleted ones.</p>
        <div class="auth-tabs">
          <button id="tab-login" class="auth-tab active" type="button">Sign in</button>
          <button id="tab-register" class="auth-tab" type="button">Create account</button>
        </div>
        <form id="auth-form">
          <label>Email
            <input id="auth-email" type="email" required placeholder="you@example.com" />
          </label>
          <label id="name-field">Full name
            <input id="auth-name" type="text" placeholder="Ada Lovelace" />
          </label>
          <label>Password
            <input id="auth-password" type="password" required minlength="8" placeholder="at least 8 characters" />
          </label>
          <div id="auth-error" class="form-error"></div>
          <button type="submit" class="btn btn-primary" id="auth-submit">Sign in</button>
        </form>
        <p class="hint">
          Tip: after signing in, hit <b>Run the demo</b> to watch the backend do a
          full shared-notes story with its audit trail.
        </p>
      </div>
    </div>`;

  let mode: 'login' | 'register' = 'login';
  const form = app.querySelector<HTMLFormElement>('#auth-form')!;
  const nameInput = app.querySelector<HTMLInputElement>('#auth-name')!;
  const nameField = app.querySelector<HTMLLabelElement>('#name-field')!;
  const submitBtn = app.querySelector<HTMLButtonElement>('#auth-submit')!;

  const setMode = (m: 'login' | 'register') => {
    mode = m;
    app.querySelector('#tab-login')!.classList.toggle('active', m === 'login');
    app.querySelector('#tab-register')!.classList.toggle('active', m === 'register');
    nameInput.required = m === 'register';
    nameField.hidden = m !== 'register';
    submitBtn.textContent = m === 'login' ? 'Sign in' : 'Create account';
  };
  app.querySelector('#tab-login')!.addEventListener('click', () => setMode('login'));
  app.querySelector('#tab-register')!.addEventListener('click', () => setMode('register'));
  setMode('login');

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const email = app.querySelector<HTMLInputElement>('#auth-email')!.value.trim();
    const password = app.querySelector<HTMLInputElement>('#auth-password')!.value;
    const errorEl = app.querySelector<HTMLDivElement>('#auth-error')!;
    errorEl.textContent = '';
    try {
      // login/register are public; the Bearer value is irrelevant for them.
      const anon = new ApiClient(loadToken() ?? 'anonymous');
      if (mode === 'login') {
        const token = await anon.login(email, password);
        saveToken(token.access_token);
      } else {
        const name = nameInput.value.trim() || email.split('@')[0];
        const registered = await anon.register(email, password, name);
        saveToken(registered.access_token);
      }
      void render();
    } catch (e) {
      errorEl.textContent = apiErr(e);
    }
  });
}

function navigate(path: string): void {
  if (documentDraft && !documentDraft.canLeave()) return;
  if (path !== window.location.pathname + window.location.search + window.location.hash) {
    window.history.pushState(null, '', path);
    window.scrollTo(0, 0);
  }
  void render();
}

function showDialog(html: string, label: string): HTMLDialogElement {
  const dialog = document.createElement('dialog');
  dialog.className = 'dialog';
  dialog.setAttribute('aria-label', label);
  dialog.innerHTML = html;
  dialog.addEventListener('close', () => dialog.remove(), { once: true });
  document.body.appendChild(dialog);
  dialog.showModal();
  return dialog;
}

// ---------------------------------------------------------------------------
// Shell (header + view)
// ---------------------------------------------------------------------------

function renderShell(app: HTMLElement, route: Route): void {
  const notesActive = route.name.startsWith('note');
  const user = me!;
  const initials = user.full_name.trim().split(/\s+/).slice(0, 2)
    .map((part) => [...part][0] ?? '').join('').toUpperCase() || '?';
  app.innerHTML = `
    <header class="topbar">
      <div class="topbar-inner">
        <a class="brand" href="/notes"><img src="/nothing-notes-wordmark.png" alt="Nothing Notes" /></a>
        <div class="topbar-right">
          <button id="demo-btn" class="btn btn-ghost">${icon('play')} Run the demo</button>
          <details class="account">
            <summary class="user-chip" aria-label="Account: ${esc(user.full_name)}">
              <span class="avatar" aria-hidden="true">${esc(initials)}</span><span class="account-name">${esc(user.full_name)}</span><span class="chevron" aria-hidden="true">⌄</span>
            </summary>
            <div class="account-menu"><span class="muted">${esc(user.email)}</span><button id="logout-btn" class="btn btn-ghost">Sign out</button></div>
          </details>
        </div>
      </div>
    </header>
    <div class="workspace">
      <aside class="sidebar">
        <p class="eyebrow sidebar-label">Workspace</p>
        <nav class="nav-list" aria-label="Workspace">
          <a href="/notes" ${notesActive ? 'aria-current="page"' : ''}>${icon('notes')} Notes</a>
          <a href="/teams" ${!notesActive ? 'aria-current="page"' : ''}>${icon('teams')} Teams</a>
        </nav>
        <div class="sidebar-resources">
          <p class="eyebrow sidebar-label">Resources</p>
          <nav class="nav-list resource-list" aria-label="Resources">
            <a href="https://github.com/jacoby149/note-taking-app" target="_blank" rel="noopener">${icon('code')} GitHub repo ${icon('external')}</a>
            <a href="https://github.com/jacoby149/note-taking-app/blob/dev/knowledge-base/business-case/deck/ui-plan.pdf" target="_blank" rel="noopener">${icon('presentation')} Business presentation ${icon('external')}</a>
          </nav>
        </div>
        <div class="sidebar-footer">${icon('branch')}<div><strong>Git for notes</strong><span>Every revision has a home.</span></div></div>
      </aside>
      <main id="view" class="view"></main>
    </div>`;

  app.querySelector('#logout-btn')!.addEventListener('click', () => {
    if (documentDraft && !documentDraft.canLeave()) return;
    documentDraft?.dispose();
    clearToken();
    me = null;
    navigate('/notes');
  });
  app.querySelector('#demo-btn')!.addEventListener('click', openDemo);

  void routeView(app.querySelector('#view')!, route);
}

async function routeView(container: HTMLElement, route: Route): Promise<void> {
  container.innerHTML = '<div class="loading">Loading…</div>';
  try {
    switch (route.name) {
      case 'notes':
        await viewNotes(container);
        break;
      case 'note':
        await viewNoteDetail(container, route.id);
        break;
      case 'teams':
        await viewTeams(container);
        break;
      case 'team':
        await viewTeamDetail(container, route.id);
        break;
    }
  } catch (e) {
    container.innerHTML = `<div class="empty">
      <p class="error-text">${esc(apiErr(e))}</p>
      <a class="btn btn-ghost" href="/notes">← Back to notes</a>
    </div>`;
  }
}

// ---------------------------------------------------------------------------
// Notes library
// ---------------------------------------------------------------------------

const NOTES_LAYOUT_KEY = 'nothing_notes_layout';
type NotesLayout = 'list' | 'tiles';

async function viewNotes(container: HTMLElement): Promise<void> {
  const params = new URLSearchParams(window.location.search);
  const selectedTeams = new Set(params.getAll('team_id').filter(Boolean));
  const client = currentClient();
  const teams = (await client.listTeams()).sort((a, b) => a.name.localeCompare(b.name));
  const teamRanks = new Map(teams.map((team, index) => [team.id, index]));
  const teamName = (id: string | null) =>
    id ? teams.find((t) => t.id === id)?.name ?? 'Unknown team' : null;
  const teamRank = (id: string | null) =>
    id === null ? teams.length + 1 : teamRanks.get(id) ?? teams.length;

  container.innerHTML = `
    <div class="page-head">
      <div>
        <p class="eyebrow">Workspace / Library</p>
        <h1>Your notes</h1>
        <p class="muted">A home for your own notes and the ones you share with your teams.</p>
      </div>
      <div class="row-gap library-actions">
        <button type="button" id="compare-notes" class="btn btn-ghost">${icon('branch')} Compare notes</button>
        <button id="new-note" class="btn btn-primary">${icon('plus')} New note</button>
      </div>
    </div>
    <div class="toolbar">
      <div class="search-field">${icon('search')}<input id="search" type="search" aria-label="Search notes by keyword" placeholder="Search title or content…" /></div>
      <details class="team-picker">
        <summary class="btn btn-ghost">${icon('teams')} Filter by team</summary>
        <div class="team-picker-panel" role="group" aria-label="Filter by team">
          ${teams.map((t) => `
            <label><input type="checkbox" value="${esc(t.id)}" /> <span>${esc(t.name)}</span></label>
          `).join('') || '<p class="muted">You don’t belong to any teams yet.</p>'}
        </div>
      </details>
      <select id="note-sort" class="library-sort" aria-label="Sort by">
        <option value="recent">Recently updated</option>
        <option value="team">Team (A–Z)</option>
      </select>
      <div class="layout-switch" role="group" aria-label="Notes layout">
        <button type="button" class="btn" data-layout="list">${icon('list')} List</button>
        <button type="button" class="btn" data-layout="tiles">${icon('tiles')} Tiles</button>
      </div>
    </div>
    <div class="list-heading">
      <div id="library-scope" class="library-scope">
        <h2>Notes</h2>
      </div>
      <span id="note-count" class="badge" aria-live="polite"></span>
    </div>
    <div id="note-list" class="card-list note-list"></div>`;

  const listEl = container.querySelector<HTMLElement>('#note-list')!;
  const count = container.querySelector('#note-count')!;
  const search = container.querySelector<HTMLInputElement>('#search')!;
  const sort = container.querySelector<HTMLSelectElement>('#note-sort')!;
  const picker = container.querySelector<HTMLDetailsElement>('.team-picker')!;
  const pickerButton = picker.querySelector('summary')!;
  const teamChoices = picker.querySelectorAll<HTMLInputElement>('input');
  const scope = container.querySelector('#library-scope')!;
  search.value = params.get('q') ?? '';
  sort.value = params.get('sort') === 'team' ? 'team' : 'recent';

  const layoutButtons = container.querySelectorAll<HTMLButtonElement>('.layout-switch button');

  const applyLayout = (layout: NotesLayout) => {
    listEl.dataset.layout = layout;
    layoutButtons.forEach((button) => {
      button.setAttribute('aria-pressed', String(button.dataset.layout === layout));
    });
  };
  applyLayout(localStorage.getItem(NOTES_LAYOUT_KEY) === 'tiles' ? 'tiles' : 'list');
  layoutButtons.forEach((button) => {
    button.addEventListener('click', () => {
      const layout = button.dataset.layout === 'tiles' ? 'tiles' : 'list';
      applyLayout(layout);
      localStorage.setItem(NOTES_LAYOUT_KEY, layout);
    });
  });
  let request = 0;
  let notes: Note[] | null = null;

  const updateSummary = () => {
    picker.classList.toggle('has-selection', selectedTeams.size > 0);
    teamChoices.forEach((choice) => { choice.checked = selectedTeams.has(choice.value); });
    scope.querySelectorAll('button').forEach((chip) => chip.remove());
    for (const id of selectedTeams) {
      const name = teamRanks.has(id) ? teamName(id)! : 'Unavailable team';
      scope.insertAdjacentHTML('beforeend', `<button type="button" class="badge badge-team" data-team="${esc(id)}" aria-label="Remove ${esc(name)} filter">${icon('teams')} <span>${esc(name)}</span> ${icon('close')}</button>`);
    }
  };
  updateSummary();

  const updateUrl = () => {
    window.history.replaceState(null, '', notesUrl({ teamIds: selectedTeams, q: search.value, sort: sort.value }));
  };

  const drawList = () => {
    if (!notes) return;
    const matches = selectedTeams.size
      ? notes.filter((note) => note.team_id !== null && selectedTeams.has(note.team_id))
      : notes;
    count.textContent = `${matches.length} ${matches.length === 1 ? 'note' : 'notes'}`;
    if (!matches.length) {
      listEl.innerHTML = search.value.trim() || selectedTeams.size
        ? '<div class="empty"><strong>No matching notes</strong><p>Try a different search or team filter.</p></div>'
        : `<div class="empty">${icon('notes')}<strong>Start with a note</strong><p>Create a note of your own, or run the demo to see a shared note’s history.</p><button class="btn btn-ghost" id="demo-from-empty">${icon('play')} Run the demo</button></div>`;
      listEl.querySelector('#demo-from-empty')?.addEventListener('click', openDemo);
      return;
    }
    // Keep the API's newest-first order within each team and when switching back.
    const rows = sort.value === 'team'
      ? [...matches].sort((a, b) => teamRank(a.team_id) - teamRank(b.team_id))
      : matches;
    listEl.innerHTML = rows
      .map(
        (n) => `
          <a class="card note-card" href="/notes/${encodeURIComponent(n.id)}">
            <span class="note-glyph">${icon('notes')}</span>
            <div class="note-card-text">
            <div class="card-top">
              <span class="card-title">${esc(n.title)}</span>
              ${n.team_id
                ? `<span class="badge badge-team">${icon('teams')} ${esc(teamName(n.team_id) ?? '?')}</span>`
                : `<span class="badge badge-personal">${icon('lock')} Personal</span>`}
            </div>
            <div class="card-excerpt">${esc(n.content || '—')}</div>
            <div class="card-meta">Updated ${timeAgo(n.updated_at)}</div>
            </div>
            <span class="note-arrow">${icon('arrow')}</span>
          </a>`,
      )
      .join('');
  };

  let debounce: number | undefined;
  const refreshList = async () => {
    window.clearTimeout(debounce);
    const q = search.value.trim();
    const id = ++request;
    listEl.setAttribute('aria-busy', 'true');
    try {
      // The API already limits results to notes the current user can access.
      const rows = await client.listNotes({ q: q || null });
      if (id !== request || !listEl.isConnected) return;
      notes = rows;
      drawList();
    } catch (e) {
      if (id === request) {
        notes = null;
        count.textContent = '';
        listEl.innerHTML = `<div class="empty"><p class="error-text">${esc(apiErr(e))}</p></div>`;
      }
    } finally {
      if (id === request) listEl.removeAttribute('aria-busy');
    }
  };

  container.querySelector('#new-note')!.addEventListener('click', () => openNewNote(container, teams));
  container.querySelector('#compare-notes')!.addEventListener('click', () => void openNoteComparison(container, client, teamName));
  search.addEventListener('input', () => {
    updateUrl();
    window.clearTimeout(debounce);
    debounce = window.setTimeout(refreshList, 250);
  });
  const applyTeamFilter = () => {
    updateSummary();
    updateUrl();
    drawList();
  };
  teamChoices.forEach((choice) => choice.addEventListener('change', () => {
    if (choice.checked) selectedTeams.add(choice.value);
    else selectedTeams.delete(choice.value);
    applyTeamFilter();
  }));
  scope.addEventListener('click', (event) => {
    const chip = (event.target as Element).closest<HTMLButtonElement>('button[data-team]');
    if (!chip) return;
    const index = [...selectedTeams].indexOf(chip.dataset.team!);
    selectedTeams.delete(chip.dataset.team!);
    applyTeamFilter();
    const chips = scope.querySelectorAll<HTMLButtonElement>('button');
    (chips[index] ?? chips[index - 1] ?? pickerButton).focus();
  });
  picker.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && picker.open) {
      picker.open = false;
      pickerButton.focus();
    }
  });
  container.addEventListener('click', (event) => {
    if (!picker.contains(event.target as Node)) picker.open = false;
  });
  sort.addEventListener('change', () => {
    updateUrl();
    drawList();
  });

  await refreshList();
}

// ---------------------------------------------------------------------------
// Compare two notes and compose a new one without modifying either original
// ---------------------------------------------------------------------------

async function openNoteComparison(container: HTMLElement, client: ApiClient, teamName: (id: string | null) => string | null): Promise<void> {
  const dialog = showDialog(`
    <div class="modal compare-modal">
      <div class="compare-heading"><h3>Compare notes</h3><div class="row-gap">
        <button type="button" class="btn btn-ghost btn-sm" id="change-compare-notes" hidden>Change notes</button>
        <button type="button" class="btn btn-ghost btn-sm" id="compare-close">Close</button>
      </div></div>
      <div id="compare-workspace" aria-busy="true"><p class="muted">Loading notes…</p></div>
    </div>`, 'Compare notes');
  const workspace = dialog.querySelector<HTMLElement>('#compare-workspace')!;
  const close = dialog.querySelector<HTMLButtonElement>('#compare-close')!;
  const changeNotes = dialog.querySelector<HTMLButtonElement>('#change-compare-notes')!;
  close.addEventListener('click', () => dialog.close());

  let notes: Note[];
  let comparison: typeof import('./compare');
  try {
    [notes, comparison] = await Promise.all([client.listNotes(), import('./compare')]);
  } catch (e) {
    workspace.innerHTML = `<p class="error-text" role="alert">${esc(apiErr(e))}</p>`;
    return;
  } finally {
    workspace.removeAttribute('aria-busy');
  }
  if (!dialog.open) return;
  if (notes.length < 2) {
    workspace.innerHTML = '<p class="muted">You need at least two notes to compare.</p>';
    return;
  }
  const sources = notes.map((note) => ({
    ...note, label: `${note.title} · ${teamName(note.team_id) ?? 'Personal'}`, credit: `#${note.id.slice(0, 8)}`,
  }));
  const options = sources.map((source, index) => `<option value="${index}">${esc(source.label)}</option>`).join('');
  workspace.innerHTML = `
    <form id="compare-picker">
      <p class="muted">Pick a starting note and a second note to compare. Neither original will be changed.</p>
      <div class="two-col compare-pair">
        <label>First note <select id="compare-first" required><option value="">Choose the starting note</option>${options}</select></label>
        <label>Second note <select id="compare-second" required><option value="">Choose another note</option>${options}</select></label>
      </div>
      <button type="submit" class="btn btn-primary">Open comparison</button>
    </form>
    <div id="compare-result"></div>`;
  const picker = workspace.querySelector<HTMLFormElement>('#compare-picker')!;
  const firstSelect = picker.querySelector<HTMLSelectElement>('#compare-first')!;
  const secondSelect = picker.querySelector<HTMLSelectElement>('#compare-second')!;
  const result = workspace.querySelector<HTMLElement>('#compare-result')!;
  const setReviewing = (reviewing: boolean) => {
    dialog.classList.toggle('compare-reading', reviewing);
    changeNotes.hidden = !reviewing;
    picker.hidden = reviewing;
  };
  changeNotes.addEventListener('click', () => {
    result.replaceChildren();
    setReviewing(false);
    firstSelect.focus();
  });
  picker.addEventListener('change', () => {
    for (const option of firstSelect.options) option.disabled = !!option.value && option.value === secondSelect.value;
    for (const option of secondSelect.options) option.disabled = !!option.value && option.value === firstSelect.value;
  });
  picker.addEventListener('submit', (e) => {
    e.preventDefault();
    if (!firstSelect.value || !secondSelect.value || firstSelect.value === secondSelect.value) return;
    const first = sources[Number(firstSelect.value)];
    const second = sources[Number(secondSelect.value)];
    setReviewing(true);
    renderComparisonReview(result, comparison, first, second, 'note', (content) => {
      dialog.close();
      openNewNote(container, [], { title: first.title, alternateTitle: second.title, content });
    });
  });
}

type CompareSource = Pick<Note, 'title' | 'content'> & { credit: string };

function renderComparisonReview(
  result: HTMLElement,
  { compareNotes, draftContent, renderCompareText }: typeof import('./compare'),
  first: CompareSource,
  second: CompareSource,
  kind: 'note' | 'revision',
  onDraft: (content: string) => void,
): void {
  const isRevision = kind === 'revision';
  const { sections, coarse } = compareNotes(first.content, second.content);
  const readChoice = (form: FormData, index: number): Choice => {
    const keepFirst = form.get(`section-${index}-first`) === 'keep';
    const keepSecond = form.get(`section-${index}-second`) === 'keep';
    return keepFirst ? (keepSecond ? 'both' : 'first') : (keepSecond ? 'second' : 'neither');
  };
  const renderVariant = (lines: string[], start: number, side: 'first' | 'second', index: number, other: string[]) => {
    if (!lines.length) return '';
    const source = side === 'first' ? first : second;
    const sourceLine = lines.length === 1 ? `line ${start}` : `lines ${start}–${start + lines.length - 1}`;
    const name = `section-${index}-${side}`;
    const keep = side === 'first';
    const noNewline = !lines[lines.length - 1].endsWith('\n') && other[other.length - 1]?.endsWith('\n');
    return `<div class="compare-variant compare-${side}">
      <div class="compare-variant-head">
        <div id="${name}-source" class="compare-source"><strong>${esc(source.title)}</strong> · ${esc(source.credit)} · ${sourceLine}${noNewline ? ' · No final newline' : ''}</div>
        <div class="compare-decision" role="group" aria-labelledby="${name}-source">
          <label><input type="radio" name="${name}" value="keep" ${keep ? 'checked' : ''}><span>Keep</span></label>
          <label><input type="radio" name="${name}" value="remove" ${keep ? '' : 'checked'}><span>Remove</span></label>
        </div>
      </div>
      <div class="compare-text">${renderCompareText(lines)}</div>
    </div>`;
  };
  result.innerHTML = `
    <form id="compare-choices">
      <div class="compare-document">
        <h2 id="compare-differences" tabindex="-1">${isRevision ? `${esc(first.credit)} and ${esc(second.credit)}` : esc(first.title)}</h2>
        ${coarse ? '<p class="hint">Too many differences to compare line by line. Keep the passages you want, then edit the draft.</p>' : ''}
        <div class="compare-body" role="region" aria-label="${isRevision ? 'Revision' : 'Note'} comparison">
          ${sections.length ? sections.map((section, index) => section.kind === 'same'
            ? `<div class="compare-text">${renderCompareText(section.lines)}</div>`
            : `<div class="compare-change" data-section="${index}">
              <div class="compare-text compare-change-preview" ${section.first.length ? '' : 'hidden'}>${section.first.length ? renderCompareText(section.first) : ''}</div>
              <details>
                <summary>${!section.first.length ? 'Review addition' : !section.second.length ? 'Review removal' : 'Review change'}</summary>
                <div class="compare-alternatives">${renderVariant(section.first, section.firstLine, 'first', index, section.second)}${renderVariant(section.second, section.secondLine, 'second', index, section.first)}</div>
              </details>
            </div>`).join('')
            : `<p class="muted">Both ${kind}s are empty.</p>`}
        </div>
      </div>
      <div class="compare-footer"><button type="submit" class="btn btn-primary">Make draft</button></div>
    </form>`;
  result.querySelector<HTMLElement>('#compare-differences')!.focus();
  const comparisonForm = result.querySelector<HTMLFormElement>('#compare-choices')!;
  comparisonForm.addEventListener('change', (event) => {
    const change = (event.target as HTMLElement).closest<HTMLElement>('.compare-change');
    if (!change) return;
    const index = Number(change.dataset.section);
    const choice = readChoice(new FormData(comparisonForm), index);
    const text = draftContent([sections[index]], new Map([[0, choice]]));
    const preview = change.querySelector<HTMLElement>('.compare-change-preview')!;
    preview.hidden = !text;
    preview.innerHTML = text ? renderCompareText([text]) : '';
  });
  comparisonForm.addEventListener('submit', (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget as HTMLFormElement);
    const choices = new Map<number, Choice>();
    sections.forEach((section, index) => {
      if (section.kind !== 'change') return;
      choices.set(index, readChoice(form, index));
    });
    onDraft(draftContent(sections, choices));
  });
}

// ---------------------------------------------------------------------------
// Note detail + revision history (the star of the show)
// ---------------------------------------------------------------------------

async function viewNoteDetail(container: HTMLElement, id: string, reopenHistory?: boolean): Promise<void> {
  const client = currentClient();
  const [history, teams, { renderNoteMarkdown }] = await Promise.all([
    client.noteHistory(id), client.listTeams(), import('./note-markdown'),
  ]);
  const latest = history[history.length - 1];
  if (!latest) throw new Error('No revisions found for this note.');
  const deleted = latest.event === 'deleted';
  const team = teams.find((t) => t.id === latest.team_id);
  const author = latest.created_by_name?.trim() || 'Unknown author';

  container.innerHTML = `
    <div class="note-detail">
      <div class="note-toolbar">
        <a class="note-back" href="/notes">← All notes</a>
        <div class="note-actions">
          ${deleted ? '' : `<button id="edit-note" class="btn note-action" type="button">${icon('edit')} Edit</button>`}
          <button id="toggle-history" class="btn note-action" type="button" aria-controls="note-history" aria-expanded="false">${icon('history')} History</button>
          ${deleted ? '' : `<details class="note-more" id="note-more">
            <summary class="btn note-action" aria-label="More note actions">${icon('more')}</summary>
            <div class="note-more-panel"><button id="delete-note" class="btn btn-danger" type="button">Delete note</button></div>
          </details>`}
        </div>
      </div>
      <div class="note-layout">
        <article class="reader" aria-labelledby="snapshot-title">
          <header class="note-header">
            <p class="eyebrow">${team ? `Shared with ${esc(team.name)}` : latest.team_id ? 'Team note' : 'Personal note'}</p>
            <h1 id="snapshot-title" tabindex="-1"></h1>
            <p class="note-byline">By <strong>${esc(author)}</strong> <span aria-hidden="true">·</span> <time datetime="${parseDate(latest.created_at).toISOString()}">${fmt(latest.created_at)}</time></p>
          </header>
          <div class="reader-meta">
            <span id="snapshot-label" aria-live="polite"></span>
            <button id="latest-revision" class="btn note-action" type="button" hidden>Back to latest</button>
          </div>
          ${deleted ? '<p class="note-deleted">This note was deleted. You can still read its saved versions.</p>' : ''}
          <div class="note-body note-markdown" id="snapshot-body"></div>
          <div id="document-workspace" hidden></div>
        </article>
        <aside class="panel history-panel" id="note-history" aria-labelledby="history-heading" hidden>
          <div class="history-heading"><h2 id="history-heading" tabindex="-1">Revision history</h2><span class="badge">${history.length}</span></div>
          ${!deleted && history.length > 1 ? `<button id="merge-revisions" class="btn btn-ghost" type="button">${icon('branch')} Merge revisions</button>` : ''}
          <div class="history-merge-picker" hidden>
            <p class="muted" id="merge-pick-status" aria-live="polite"></p>
            <div class="row-gap">
              <button type="button" class="btn btn-primary btn-sm" id="review-merge" disabled>Review merge</button>
              <button type="button" class="btn btn-ghost btn-sm" id="cancel-merge-pick">Cancel</button>
            </div>
          </div>
          <ol class="timeline" id="timeline"></ol>
        </aside>
      </div>
    </div>`;

  const timeline = container.querySelector<HTMLElement>('#timeline')!;
  const revisions = [...history].reverse();
  timeline.innerHTML = revisions.map((rev, index) => timelineItem(rev, index === 0)).join('');
  const revisionButtons = [...timeline.querySelectorAll<HTMLButtonElement>('.tl-content')];
  const revisionBadges = revisionButtons.map((button) => button.querySelector<HTMLElement>('.tl-merge-role')!);
  const latestButton = container.querySelector<HTMLButtonElement>('#latest-revision')!;
  const snapshotTitle = container.querySelector<HTMLElement>('#snapshot-title')!;
  const snapshotBody = container.querySelector<HTMLElement>('#snapshot-body')!;
  const historyPanel = container.querySelector<HTMLElement>('#note-history')!;
  const historyToggle = container.querySelector<HTMLButtonElement>('#toggle-history')!;
  const editBtn = container.querySelector<HTMLButtonElement>('#edit-note');
  const mergeBtn = container.querySelector<HTMLButtonElement>('#merge-revisions');
  const mergePicker = container.querySelector<HTMLElement>('.history-merge-picker')!;
  const mergeStatus = container.querySelector<HTMLElement>('#merge-pick-status')!;
  const reviewMerge = container.querySelector<HTMLButtonElement>('#review-merge')!;
  const more = container.querySelector<HTMLDetailsElement>('#note-more');
  const workspace = container.querySelector<HTMLElement>('#document-workspace')!;
  const snapshotLabel = container.querySelector<HTMLElement>('#snapshot-label')!;
  const stacked = window.matchMedia('(max-width: 1080px)');
  let selected = 0;
  let mode: 'read' | 'pick' | 'review' | 'edit' = 'read';
  const mergePicks: number[] = [];
  let cleanupEditor: (() => void) | undefined;
  function setHistoryOpen(open: boolean): void {
    historyPanel.hidden = !open;
    historyToggle.setAttribute('aria-expanded', String(open));
  }

  function showSnapshotLabel(): void {
    const rev = revisions[selected];
    snapshotLabel.textContent = [
      `Revision ${rev.revision}${selected ? '' : ' (latest)'}`,
      revisionCredit(rev),
      revisionBase(rev),
    ].filter(Boolean).join(' · ');
  }

  function selectRevision(index: number): void {
    selected = index;
    const rev = revisions[index];
    showSnapshotLabel();
    snapshotTitle.textContent = rev.title;
    renderNoteMarkdown(snapshotBody, rev.content, { noteId: rev.id, client });
    if (editBtn) editBtn.innerHTML = `${icon('edit')} ${index ? 'Edit this revision' : 'Edit'}`;
    setMode('read');
  }

  function syncRevisionCards(): void {
    revisionButtons.forEach((button, index) => {
      const pick = mergePicks.indexOf(index);
      button.disabled = mode === 'review' || mode === 'edit';
      const comparing = mode === 'pick' || mergePicks.length > 0;
      button.setAttribute('aria-pressed', String(comparing ? pick !== -1 : index === selected));
      const role = pick === 0 ? 'Base' : pick === 1 ? 'Second' : '';
      if (role) button.dataset.mergeRole = role.toLowerCase();
      else delete button.dataset.mergeRole;
      revisionBadges[index].textContent = role;
    });
    reviewMerge.disabled = mergePicks.length !== 2;
    if (mode === 'pick') {
      mergeStatus.textContent = ['Select a revision to use as the base.', 'Select a second revision to compare.', 'Select again to remove, or pick a different second revision.'][mergePicks.length];
    }
  }

  function setMode(next: typeof mode): void {
    mode = next;
    const picking = mode === 'pick';
    const reading = mode === 'read';
    workspace.hidden = reading || picking;
    snapshotBody.hidden = !workspace.hidden;
    latestButton.hidden = !reading || selected === 0;
    historyToggle.disabled = picking;
    mergePicker.hidden = !picking;
    historyPanel.classList.toggle('is-picking-merge', picking);
    if (editBtn) editBtn.disabled = !reading;
    if (mergeBtn) {
      mergeBtn.hidden = picking;
      mergeBtn.disabled = !reading;
    }
    if (more) {
      more.hidden = !reading || selected !== 0;
      more.open = false;
    }
    syncRevisionCards();
  }

  function endWork(trigger: HTMLElement): void {
    cleanupEditor?.();
    cleanupEditor = undefined;
    workspace.replaceChildren();
    mergePicks.length = 0;
    selectRevision(selected);
    (trigger === mergeBtn && historyPanel.hidden ? snapshotTitle : trigger).focus();
  }

  function editDocument(base: NoteRevision, trigger: HTMLElement, merge?: { other: NoteRevision; content: string }): void {
    setMode('edit');
    snapshotLabel.textContent = merge ? `Merging revisions ${base.revision} and ${merge.other.revision}` : `Editing revision ${base.revision}`;
    cleanupEditor = mountDocumentEditor(snapshotTitle, workspace, {
      title: base.title,
      content: merge?.content ?? base.content,
      alternateTitle: merge?.other.title,
      imageAccess: { noteId: id, client },
      hint: merge || selected !== 0 ? 'Saving creates a new latest revision. Earlier versions stay in History.' : undefined,
      saveLabel: merge ? 'Save merged revision' : 'Save revision',
      onCancel: () => endWork(trigger),
      onSave: async (title, content) => {
        await client.updateNote(id, {
          title, content, base_revision: base.revision,
          ...(merge ? { merge_revision: merge.other.revision } : {}),
        });
      },
      onSaved: async () => {
        toast(merge ? 'Merged revision saved.' : 'Revision saved.', 'ok');
        try {
          await viewNoteDetail(container, id, !historyPanel.hidden);
        } catch (e) {
          endWork(trigger);
          toast(`Saved, but couldn’t reload History: ${apiErr(e)}`);
        }
      },
    });
  }
  historyToggle.addEventListener('click', () => {
    const opening = historyPanel.hidden;
    setHistoryOpen(opening);
    if (opening && stacked.matches) historyPanel.querySelector<HTMLElement>('h2')!.focus();
  });
  revisionButtons.forEach((button, index) => button.addEventListener('click', () => {
    if (mode === 'pick') {
      const position = mergePicks.indexOf(index);
      if (position !== -1) mergePicks.splice(position, 1);
      else if (mergePicks.length < 2) mergePicks.push(index);
      else mergePicks[1] = index;
      syncRevisionCards();
      return;
    }
    selectRevision(index);
    if (stacked.matches) snapshotTitle.focus();
  }));
  latestButton.addEventListener('click', () => {
    selectRevision(0);
    snapshotTitle.focus();
  });
  selectRevision(0);
  if (reopenHistory !== undefined) {
    setHistoryOpen(reopenHistory);
    snapshotTitle.focus();
  }

  editBtn?.addEventListener('click', () => {
    editDocument(revisions[selected], editBtn);
  });
  function pickMergePair(): void {
    workspace.replaceChildren();
    showSnapshotLabel();
    setHistoryOpen(true);
    setMode('pick');
    revisionButtons[mergePicks[0] ?? selected].focus();
  }
  mergeBtn?.addEventListener('click', pickMergePair);
  container.querySelector('#cancel-merge-pick')!.addEventListener('click', () => { if (mergeBtn) endWork(mergeBtn); });
  reviewMerge.addEventListener('click', async () => {
    if (!mergeBtn || mode !== 'pick' || mergePicks.length !== 2) return;
    const [first, second] = mergePicks.map((index) => revisions[index]);
    setMode('review');
    snapshotLabel.textContent = 'Merge revisions';
    workspace.innerHTML = `
      <div class="row-gap document-merge-actions">
        <button type="button" class="btn btn-ghost" id="change-revision-pair">Change revisions</button>
        <button type="button" class="btn btn-ghost" id="cancel-merge">Cancel</button>
      </div>
      <div id="revision-comparison" aria-busy="true"><p class="muted">Loading comparison…</p></div>`;
    const compareHost = workspace.querySelector<HTMLElement>('#revision-comparison')!;
    workspace.querySelector('#change-revision-pair')!.addEventListener('click', pickMergePair);
    workspace.querySelector('#cancel-merge')!.addEventListener('click', () => endWork(mergeBtn));
    try {
      const comparison = await import('./compare');
      if (!compareHost.isConnected) return;
      renderComparisonReview(
        compareHost, comparison,
        { ...first, credit: `Revision ${first.revision}` },
        { ...second, credit: `Revision ${second.revision}` },
        'revision', (content) => editDocument(first, mergeBtn, { other: second, content }),
      );
    } catch (e) {
      compareHost.textContent = apiErr(e);
    } finally {
      compareHost.removeAttribute('aria-busy');
    }
  });
  const deleteBtn = container.querySelector('#delete-note');
  deleteBtn?.addEventListener('click', async () => {
    more!.querySelector('summary')!.focus();
    more!.open = false;
    if (!window.confirm(`Delete "${latest.title}"? You can still read its revision history.`)) return;
    try {
      await client.deleteNote(latest.id);
      toast('Note deleted. Its history is still available.', 'ok');
      await render();
    } catch (e) {
      toast(apiErr(e));
    }
  });
}

function revisionCredit(rev: NoteRevision): string {
  const name = rev.actor_name?.trim();
  const action = { created: 'Created', updated: 'Edited', deleted: 'Deleted' }[rev.event];
  return name ? `${action} by ${name}` : rev.actor_id ? `${action} by an unknown user` : `${action} · author not recorded`;
}

function revisionBase(rev: NoteRevision): string {
  if (rev.event !== 'updated') return '';
  if (rev.base_revision != null && rev.merge_revision != null) {
    return `Merged revisions ${rev.base_revision} and ${rev.merge_revision}`;
  }
  return rev.base_revision == null ? 'Starting revision not recorded' : `Based on revision ${rev.base_revision}`;
}

function timelineItem(rev: NoteRevision, latest: boolean): string {
  const eventClass = { created: 'ev-created', updated: 'ev-updated', deleted: 'ev-deleted' }[rev.event];
  const base = revisionBase(rev);
  return `
    <li class="tl-item ${rev.event === 'deleted' ? 'tl-deleted' : ''}">
      <div class="tl-rail">
        <span class="tl-dot ${eventClass}"></span>
        <span class="tl-line"></span>
      </div>
      <button class="tl-content" type="button" aria-pressed="${latest}">
        <span class="tl-head"><strong>Revision ${rev.revision}</strong><span class="tl-badges">${latest ? '<span class="badge">Latest</span>' : ''}<span class="badge tl-merge-role"></span></span></span>
        <span class="tl-credit">${esc(revisionCredit(rev))}</span>
        ${base ? `<span class="tl-time">${base}</span>` : ''}
        <span class="tl-time">${fmt(rev.occurred_at)}</span>
      </button>
    </li>`;
}

// ---------------------------------------------------------------------------
// Note editor (create / update)
// ---------------------------------------------------------------------------

function openNewNote(
  container: HTMLElement,
  teams: Team[],
  draft?: { title: string; content: string; alternateTitle: string },
  teamId = '',
): void {
  container.innerHTML = `
    <div class="note-detail">
      <article class="reader" aria-label="${draft ? 'Merged draft' : 'New note'}">
        <header class="note-header">
          <p class="eyebrow">${draft ? 'Merged draft · Personal note' : 'New note'}</p>
          <h1 id="draft-title"></h1>
        </header>
        ${draft ? '<div class="reader-meta">The original notes won’t change.</div>' : ''}
        <div id="draft-body"></div>
      </article>
    </div>`;
  const client = currentClient();
  window.scrollTo(0, 0);
  mountDocumentEditor(container.querySelector('#draft-title')!, container.querySelector('#draft-body')!, {
    title: draft?.title ?? '', content: draft?.content ?? '', alternateTitle: draft?.alternateTitle,
    hint: draft ? (draft.content.includes('note-image:') ? 'Remove private images from other notes before saving this draft.' : undefined) : 'Save this note first to upload a private image.',
    sharing: draft ? undefined : { teams, teamId },
    saveLabel: draft ? 'Save as new note' : 'Create note',
    onCancel: () => void render(),
    onSave: (title, content, team) => client.createNote(title, content, team),
    onSaved: (note) => {
      toast(draft ? 'New note saved. Both originals are unchanged.' : 'Note created.', 'ok');
      navigate(`/notes/${encodeURIComponent(note.id)}`);
    },
  });
}

function mountDocumentEditor<T>(
  heading: HTMLElement,
  workspace: HTMLElement,
  options: {
    title: string; content: string; alternateTitle?: string; hint?: string;
    imageAccess?: NoteImageAccess;
    sharing?: { teams: Team[]; teamId: string }; saveLabel: string;
    onCancel: () => void;
    onSave: (title: string, content: string, teamId: string | null) => Promise<T>;
    onSaved: (result: T) => void | Promise<void>;
  },
): () => void {
  heading.hidden = true;
  const title = document.createElement('input');
  title.id = 'document-title';
  title.className = 'document-title';
  title.type = 'text';
  title.required = true;
  title.maxLength = 255;
  title.placeholder = 'Note title';
  title.setAttribute('aria-label', 'Title');
  title.setAttribute('form', 'document-editor');
  title.value = options.title;
  heading.after(title);

  workspace.innerHTML = `
    <form id="document-editor" class="document-editor" aria-label="Note editor">
      ${options.alternateTitle !== undefined && options.alternateTitle !== options.title ? '<button type="button" class="btn btn-ghost btn-sm" id="use-second-title">Use second title</button>' : ''}
      <div class="document-editor-tools">
        <div class="document-formatting" role="group" aria-label="Text formatting"></div>
        ${options.imageAccess ? `<div class="editor-attachments">
          <input id="note-image-file" type="file" accept="image/jpeg,image/png,image/webp" hidden>
          <button id="note-image-upload" type="button" class="btn btn-ghost btn-sm" disabled>${icon('plus')} Upload image</button>
          <span id="note-image-status" class="muted" role="status"></span>
        </div>` : ''}
        ${options.hint ? `<span class="hint">${esc(options.hint)}</span>` : ''}
      </div>
      <div class="note-body note-markdown document-content"><p class="muted" role="status">Loading editor…</p></div>
      <div class="form-error" role="alert"></div>
      <div class="document-editor-actions row-gap">
        ${options.sharing ? `<label class="document-sharing">Share with <select name="team">
          <option value="">Personal (only you can see it)</option>
          ${options.sharing.teams.map((t) => `<option value="${esc(t.id)}">${esc(t.name)}</option>`).join('')}
        </select></label>` : ''}
        <div class="document-save-actions row-gap">
          <button type="button" class="btn btn-ghost" id="document-cancel">Cancel</button>
          <button type="submit" class="btn btn-primary" disabled>${options.saveLabel}</button>
        </div>
      </div>
    </form>`;

  const form = workspace.querySelector<HTMLFormElement>('form')!;
  const content = form.querySelector<HTMLElement>('.document-content')!;
  const toolbar = form.querySelector<HTMLElement>('.document-formatting')!;
  const team = form.querySelector<HTMLSelectElement>('select');
  const otherTitle = form.querySelector<HTMLButtonElement>('#use-second-title');
  const cancel = form.querySelector<HTMLButtonElement>('#document-cancel')!;
  const submit = form.querySelector<HTMLButtonElement>('button[type="submit"]')!;
  const error = form.querySelector<HTMLElement>('.form-error')!;
  const fileInput = form.querySelector<HTMLInputElement>('#note-image-file');
  const upload = form.querySelector<HTMLButtonElement>('#note-image-upload');
  const imageStatus = form.querySelector<HTMLElement>('#note-image-status');
  if (team) team.value = options.sharing?.teamId ?? '';
  const initialTeam = team?.value;
  let editor: ReturnType<typeof import('./rich-note-editor')['mountRichNoteEditor']> | undefined;
  let saving = false;
  let uploading = false;
  let disposed = false;
  const dirty = () => title.value !== options.title || editor?.isDirty() || team?.value !== initialTeam;
  const session = {
    pending: () => form.isConnected && (saving || uploading || dirty()),
    canLeave: () => !form.isConnected || (!saving && !uploading && (!dirty() || window.confirm('Discard your unsaved changes?'))),
    dispose: () => {
      if (disposed) return;
      disposed = true;
      clearDraft();
      editor?.destroy();
      title.remove();
      heading.hidden = false;
    },
  };
  documentDraft = session;
  const clearDraft = () => { if (documentDraft === session) documentDraft = undefined; };

  if (!options.title) title.focus();
  const previouslyFocused = document.activeElement;
  void import('./rich-note-editor').then(({ mountRichNoteEditor }) => {
    if (disposed || !form.isConnected) return;
    content.replaceChildren();
    editor = mountRichNoteEditor(content, toolbar, options.content, options.imageAccess);
    submit.disabled = false;
    if (upload) upload.disabled = false;
    if (options.title && document.activeElement === previouslyFocused) editor.focus();
  }).catch(() => {
    if (!disposed) content.textContent = 'Couldn’t load the editor. Cancel and try again.';
  });

  cancel.addEventListener('click', () => {
    if (!session.canLeave()) return;
    session.dispose();
    options.onCancel();
  });
  otherTitle?.addEventListener('click', () => {
    title.value = options.alternateTitle!;
    title.focus();
  });

  const imageAccess = options.imageAccess;
  if (imageAccess && fileInput && upload && imageStatus) {
    upload.addEventListener('click', () => fileInput.click());
    fileInput.addEventListener('change', async () => {
      const file = fileInput.files?.[0];
      fileInput.value = '';
      if (!editor || !file || saving || uploading) return;
      if (file.size > 8 * 1024 * 1024) {
        imageStatus.textContent = 'Choose an image under 8 MiB.';
        return;
      }
      uploading = upload.disabled = submit.disabled = cancel.disabled = true;
      imageStatus.textContent = 'Uploading image…';
      try {
        const { reference } = await imageAccess.client.uploadNoteImage(imageAccess.noteId, file);
        if (disposed || !form.isConnected) return;
        const alt = file.name.replace(/\.[^.]+$/, '').replace(/[\r\n]/g, ' ').trim() || 'Attached image';
        editor.insertAttachment(reference, alt);
        imageStatus.textContent = 'Image added. Save the note to keep it in this revision.';
      } catch (err) {
        imageStatus.textContent = apiErr(err);
      } finally {
        uploading = upload.disabled = submit.disabled = cancel.disabled = false;
      }
    });
  }
  const lock = (value: boolean) => {
    saving = title.readOnly = submit.disabled = cancel.disabled = value;
    editor?.setLocked(value);
    if (team) team.disabled = value;
    if (otherTitle) otherTitle.disabled = value;
    if (upload) upload.disabled = value;
  };
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (saving || uploading || !editor) return;
    const cleanTitle = title.value.trim();
    if (!cleanTitle) {
      error.textContent = 'Enter a title for the note.';
      title.focus();
      return;
    }
    error.textContent = '';
    lock(true);
    let result: T;
    try {
      result = await options.onSave(cleanTitle, editor.getMarkdown(), team?.value || null);
    } catch (err) {
      error.textContent = apiErr(err);
      lock(false);
      return;
    }
    clearDraft();
    try {
      if (form.isConnected) await options.onSaved(result);
    } finally {
      session.dispose();
    }
  });
  return session.dispose;
}

// ---------------------------------------------------------------------------
// Teams
// ---------------------------------------------------------------------------

async function viewTeams(container: HTMLElement): Promise<void> {
  const teams = await currentClient().listTeams();
  container.innerHTML = `
    <div class="page-head">
      <div>
        <p class="eyebrow">Workspace / Sharing</p>
        <h1>Teams</h1>
        <p class="muted">Notes shared with a team are visible and editable by every member.</p>
      </div>
      <button id="new-team" class="btn btn-primary">${icon('plus')} New team</button>
    </div>
    <div class="card-list">
      ${
        teams.length
          ? teams
              .map(
                (t) => `
        <a class="card team-card" href="/teams/${encodeURIComponent(t.id)}">
          <div class="card-top">
            <span class="card-title">${esc(t.name)}</span>
            <span class="muted">${t.member_count} ${t.member_count === 1 ? 'member' : 'members'}</span>
          </div>
          <div class="card-excerpt">${esc(t.description || 'No description')}</div>
          <div class="card-meta">Created ${fmt(t.created_at)}</div>
        </a>`,
              )
              .join('')
          : '<div class="empty">No teams yet — create one to start sharing notes.</div>'
      }
    </div>`;

  container.querySelector('#new-team')!.addEventListener('click', () => openTeamModal());
}

function openTeamModal(): void {
  const overlay = showDialog(`
    <div class="modal">
      <h3>New team</h3>
      <form id="team-form">
        <label>Name
          <input id="t-name" type="text" required maxlength="255" placeholder="e.g. Demo Crew" />
        </label>
        <label>Description
          <input id="t-desc" type="text" maxlength="2000" placeholder="What's this team for?" />
        </label>
        <div id="t-error" class="form-error"></div>
        <div class="modal-actions">
          <button type="button" class="btn btn-ghost" id="t-cancel">Cancel</button>
          <button type="submit" class="btn btn-primary">Create team</button>
        </div>
      </form>
    </div>`, 'New team');
  const form = overlay.querySelector<HTMLFormElement>('#team-form')!;
  overlay.querySelector('#t-cancel')!.addEventListener('click', () => overlay.close());
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      const name = overlay.querySelector<HTMLInputElement>('#t-name')!.value.trim();
      const desc = overlay.querySelector<HTMLInputElement>('#t-desc')!.value.trim();
      const team = await currentClient().createTeam(name, desc);
      overlay.close();
      navigate(`/teams/${encodeURIComponent(team.id)}`);
    } catch (err) {
      overlay.querySelector('#t-error')!.textContent = apiErr(err);
    }
  });
}

async function viewTeamDetail(container: HTMLElement, id: string): Promise<void> {
  const client = currentClient();
  const [team, notes] = await Promise.all([client.getTeam(id), client.listNotes({ teamId: id })]);
  const iAmOwner = team.owner_id === me!.id;
  const canManage = iAmOwner || team.members.some((m) => m.id === me!.id && m.role === 'admin');

  container.innerHTML = `
    <div class="back"><a href="/teams">← All teams</a></div>
    <div class="page-head">
      <div>
        <h1>${esc(team.name)}</h1>
        <p class="muted">${esc(team.description || 'No description')} · ${team.member_count} members</p>
      </div>
      ${iAmOwner ? '<button type="button" id="delete-team" class="btn btn-danger">Delete team</button>' : ''}
    </div>
    <div class="two-col">
      <section class="panel">
        <h3>Members</h3>
        <ul class="member-list">
          ${team.members
            .map(
              (m) => `
            <li>
              <span class="member-name">${esc(m.full_name)}</span>
              <span class="member-email muted">${esc(m.email)}</span>
              <span class="badge ${m.role === 'member' ? 'badge-member' : 'badge-owner'}">${m.role}</span>
              ${
                iAmOwner && m.role !== 'owner'
                  ? `<button type="button" class="btn btn-ghost btn-role" data-member="${m.id}" data-role="${m.role === 'admin' ? 'member' : 'admin'}">${m.role === 'admin' ? 'Make member' : 'Make admin'}</button>`
                  : ''
              }
              ${
                canManage && m.role !== 'owner'
                  ? `<button type="button" class="btn btn-ghost btn-remove" data-member="${m.id}">Remove</button>`
                  : ''
              }
            </li>`,
            )
            .join('')}
        </ul>
        ${
          canManage
            ? `
        <div class="add-member">
          <input id="member-email" type="email" placeholder="teammate@example.com" />
          <button id="add-member" class="btn btn-primary">Add member</button>
        </div>`
            : ''
        }
      </section>
      <section class="panel">
        <div class="team-notes-heading row-gap">
          <h3>Team notes</h3>
          <a class="btn btn-ghost btn-sm" href="${esc(notesUrl({ teamIds: [team.id] }))}">View team notes ${icon('arrow')}</a>
          <button id="team-new-note" class="btn btn-ghost btn-sm">+ New</button>
        </div>
        <div class="card-list">
          ${
            notes.length
              ? notes
                  .map(
                    (n) => `
            <a class="card note-card" href="/notes/${encodeURIComponent(n.id)}">
              <div class="card-top"><span class="card-title">${esc(n.title)}</span></div>
              <div class="card-meta">Updated ${timeAgo(n.updated_at)}</div>
            </a>`,
                  )
                  .join('')
              : '<div class="empty">No team notes yet.</div>'
          }
        </div>
      </section>
    </div>`;

  const deleteBtn = container.querySelector<HTMLButtonElement>('#delete-team');
  deleteBtn?.addEventListener('click', async () => {
    if (!window.confirm(`Delete "${team.name}"? Everyone will lose access to the team and its notes. Stored revisions are not permanently erased.`)) return;
    deleteBtn.disabled = true;
    try {
      await client.deleteTeam(id);
      toast('Team deleted.', 'ok');
      navigate('/teams');
    } catch (e) {
      toast(apiErr(e));
      deleteBtn.disabled = false;
    }
  });

  container.querySelectorAll<HTMLButtonElement>('.btn-role').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const role = btn.dataset.role === 'admin' ? 'admin' : 'member';
      btn.disabled = true;
      try {
        await client.updateMemberRole(id, btn.dataset.member!, role);
        toast(role === 'admin' ? 'Admin appointed.' : 'Admin role removed.', 'ok');
        void render();
      } catch (e) {
        toast(apiErr(e));
        btn.disabled = false;
      }
    });
  });

  container.querySelectorAll<HTMLButtonElement>('.btn-remove').forEach((btn) => {
    btn.addEventListener('click', async () => {
      if (!window.confirm('Remove this member from the team?')) return;
      try {
        await client.removeMember(id, btn.dataset.member!);
        toast('Member removed.', 'ok');
        void render();
      } catch (e) {
        toast(apiErr(e));
      }
    });
  });

  const addBtn = container.querySelector<HTMLButtonElement>('#add-member');
  if (addBtn) {
    addBtn.addEventListener('click', async () => {
      const email = container.querySelector<HTMLInputElement>('#member-email')!.value.trim();
      if (!email) return;
      try {
        await client.addMember(id, email);
        toast('Member added.', 'ok');
        void render();
      } catch (e) {
        toast(apiErr(e));
      }
    });
  }

  container.querySelector('#team-new-note')!.addEventListener('click', () => {
    openNewNote(container, [team], undefined, team.id);
  });
}

// ---------------------------------------------------------------------------
// Demo scenario (modal + progress)
// ---------------------------------------------------------------------------

async function openDemo(): Promise<void> {
  const overlay = showDialog(`
    <div class="modal modal-wide">
      <p class="eyebrow">Guided demo</p>
      <h3>Follow a note through its history</h3>
      <p class="muted">
        Two demo users (Ada &amp; Grace) create a team and a shared note, edit it
        back and forth, and delete a second note. You can inspect the revisions
        of both notes when the demo finishes.
      </p>
      <ol id="demo-steps" class="demo-steps"></ol>
      <div id="demo-error" class="form-error"></div>
      <div class="modal-actions">
        <button id="demo-close" class="btn btn-ghost" disabled>Close</button>
        <button id="demo-deleted" class="btn btn-ghost" hidden>Deleted note</button>
        <button id="demo-history" class="btn btn-primary" hidden>Open history ${icon('arrow')}</button>
      </div>
    </div>`, 'Guided demo');
  const stepsEl = overlay.querySelector<HTMLElement>('#demo-steps')!;
  const closeBtn = overlay.querySelector<HTMLButtonElement>('#demo-close')!;
  overlay.addEventListener('cancel', (event) => {
    if (closeBtn.disabled) event.preventDefault();
  });
  closeBtn.addEventListener('click', () => overlay.close());

  try {
    const result = await runDemo((p) => {
      // Rebuild the list on each progress update (cheap: ~10 rows).
      stepsEl.innerHTML = Array.from({ length: p.total }, (_, i) => {
        const state = i < p.step - 1 ? 'done' : i === p.step - 1 ? 'current' : 'pending';
        const label = i < p.step - 1 || i === p.step - 1 ? demoLabel(i) : '…';
        return `<li class="demo-step ${state}">${state === 'done' ? '✓' : state === 'current' ? '●' : '○'} ${label}</li>`;
      }).join('');
    });

    stepsEl.innerHTML = Array.from({ length: 10 }, (_, i) => `<li class="demo-step done">✓ ${demoLabel(i)}</li>`).join('');
    for (const [selector, id] of [['#demo-history', result.noteId], ['#demo-deleted', result.deletedNoteId]]) {
      const button = overlay.querySelector<HTMLButtonElement>(selector)!;
      button.hidden = false;
      button.addEventListener('click', () => {
        overlay.close();
        navigate(`/notes/${encodeURIComponent(id)}`);
      });
    }
    overlay.querySelector<HTMLButtonElement>('#demo-history')!.focus();
  } catch (e) {
    overlay.querySelector<HTMLDivElement>('#demo-error')!.textContent = apiErr(e);
  } finally {
    closeBtn.disabled = false;
  }
}

function demoLabel(i: number): string {
  const labels = [
    'Sign Ada in',
    'Sign Grace in',
    'Create the “Demo Crew” team',
    'Add Grace and you to the team',
    'Ada writes the shared note “Sprint plan”',
    'Ada edits the note (revision 2)',
    'Grace edits the note from her account (revision 3)',
    'Ada writes a second team note, Grace edits it',
    'Ada deletes that second note — a tombstone, not a wipe',
    'Done — the audit trail is ready',
  ];
  return labels[i] ?? '';
}

// ---------------------------------------------------------------------------
// Boot
// ---------------------------------------------------------------------------

const workspacePath = /^\/(notes|teams)(\/[^/]+)?\/?$/;
const legacyPath = window.location.hash.slice(1);
if (window.location.pathname === '/') {
  window.history.replaceState(null, '', workspacePath.test(legacyPath.split('?')[0]) ? legacyPath : '/notes');
}

root().addEventListener('click', (event) => {
  const options = root().querySelector<HTMLDetailsElement>('.library-options[open]');
  if (options && !options.contains(event.target as Node)) options.open = false;
  if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  const link = (event.target as Element).closest<HTMLAnchorElement>('a[href]');
  if (!link || link.target || link.hasAttribute('download')) return;
  const url = new URL(link.href);
  if (url.origin !== window.location.origin || !workspacePath.test(url.pathname)) return;
  event.preventDefault();
  navigate(url.pathname + url.search);
});
window.addEventListener('popstate', () => void render());
window.addEventListener('beforeunload', (event) => {
  if (documentDraft?.pending()) {
    event.preventDefault();
    event.returnValue = true;
  }
});
void render();
