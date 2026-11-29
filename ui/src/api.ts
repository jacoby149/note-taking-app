/**
 * Typed API client for the Nothing Notes backend.
 *
 * All paths are relative (`/api/v1/...`): in Docker, nginx proxies them to the
 * FastAPI service, and in dev the Vite proxy does — so the browser only ever
 * talks to one origin and no CORS is involved.
 */

// ---------------------------------------------------------------------------
// Types (mirror the backend's Pydantic `schemas/`)
// ---------------------------------------------------------------------------

export interface User {
  id: string;
  email: string;
  full_name: string;
  created_at: string;
}

export interface RegisterResponse extends User {
  access_token: string;
  token_type: string;
}

export interface Token {
  access_token: string;
  token_type: string;
}

export interface Team {
  id: string;
  name: string;
  description: string;
  owner_id: string;
  created_at: string;
  member_count: number;
}

export type MemberRole = 'owner' | 'admin' | 'member';

export interface Member {
  id: string;
  email: string;
  full_name: string;
  role: MemberRole;
}

export interface TeamDetail extends Team {
  members: Member[];
}

export interface Note {
  id: string;
  title: string;
  content: string;
  team_id: string | null;
  created_by: string;
  created_at: string;
  updated_at: string;
}

export type NoteEvent = 'created' | 'updated' | 'deleted';

export interface NoteRevision {
  id: string;
  revision: number;
  event: NoteEvent;
  title: string;
  content: string;
  team_id: string | null;
  created_by: string;
  created_at: string;
  occurred_at: string;
  created_by_name: string | null;
  actor_id: string | null;
  actor_name: string | null;
  base_revision: number | null;
  merge_revision: number | null;
}

// ---------------------------------------------------------------------------
// Client
// ---------------------------------------------------------------------------

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly detail: string,
  ) {
    super(detail);
    this.name = 'ApiError';
  }
}

export interface ListNotesParams {
  teamId?: string | null;
  q?: string | null;
}

export class ApiClient {
  constructor(private readonly token: string) {}

  private get authorization() { return { Authorization: `Bearer ${this.token}` }; }

  private async request<T>(method: string, path: string, body?: unknown): Promise<T> {
    const res = await fetch(`/api/v1${path}`, {
      method,
      headers: {
        ...this.authorization,
        ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}),
      },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
    await this.checkResponse(res);
    if (res.status === 204) return undefined as T;
    return (await res.json()) as T;
  }

  private async checkResponse(res: Response): Promise<void> {
    if (!res.ok) {
      let detail = res.statusText;
      try {
        const data = await res.json();
        if (typeof data.detail === 'string') detail = data.detail;
        else if (Array.isArray(data.detail)) {
          detail = data.detail
            .map((d: { msg?: string }) => d.msg ?? JSON.stringify(d))
            .join('; ');
        }
      } catch {
        /* non-JSON error body */
      }
      throw new ApiError(res.status, detail);
    }
  }

  // --- auth -------------------------------------------------------------
  async register(email: string, password: string, fullName: string) {
    return this.request<RegisterResponse>('POST', '/auth/register', {
      email,
      password,
      full_name: fullName,
    });
  }

  async login(email: string, password: string) {
    return this.request<Token>('POST', '/auth/login', { email, password });
  }

  async me() {
    return this.request<User>('GET', '/auth/me');
  }

  // --- teams ------------------------------------------------------------
  async createTeam(name: string, description: string) {
    return this.request<Team>('POST', '/teams', { name, description });
  }

  async listTeams() {
    return this.request<Team[]>('GET', '/teams');
  }

  async getTeam(id: string) {
    return this.request<TeamDetail>('GET', `/teams/${id}`);
  }

  async deleteTeam(id: string) {
    return this.request<void>('DELETE', `/teams/${id}`);
  }

  async addMember(teamId: string, email: string) {
    return this.request<Member>('POST', `/teams/${teamId}/members`, { email });
  }

  async removeMember(teamId: string, userId: string) {
    return this.request<void>('DELETE', `/teams/${teamId}/members/${userId}`);
  }

  async updateMemberRole(teamId: string, userId: string, role: Exclude<MemberRole, 'owner'>) {
    return this.request<void>('PATCH', `/teams/${teamId}/members/${userId}`, { role });
  }

  // --- notes ------------------------------------------------------------
  async createNote(title: string, content: string, teamId?: string | null) {
    return this.request<Note>('POST', '/notes', {
      title,
      content,
      team_id: teamId ?? null,
    });
  }

  async listNotes(params: ListNotesParams = {}) {
    const qs = new URLSearchParams();
    if (params.teamId) qs.set('team_id', params.teamId);
    if (params.q) qs.set('q', params.q);
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return this.request<Note[]>('GET', `/notes${suffix}`);
  }

  async getNote(id: string) {
    return this.request<Note>('GET', `/notes/${id}`);
  }

  async updateNote(id: string, patch: { title?: string; content?: string; base_revision?: number; merge_revision?: number }) {
    return this.request<Note>('PUT', `/notes/${id}`, patch);
  }

  async deleteNote(id: string) {
    return this.request<void>('DELETE', `/notes/${id}`);
  }

  async noteHistory(id: string) {
    return this.request<NoteRevision[]>('GET', `/notes/${id}/history`);
  }

  async uploadNoteImage(noteId: string, file: File) {
    const res = await fetch(`/api/v1/notes/${encodeURIComponent(noteId)}/images`, {
      method: 'POST', body: file, headers: this.authorization, redirect: 'error',
    });
    await this.checkResponse(res);
    return (await res.json()) as { image_id: string; reference: string };
  }

  async readNoteImage(noteId: string, imageId: string): Promise<Blob> {
    const path = `/notes/${encodeURIComponent(noteId)}/images/${encodeURIComponent(imageId)}`;
    const { url } = await this.request<{ url: string }>('GET', `${path}/url`);
    const signed = new URL(url, window.location.origin);
    if (signed.origin !== window.location.origin || signed.pathname !== `/api/v1${path}/content`) {
      throw new Error('Invalid image URL');
    }
    const res = await fetch(signed, { headers: this.authorization, cache: 'no-store', redirect: 'error' });
    await this.checkResponse(res);
    return res.blob();
  }
}

/** Convenience factory used by the demo scenario (one client per user). */
export function makeClient(token: string): ApiClient {
  return new ApiClient(token);
}

// ---------------------------------------------------------------------------
// Session (the logged-in user's client)
// ---------------------------------------------------------------------------

const TOKEN_KEY = 'pos_notes_token';

export function loadToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function saveToken(token: string): void {
  localStorage.setItem(TOKEN_KEY, token);
}

export function clearToken(): void {
  localStorage.removeItem(TOKEN_KEY);
}

export function currentClient(): ApiClient {
  const token = loadToken();
  if (!token) throw new Error('not authenticated');
  return new ApiClient(token);
}
