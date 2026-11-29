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
import { icon } from './icons';

// ---------------------------------------------------------------------------
// State & helpers
// ---------------------------------------------------------------------------

let me: User | null = null;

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

function notesUrl({ teamId = '', q = '', sort = 'recent' } = {}): string {
  const params = new URLSearchParams();
  if (teamId) params.set('team_id', teamId);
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
// Notes list
// ---------------------------------------------------------------------------

async function viewNotes(container: HTMLElement): Promise<void> {
  const params = new URLSearchParams(window.location.search);
  const initialTeamId = params.get('team_id') ?? '';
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
      <button id="new-note" class="btn btn-primary">${icon('plus')} New note</button>
    </div>
    <div class="toolbar">
      <div class="search-field">${icon('search')}<input id="search" type="search" aria-label="Search notes by keyword" placeholder="Search title or content…" /></div>
      <details class="library-options">
        <summary class="btn btn-ghost">${icon('sliders')} Filter &amp; sort</summary>
        <div class="library-options-panel">
          <label>Filter by team
            <select id="team-filter">
              <option value="">All notes</option>
              ${teams.map((t) => `<option value="${esc(t.id)}">${esc(t.name)}</option>`).join('')}
              ${initialTeamId && !teamRanks.has(initialTeamId) ? `<option value="${esc(initialTeamId)}">Unavailable team</option>` : ''}
            </select>
          </label>
          <label>Sort by
            <select id="note-sort">
              <option value="recent">Recently updated</option>
              <option value="team">Team (A–Z)</option>
            </select>
          </label>
        </div>
      </details>
    </div>
    <div class="list-heading">
      <div class="library-scope">
        <h2>Notes</h2>
        <button id="clear-team" type="button" class="badge badge-team" hidden>
          ${icon('teams')} <span></span> ${icon('close')}
        </button>
        <span id="active-sort" class="muted" hidden>Team A–Z</span>
      </div>
      <span id="note-count" class="badge" aria-live="polite"></span>
    </div>
    <div id="note-list" class="card-list note-list"></div>`;

  const listEl = container.querySelector('#note-list')!;
  const count = container.querySelector('#note-count')!;
  const search = container.querySelector<HTMLInputElement>('#search')!;
  const teamFilter = container.querySelector<HTMLSelectElement>('#team-filter')!;
  const sort = container.querySelector<HTMLSelectElement>('#note-sort')!;
  const options = container.querySelector<HTMLDetailsElement>('.library-options')!;
  const optionsButton = options.querySelector('summary')!;
  const clearTeam = container.querySelector<HTMLButtonElement>('#clear-team')!;
  const activeSort = container.querySelector<HTMLElement>('#active-sort')!;
  search.value = params.get('q') ?? '';
  teamFilter.value = initialTeamId;
  sort.value = params.get('sort') === 'team' ? 'team' : 'recent';
  let request = 0;
  let notes: Note[] = [];

  const updateSummary = () => {
    const team = teamFilter.selectedOptions[0].textContent;
    clearTeam.hidden = !teamFilter.value;
    clearTeam.querySelector('span')!.textContent = team;
    clearTeam.setAttribute('aria-label', `Clear team filter: ${team}`);
    activeSort.hidden = sort.value !== 'team';
  };
  updateSummary();

  const updateUrl = () => {
    window.history.replaceState(null, '', notesUrl({ teamId: teamFilter.value, q: search.value, sort: sort.value }));
  };

  const drawCards = () => {
    if (!notes.length) return;
    // Keep the API's newest-first order within each team and when switching back.
    const rows = sort.value === 'team'
      ? [...notes].sort((a, b) => teamRank(a.team_id) - teamRank(b.team_id))
      : notes;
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
    const teamId = teamFilter.value;
    const id = ++request;
    listEl.setAttribute('aria-busy', 'true');
    try {
      const rows = await client.listNotes({ q: q || null, teamId: teamId || null });
      if (id !== request || !listEl.isConnected) return;
      notes = rows;
      count.textContent = `${rows.length} ${rows.length === 1 ? 'note' : 'notes'}`;
      if (rows.length === 0) {
        listEl.innerHTML = q || teamId
          ? '<div class="empty"><strong>No matching notes</strong><p>Try a different search or team filter.</p></div>'
          : `<div class="empty">${icon('notes')}<strong>Start with a note</strong><p>Create a note of your own, or run the demo to see a shared note’s history.</p><button class="btn btn-ghost" id="demo-from-empty">${icon('play')} Run the demo</button></div>`;
        listEl.querySelector('#demo-from-empty')?.addEventListener('click', openDemo);
        return;
      }
      drawCards();
    } catch (e) {
      if (id === request) {
        notes = [];
        count.textContent = '';
        listEl.innerHTML = `<div class="empty"><p class="error-text">${esc(apiErr(e))}</p></div>`;
      }
    } finally {
      if (id === request) listEl.removeAttribute('aria-busy');
    }
  };

  container.querySelector('#new-note')!.addEventListener('click', () => openNoteEditor(undefined, teams, refreshList));
  search.addEventListener('input', () => {
    updateUrl();
    window.clearTimeout(debounce);
    debounce = window.setTimeout(refreshList, 250);
  });
  const applyTeamFilter = () => {
    updateSummary();
    updateUrl();
    void refreshList();
  };
  teamFilter.addEventListener('change', applyTeamFilter);
  clearTeam.addEventListener('click', () => {
    teamFilter.value = '';
    applyTeamFilter();
    optionsButton.focus();
  });
  options.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && options.open) {
      options.open = false;
      optionsButton.focus();
    }
  });
  sort.addEventListener('change', () => {
    updateSummary();
    updateUrl();
    drawCards();
  });

  await refreshList();
}

// ---------------------------------------------------------------------------
// Note detail + revision history (the star of the show)
// ---------------------------------------------------------------------------

async function viewNoteDetail(container: HTMLElement, id: string, reopenHistory?: boolean): Promise<void> {
  const client = currentClient();
  const [history, teams] = await Promise.all([client.noteHistory(id), client.listTeams()]);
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
          <div class="note-body" id="snapshot-body"></div>
        </article>
        <aside class="panel history-panel" id="note-history" aria-labelledby="history-heading" hidden>
          <div class="history-heading"><h2 id="history-heading" tabindex="-1">Revision history</h2><span class="badge">${history.length}</span></div>
          <ol class="timeline" id="timeline"></ol>
        </aside>
      </div>
    </div>`;

  const timeline = container.querySelector<HTMLElement>('#timeline')!;
  const revisions = [...history].reverse();
  timeline.innerHTML = revisions.map((rev, index) => timelineItem(rev, index === 0)).join('');
  const revisionButtons = [...timeline.querySelectorAll<HTMLButtonElement>('button')];
  const latestButton = container.querySelector<HTMLButtonElement>('#latest-revision')!;
  const snapshotTitle = container.querySelector<HTMLElement>('#snapshot-title')!;
  const historyPanel = container.querySelector<HTMLElement>('#note-history')!;
  const historyToggle = container.querySelector<HTMLButtonElement>('#toggle-history')!;
  const editBtn = container.querySelector<HTMLButtonElement>('#edit-note');
  const more = container.querySelector<HTMLDetailsElement>('#note-more');
  const stacked = window.matchMedia('(max-width: 1080px)');
  let selected = 0;
  function setHistoryOpen(open: boolean): void {
    historyPanel.hidden = !open;
    historyToggle.setAttribute('aria-expanded', String(open));
  }

  function selectRevision(index: number): void {
    selected = index;
    const rev = revisions[index];
    revisionButtons.forEach((button, i) => button.setAttribute('aria-pressed', String(i === index)));
    container.querySelector('#snapshot-label')!.textContent = [
      `Revision ${rev.revision}${index ? '' : ' (latest)'}`,
      revisionCredit(rev),
      revisionBase(rev),
    ].filter(Boolean).join(' · ');
    snapshotTitle.textContent = rev.title;
    container.querySelector('#snapshot-body')!.textContent = rev.content || 'This note has no content.';
    latestButton.hidden = index === 0;
    if (editBtn) editBtn.innerHTML = `${icon('edit')} ${index ? 'Edit this revision' : 'Edit'}`;
    if (more) {
      more.open = false;
      more.hidden = index !== 0;
    }
  }
  historyToggle.addEventListener('click', () => {
    const opening = historyPanel.hidden;
    setHistoryOpen(opening);
    if (opening && stacked.matches) historyPanel.querySelector<HTMLElement>('h2')!.focus();
  });
  revisionButtons.forEach((button, index) => button.addEventListener('click', () => {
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
    const wasHistoryOpen = !historyPanel.hidden;
    const refresh = () => void viewNoteDetail(container, id, wasHistoryOpen).catch((e) => toast(apiErr(e)));
    openNoteEditor(revisions[selected], teams, refresh, selected !== 0);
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
        <span class="tl-head"><strong>Revision ${rev.revision}</strong>${latest ? '<span class="badge">Latest</span>' : ''}</span>
        <span class="tl-credit">${esc(revisionCredit(rev))}</span>
        ${base ? `<span class="tl-time">${base}</span>` : ''}
        <span class="tl-time">${fmt(rev.occurred_at)}</span>
      </button>
    </li>`;
}

// ---------------------------------------------------------------------------
// Note editor (create / update)
// ---------------------------------------------------------------------------

function openNoteEditor(
  note: NoteRevision | undefined,
  teams: Team[],
  onDone: () => void,
  historical = false,
): void {
  const heading = note ? `Edit from revision ${note.revision}` : 'New note';
  const overlay = showDialog(`
    <div class="modal">
      <h3>${heading}</h3>
      ${historical ? '<p class="hint">Saving makes this the latest version. The intervening revisions stay in History.</p>' : ''}
      <form id="note-form">
        <label>Title
          <input id="n-title" type="text" required maxlength="255" value="${note ? esc(note.title) : ''}" />
        </label>
        ${note ? '' : `<label>Team
          <select id="n-team">
            <option value="">Personal (only you can see it)</option>
            ${teams
              .map((t) => `<option value="${t.id}">${esc(t.name)}</option>`)
              .join('')}
          </select>
        </label>`}
        <label>Content
          <textarea id="n-content" rows="8">${note ? esc(note.content) : ''}</textarea>
        </label>
        <div id="n-error" class="form-error"></div>
        <div class="modal-actions">
          <button type="button" class="btn btn-ghost" id="n-cancel">Cancel</button>
          <button type="submit" class="btn btn-primary">${note ? 'Save revision' : 'Create note'}</button>
        </div>
      </form>
    </div>`, heading);

  const form = overlay.querySelector<HTMLFormElement>('#note-form')!;
  overlay.querySelector('#n-cancel')!.addEventListener('click', () => overlay.close());

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const title = overlay.querySelector<HTMLInputElement>('#n-title')!.value.trim();
    const content = overlay.querySelector<HTMLTextAreaElement>('#n-content')!.value;
    const teamId = overlay.querySelector<HTMLSelectElement>('#n-team')?.value || null;
    try {
      if (note) {
        await currentClient().updateNote(note.id, { title, content, base_revision: note.revision });
        toast('Note saved', 'ok');
      } else {
        await currentClient().createNote(title, content, teamId);
        toast('Note created.', 'ok');
      }
      overlay.close();
      onDone();
    } catch (err) {
      overlay.querySelector('#n-error')!.textContent = apiErr(err);
    }
  });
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
          <a class="btn btn-ghost btn-sm" href="${esc(notesUrl({ teamId: team.id }))}">View team notes ${icon('arrow')}</a>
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
    openNoteEditor(undefined, [team], () => void render());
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
void render();
