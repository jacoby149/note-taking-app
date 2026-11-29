/**
 * The demo scenario: one click seeds a small story across two backend users,
 * then lands on the audit trail that only the append-only store can show.
 *
 *   Ada + Grace (demo users)  →  "Demo Crew" team  →  a shared note they
 *   edit back and forth  →  a second note that gets deleted  →  you watch
 *   every revision, including the tombstone.
 *
 * Safe to re-run: users are logged in instead of re-registered on conflict,
 * the team is reused when it already exists, and each run creates fresh notes.
 */

import { ApiClient, ApiError, makeClient, loadToken, currentClient } from './api';

const DEMO_PASSWORD = 'password123';
const ADA = 'ada@demo.pos';
const GRACE = 'grace@demo.pos';
const TEAM_NAME = 'Demo Crew';

export interface DemoProgress {
  step: number;
  total: number;
  label: string;
}

export interface DemoResult {
  noteId: string;
  deletedNoteId: string;
}

async function getUserClient(email: string): Promise<ApiClient> {
  try {
    const anon = makeClient(loadToken() ?? 'anonymous');
    const reg = await anon.register(email, DEMO_PASSWORD, email.split('@')[0]);
    return makeClient(reg.access_token);
  } catch (e) {
    if (e instanceof ApiError && e.status === 409) {
      const anon = makeClient(loadToken() ?? 'anonymous');
      const login = await anon.login(email, DEMO_PASSWORD);
      return makeClient(login.access_token);
    }
    throw e;
  }
}

export async function runDemo(
  onProgress: (p: DemoProgress) => void,
): Promise<DemoResult> {
  const steps = [
    `Sign Ada in (${ADA})`,
    `Sign Grace in (${GRACE})`,
    `Create the "${TEAM_NAME}" team`,
    `Add Grace and you to the team`,
    'Ada writes the shared note "Sprint plan"',
    'Ada edits the note (revision 2)',
    'Grace edits the note from her account (revision 3)',
    'Ada writes a second team note, Grace edits it',
    'Ada deletes that second note — a tombstone, not a wipe',
    'Done — opening the audit trail',
  ];
  const total = steps.length;
  const report = async (i: number) => onProgress({ step: i + 1, total, label: steps[i] });

  report(0);
  const ada = await getUserClient(ADA);

  report(1);
  const grace = await getUserClient(GRACE);

  report(2);
  const me = currentClient();
  let teamId: string;
  try {
    const team = await ada.createTeam(TEAM_NAME, 'Created by the demo scenario');
    teamId = team.id;
  } catch (e) {
    if (e instanceof ApiError && e.status === 409) {
      const teams = await ada.listTeams();
      const existing = teams.find((t) => t.name === TEAM_NAME);
      if (!existing) throw new Error('Demo team exists but Ada cannot see it');
      teamId = existing.id;
    } else {
      throw e;
    }
  }

  report(3);
  for (const email of [GRACE]) {
    try {
      await ada.addMember(teamId, email);
    } catch (e) {
      if (!(e instanceof ApiError && e.status === 409)) throw e;
    }
  }
  const meUser = await me.me();
  try {
    await ada.addMember(teamId, meUser.email);
  } catch (e) {
    if (!(e instanceof ApiError && e.status === 409)) throw e;
  }

  report(4);
  const stamp = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  const note = await ada.createNote(
    `Sprint plan — ${stamp}`,
    'Draft: launch the notes app next week.',
    teamId,
  );

  report(5);
  await ada.updateNote(note.id, { content: 'Revised: launch moved to the week after — QA first.' });

  report(6);
  await grace.updateNote(note.id, {
    content: 'Final (Grace): launch after QA. Demo day is Friday. Do not move it again.',
  });

  report(7);
  const doomed = await ada.createNote(
    `Old release notes — ${stamp}`,
    'Release 0.1 notes (outdated).',
    teamId,
  );
  await grace.updateNote(doomed.id, { content: 'Release 0.1 notes — edited before deletion.' });

  report(8);
  await ada.deleteNote(doomed.id);

  report(9);
  return { noteId: note.id, deletedNoteId: doomed.id };
}
