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
  return new Date(iso).toLocaleString([], {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function timeAgo(iso: string): string {
  const seconds = Math.round((Date.now() - new Date(iso).getTime()) / 1000);
  if (seconds < 60) return 'just now';
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = Math.round(hours / 24);
  if (days < 7) return `${days} d ago`;
  return fmt(iso);
}

let toastTimer: number | undefined;
function toast(message: string, kind: 'error' | 'ok' = 'error'): void {
  const el = document.createElement('div');
  el.className = `toast toast-${kind}`;
  el.textContent = message;
  document.body.appendChild(el);
  window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => el.remove(), kind === 'error' ? 6000 : 3000);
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

function parseRoute(): Route {
  const hash = window.location.hash.replace(/^#/, '') || '/notes';
  const parts = hash.split('/').filter(Boolean);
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
        <img src="/logo.png" alt="Nothing Notes" class="auth-logo-img" />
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
          <label>Full name <span class="muted" id="name-hint">(new accounts)</span>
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
  const nameHint = app.querySelector<HTMLSpanElement>('#name-hint')!;
  const submitBtn = app.querySelector<HTMLButtonElement>('#auth-submit')!;

  const setMode = (m: 'login' | 'register') => {
    mode = m;
    app.querySelector('#tab-login')!.classList.toggle('active', m === 'login');
    app.querySelector('#tab-register')!.classList.toggle('active', m === 'register');
    nameInput.required = m === 'register';
    nameHint.style.display = m === 'register' ? '' : 'none';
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
      window.location.hash = '#/notes';
      await render();
    } catch (e) {
      errorEl.textContent = apiErr(e);
    }
  });
}

// ---------------------------------------------------------------------------
// Shell (header + view)
// ---------------------------------------------------------------------------

function renderShell(app: HTMLElement, route: Route): void {
  app.innerHTML = `
    <header class="topbar">
      <div class="topbar-inner">
        <div class="brand"><b>Nothing Notes</b></div>
        <nav class="tabs">
          <a href="#/notes" class="${route.name.startsWith('note') ? 'active' : ''}">Notes</a>
          <a href="#/teams" class="${route.name.startsWith('team') ? 'active' : ''}">Teams</a>
        </nav>
        <div class="topbar-right">
          <button id="demo-btn" class="btn btn-ghost">▶ Run the demo</button>
          <span class="user-chip" title="${esc(me!.email)}">${esc(me!.full_name)}</span>
          <button id="logout-btn" class="btn btn-ghost">Sign out</button>
        </div>
      </div>
    </header>
    <main id="view" class="view"></main>`;

  app.querySelector('#logout-btn')!.addEventListener('click', () => {
    clearToken();
    me = null;
    window.location.hash = '';
    render();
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
      <a class="btn btn-ghost" href="#/notes">← Back to notes</a>
    </div>`;
  }
}

// ---------------------------------------------------------------------------
// Notes list
// ---------------------------------------------------------------------------

async function viewNotes(container: HTMLElement): Promise<void> {
  const client = currentClient();
  const teams = await client.listTeams();
  const teamName = (id: string | null) =>
    id ? teams.find((t) => t.id === id)?.name ?? 'Unknown team' : null;

  container.innerHTML = `
    <div class="page-head">
      <div>
        <h2>Your notes</h2>
        <p class="muted">Personal notes plus notes from every team you belong to. Deleted notes are gone from this list — but not gone from the store.</p>
      </div>
      <button id="new-note" class="btn btn-primary">+ New note</button>
    </div>
    <div class="toolbar">
      <input id="search" type="search" placeholder="Search title or content…" />
      <select id="team-filter">
        <option value="">All notes</option>
        ${teams.map((t) => `<option value="${t.id}">${esc(t.name)}</option>`).join('')}
      </select>
    </div>
    <div id="note-list" class="card-list"></div>`;

  const listEl = container.querySelector('#note-list')!;

  const drawList = async (q: string, teamId: string) => {
    listEl.innerHTML = '<div class="loading">Loading…</div>';
    try {
      const rows = await currentClient().listNotes({ q: q || null, teamId: teamId || null });
      if (rows.length === 0) {
        listEl.innerHTML = `<div class="empty">No notes yet. Create one, or <a href="#" id="demo-from-empty">run the demo</a> to watch the backend do it.</div>`;
        container.querySelector('#demo-from-empty')!.addEventListener('click', (e) => {
          e.preventDefault();
          openDemo();
        });
        return;
      }
      listEl.innerHTML = rows
        .map(
          (n) => `
          <a class="card note-card" href="#/notes/${n.id}">
            <div class="card-top">
              <span class="card-title">${esc(n.title)}</span>
              ${n.team_id
                ? `<span class="badge badge-team">👥 ${esc(teamName(n.team_id) ?? '?')}</span>`
                : '<span class="badge badge-personal">🔒 Personal</span>'}
            </div>
            <div class="card-excerpt">${esc(n.content || '—')}</div>
            <div class="card-meta">Updated ${timeAgo(n.updated_at)} · created ${fmt(n.created_at)}</div>
          </a>`,
        )
        .join('');
    } catch (e) {
      listEl.innerHTML = `<div class="empty"><p class="error-text">${esc(apiErr(e))}</p></div>`;
    }
  };

  container.querySelector('#new-note')!.addEventListener('click', () => openNoteEditor(undefined, teams, () => drawList(
    container.querySelector<HTMLInputElement>('#search')!.value,
    container.querySelector<HTMLSelectElement>('#team-filter')!.value,
  )));

  let debounce: number | undefined;
  container.querySelector('#search')!.addEventListener('input', () => {
    window.clearTimeout(debounce);
    debounce = window.setTimeout(() => {
      void drawList(
        container.querySelector<HTMLInputElement>('#search')!.value,
        container.querySelector<HTMLSelectElement>('#team-filter')!.value,
      );
    }, 250);
  });
  container.querySelector('#team-filter')!.addEventListener('change', () => {
    void drawList(
      container.querySelector<HTMLInputElement>('#search')!.value,
      container.querySelector<HTMLSelectElement>('#team-filter')!.value,
    );
  });

  void drawList('', '');
}

// ---------------------------------------------------------------------------
// Note detail + revision history (the star of the show)
// ---------------------------------------------------------------------------

async function viewNoteDetail(container: HTMLElement, id: string): Promise<void> {
  const client = currentClient();
  const [history, teams] = await Promise.all([client.noteHistory(id), client.listTeams()]);
  const latest = history[history.length - 1];
  const deleted = latest.event === 'deleted';

  // Live view: fetch the current state, or fall back to the tombstone revision
  // for deleted notes (that's the "back-pedaling" experience).
  let note: Note;
  if (deleted) {
    note = {
      id,
      title: latest.title,
      content: latest.content,
      team_id: latest.team_id,
      created_by: latest.created_by,
      created_at: latest.created_at,
      updated_at: latest.occurred_at,
    };
  } else {
    note = await client.getNote(id);
  }
  const team = note.team_id ? teams.find((t) => t.id === note.team_id) : undefined;

  container.innerHTML = `
    <div class="back"><a href="#/notes">← All notes</a></div>
    <div class="page-head">
      <div>
        <h2>${esc(note.title)} ${deleted ? '<span class="ev-chip ev-deleted">Deleted</span>' : ''}</h2>
        <p class="muted">
          ${team ? `Shared with <b>${esc(team.name)}</b>` : '<b>Personal note</b>'}
          · created ${fmt(note.created_at)}
        </p>
      </div>
      ${
        deleted
          ? ''
          : `<div class="row-gap">
              <button id="edit-note" class="btn btn-ghost">Edit</button>
              <button id="delete-note" class="btn btn-danger">Delete</button>
            </div>`
      }
    </div>

    ${
      deleted
        ? `<section class="panel banner-deleted">
             <h3>🗑 This note was deleted — but nothing was lost</h3>
             <p>The delete appended a <b>“deleted”</b> revision instead of wiping the rows,
             so the note disappeared from live views while its entire life stays
             queryable. Below is every version it ever had.</p>
           </section>`
        : `<section class="panel">
             <h3>Current state <span class="muted">— revision ${latest.revision}</span></h3>
             <div class="note-body">${esc(note.content || '—')}</div>
           </section>`
    }

    <section class="panel">
      <h3>Revision history <span class="muted">— ${history.length} ${history.length === 1 ? 'event' : 'events'}, append-only, nothing ever lost</span></h3>
      <ol class="timeline" id="timeline"></ol>
    </section>`;

  const timeline = container.querySelector<HTMLElement>('#timeline')!;
  timeline.innerHTML = [...history].reverse().map((rev) => timelineItem(rev)).join('');

  const editBtn = container.querySelector('#edit-note');
  editBtn?.addEventListener('click', () =>
    openNoteEditor(note, teams, () => void render()),
  );
  const deleteBtn = container.querySelector('#delete-note');
  deleteBtn?.addEventListener('click', async () => {
    if (!window.confirm(`Delete "${note.title}"?\n\nIt disappears from live views, but its full history stays available (that's the append-only store doing its job).`)) return;
    try {
      await client.deleteNote(note.id);
      toast('Note deleted — a "deleted" revision was appended to its history.', 'ok');
      await render();
    } catch (e) {
      toast(apiErr(e));
    }
  });
}

function timelineItem(rev: NoteRevision): string {
  const eventClass = { created: 'ev-created', updated: 'ev-updated', deleted: 'ev-deleted' }[rev.event];
  const eventLabel = { created: 'Created', updated: 'Updated', deleted: 'Deleted' }[rev.event];
  return `
    <li class="tl-item ${rev.event === 'deleted' ? 'tl-deleted' : ''}">
      <div class="tl-rail">
        <span class="tl-dot ${eventClass}"></span>
        <span class="tl-line"></span>
      </div>
      <div class="tl-content">
        <div class="tl-head">
          <span class="ev-chip ${eventClass}">${eventLabel}</span>
          <span class="muted">Revision ${rev.revision}</span>
          <span class="muted tl-time">${fmt(rev.occurred_at)} · ${timeAgo(rev.occurred_at)}</span>
        </div>
        <div class="tl-title">${esc(rev.title)}</div>
        <div class="tl-body">${esc(rev.content || '—')}</div>
      </div>
    </li>`;
}

// ---------------------------------------------------------------------------
// Note editor (create / update)
// ---------------------------------------------------------------------------

function openNoteEditor(
  note: Note | undefined,
  teams: Team[],
  onDone: () => void,
): void {
  const overlay = document.createElement('div');
  overlay.className = 'modal-overlay';
  overlay.innerHTML = `
    <div class="modal">
      <h3>${note ? 'Edit note' : 'New note'}</h3>
      <form id="note-form">
        <label>Title
          <input id="n-title" type="text" required maxlength="255" value="${note ? esc(note.title) : ''}" />
        </label>
        <label>Team
          <select id="n-team" ${note ? 'disabled' : ''}>
            <option value="">Personal (only you can see it)</option>
            ${teams
              .map((t) => `<option value="${t.id}" ${note?.team_id === t.id ? 'selected' : ''}>${esc(t.name)}</option>`)
              .join('')}
          </select>
        </label>
        ${note ? '<p class="hint muted">The team is fixed when the note is created — moving it between contexts is a bigger decision.</p>' : ''}
        <label>Content
          <textarea id="n-content" rows="8">${note ? esc(note.content) : ''}</textarea>
        </label>
        <div id="n-error" class="form-error"></div>
        <div class="modal-actions">
          <button type="button" class="btn btn-ghost" id="n-cancel">Cancel</button>
          <button type="submit" class="btn btn-primary">${note ? 'Save revision' : 'Create note'}</button>
        </div>
      </form>
    </div>`;
  document.body.appendChild(overlay);

  const form = overlay.querySelector<HTMLFormElement>('#note-form')!;
  overlay.querySelector('#n-cancel')!.addEventListener('click', () => overlay.remove());
  overlay.addEventListener('click', (e) => {
    if (e.target === overlay) overlay.remove();
  });

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const title = overlay.querySelector<HTMLInputElement>('#n-title')!.value.trim();
    const content = overlay.querySelector<HTMLTextAreaElement>('#n-content')!.value;
    const teamId = overlay.querySelector<HTMLSelectElement>('#n-team')!.value || null;
    try {
      if (note) {
        await currentClient().updateNote(note.id, { title, content });
        toast('Saved — a new revision was appended to the history.', 'ok');
      } else {
        await currentClient().createNote(title, content, teamId);
        toast('Note created.', 'ok');
      }
      overlay.remove();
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
        <h2>Teams</h2>
        <p class="muted">Notes shared with a team are visible and editable by every member.</p>
      </div>
      <button id="new-team" class="btn btn-primary">+ New team</button>
    </div>
    <div class="card-list">
      ${
        teams.length
          ? teams
              .map(
                (t) => `
        <a class="card team-card" href="#/teams/${t.id}">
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
  const overlay = document.createElement('div');
  overlay.className = 'modal-overlay';
  overlay.innerHTML = `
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
    </div>`;
  document.body.appendChild(overlay);
  const form = overlay.querySelector<HTMLFormElement>('#team-form')!;
  overlay.querySelector('#t-cancel')!.addEventListener('click', () => overlay.remove());
  overlay.addEventListener('click', (e) => {
    if (e.target === overlay) overlay.remove();
  });
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      const name = overlay.querySelector<HTMLInputElement>('#t-name')!.value.trim();
      const desc = overlay.querySelector<HTMLInputElement>('#t-desc')!.value.trim();
      const team = await currentClient().createTeam(name, desc);
      overlay.remove();
      window.location.hash = `#/teams/${team.id}`;
      void render();
    } catch (err) {
      overlay.querySelector('#t-error')!.textContent = apiErr(err);
    }
  });
}

async function viewTeamDetail(container: HTMLElement, id: string): Promise<void> {
  const client = currentClient();
  const [team, notes] = await Promise.all([client.getTeam(id), client.listNotes({ teamId: id })]);
  const iAmOwner = team.owner_id === me!.id;

  container.innerHTML = `
    <div class="back"><a href="#/teams">← All teams</a></div>
    <div class="page-head">
      <div>
        <h2>${esc(team.name)}</h2>
        <p class="muted">${esc(team.description || 'No description')} · ${team.member_count} members</p>
      </div>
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
              <span class="badge ${m.role === 'owner' ? 'badge-owner' : 'badge-member'}">${m.role}</span>
              ${
                iAmOwner && m.role !== 'owner'
                  ? `<button class="btn btn-ghost btn-remove" data-member="${m.id}">Remove</button>`
                  : ''
              }
            </li>`,
            )
            .join('')}
        </ul>
        ${
          iAmOwner
            ? `
        <div class="add-member">
          <input id="member-email" type="email" placeholder="teammate@example.com" />
          <button id="add-member" class="btn btn-primary">Add member</button>
        </div>`
            : ''
        }
      </section>
      <section class="panel">
        <h3>Team notes <button id="team-new-note" class="btn btn-ghost btn-sm">+ New</button></h3>
        <div class="card-list">
          ${
            notes.length
              ? notes
                  .map(
                    (n) => `
            <a class="card note-card" href="#/notes/${n.id}">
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

  container.querySelectorAll<HTMLButtonElement>('.btn-remove').forEach((btn) => {
    btn.addEventListener('click', async () => {
      if (!window.confirm('Remove this member from the team?')) return;
      try {
        await client.removeMember(id, btn.dataset.member!);
        toast('Member removed (a "left" event was appended).', 'ok');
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
  const overlay = document.createElement('div');
  overlay.className = 'modal-overlay';
  overlay.innerHTML = `
    <div class="modal modal-wide">
      <h3>▶ Running the demo scenario</h3>
      <p class="muted">
        Two demo users (Ada &amp; Grace) create a team and a shared note, edit it
        back and forth, and delete a second note. Then you land on the
        <b>audit trail</b> — something only the append-only store can show.
      </p>
      <ol id="demo-steps" class="demo-steps"></ol>
      <div id="demo-error" class="form-error"></div>
      <div class="modal-actions">
        <button id="demo-close" class="btn btn-ghost" disabled>Close</button>
      </div>
    </div>`;
  document.body.appendChild(overlay);
  const stepsEl = overlay.querySelector<HTMLElement>('#demo-steps')!;

  try {
    const result = await runDemo((p) => {
      // Rebuild the list on each progress update (cheap: ~10 rows).
      stepsEl.innerHTML = Array.from({ length: p.total }, (_, i) => {
        const state = i < p.step - 1 ? 'done' : i === p.step - 1 ? 'current' : 'pending';
        const label = i < p.step - 1 || i === p.step - 1 ? demoLabel(i) : '…';
        return `<li class="demo-step ${state}">${state === 'done' ? '✓' : state === 'current' ? '●' : '○'} ${label}</li>`;
      }).join('');
    });

    // Final: mark everything done, then navigate.
    stepsEl.innerHTML = Array.from({ length: 10 }, (_, i) => `<li class="demo-step done">✓ ${demoLabel(i)}</li>`).join('');
    const closeBtn = overlay.querySelector<HTMLButtonElement>('#demo-close')!;
    closeBtn.disabled = false;
    closeBtn.addEventListener('click', () => {
      overlay.remove();
      window.location.hash = `#/notes/${result.noteId}`;
      void render();
    });
  } catch (e) {
    overlay.querySelector<HTMLDivElement>('#demo-error')!.textContent = apiErr(e);
    const closeBtn = overlay.querySelector<HTMLButtonElement>('#demo-close')!;
    closeBtn.disabled = false;
    closeBtn.textContent = 'Close';
    closeBtn.addEventListener('click', () => overlay.remove(), { once: true });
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

window.addEventListener('hashchange', () => void render());
void render();
