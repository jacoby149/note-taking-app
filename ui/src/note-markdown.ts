import MarkdownIt from 'markdown-it';
import type { ApiClient } from './api';

const markdown = new MarkdownIt({ html: false, breaks: true });
const escape = markdown.utils.escapeHtml;
const fence = markdown.renderer.rules.fence!;
const uuid = '[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}';
const attachment = new RegExp(`^note-image:(${uuid})/(${uuid})$`);

export type NoteImageAccess = { noteId: string; client: ApiClient };

export function noteAttachment(src: string): { noteId: string; imageId: string } | undefined {
  const match = attachment.exec(src);
  if (match) return { noteId: match[1], imageId: match[2] };
}

export function loadNoteAttachment(
  placeholder: HTMLElement, noteId: string, imageId: string, alt: string, access?: NoteImageAccess,
): void {
  if (!access || noteId !== access.noteId) {
    placeholder.textContent = 'This image belongs to a different note.';
    return;
  }
  void access.client.readNoteImage(noteId, imageId).then((blob) => {
    if (!placeholder.isConnected) return;
    const url = URL.createObjectURL(blob);
    const img = new Image();
    img.alt = alt;
    img.decoding = 'async';
    img.onload = () => {
      URL.revokeObjectURL(url);
      placeholder.replaceChildren(img);
    };
    img.onerror = () => {
      URL.revokeObjectURL(url);
      placeholder.textContent = 'Couldn’t display this attached image.';
    };
    img.src = url;
  }, () => { placeholder.textContent = 'Couldn’t load this attached image.'; });
}

export function noteImageUrl(src: string): string | undefined {
  try {
    const url = new URL(src);
    if (['https:', 'http:'].includes(url.protocol) && !url.username && !url.password) return url.href;
  } catch { /* not an absolute URL */ }
}

export function enableNoteImage(placeholder: HTMLElement, button: HTMLButtonElement, src: string, alt: string): void {
  button.addEventListener('click', () => {
    const url = noteImageUrl(src);
    if (!url) return;
    const img = new Image();
    button.disabled = true;
    img.alt = alt;
    img.referrerPolicy = 'no-referrer';
    img.decoding = 'async';
    img.onload = () => placeholder.replaceChildren(img);
    img.onerror = () => {
      button.disabled = false;
      button.textContent = 'Image didn’t load. Try again';
    };
    img.src = url;
  });
}

markdown.renderer.rules.fence = (tokens, index, options, env, renderer) => {
  const token = tokens[index];
  if (token.info.trim() !== 'mermaid') return fence(tokens, index, options, env, renderer);
  return `<figure class="note-diagram">
    <div class="diagram-output" role="status">Rendering diagram…</div>
    <details><summary>Diagram source</summary><pre><code>${escape(token.content)}</code></pre></details>
  </figure>\n`;
};

markdown.renderer.rules.image = (tokens, index, options, env, renderer) => {
  const token = tokens[index];
  const alt = renderer.renderInlineAsText(token.children ?? [], options, env);
  const raw = String(token.attrGet('src') ?? '');
  const title = String(token.attrGet('title') ?? '').trim();
  const caption = title ? `<span class="note-image-caption">${escape(title)}</span>` : '';
  const frame = (image: string) => `<span class="note-image-frame">${image}${caption}</span>`;
  const attached = noteAttachment(raw);
  if (attached) return frame(`<span class="note-attachment" data-note-id="${attached.noteId}" data-image-id="${attached.imageId}" data-alt="${escape(alt)}">Loading attached image…</span>`);
  const src = noteImageUrl(raw);
  if (src) return frame(`<span class="note-image" data-src="${escape(src)}" data-alt="${escape(alt)}"><button class="btn btn-ghost btn-sm" type="button">Load image${alt ? `: ${escape(alt)}` : ''}</button></span>`);
  return `<span class="muted">${alt ? `${escape(alt)} · ` : ''}Image unavailable: use an HTTP or HTTPS URL.</span>`;
};

export const renderNoteMarkdownHtml = (text: string): string => markdown.render(text);

export function renderNoteMarkdown(container: HTMLElement, text: string, access?: NoteImageAccess): void {
  if (!text.trim()) {
    container.textContent = 'This note has no content.';
    return;
  }
  container.innerHTML = renderNoteMarkdownHtml(text);
  container.querySelectorAll<HTMLElement>('.note-attachment').forEach((placeholder) => {
    loadNoteAttachment(placeholder, placeholder.dataset.noteId!, placeholder.dataset.imageId!, placeholder.dataset.alt ?? '', access);
  });
  container.querySelectorAll<HTMLElement>('.note-image').forEach((placeholder) => {
    const button = placeholder.querySelector<HTMLButtonElement>('button')!;
    enableNoteImage(placeholder, button, placeholder.dataset.src!, placeholder.dataset.alt ?? '');
  });

  const diagrams = [...container.querySelectorAll<HTMLElement>('.note-diagram')];
  if (!diagrams.length) return;
  void import('./note-mermaid').then(({ renderNoteDiagrams }) => renderNoteDiagrams(diagrams), () => {
    diagrams.forEach((figure) => {
      figure.querySelector('.diagram-output')!.textContent = 'Couldn’t load the diagram renderer.';
      figure.querySelector('details')!.open = true;
    });
  });
}
