import MarkdownIt from 'markdown-it';
import type { ApiClient } from './api';

const markdown = new MarkdownIt({ html: false, breaks: true });
const escape = markdown.utils.escapeHtml;
const fence = markdown.renderer.rules.fence!;
const uuid = '[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}';
const attachment = new RegExp(`^note-image:(${uuid})/(${uuid})$`);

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
  const src = String(token.attrGet('src') ?? '');
  const attached = attachment.exec(src);
  if (attached) return `<span class="note-attachment" data-note-id="${attached[1]}" data-image-id="${attached[2]}" data-alt="${escape(alt)}">Loading attached image…</span>`;
  try {
    const url = new URL(String(src));
    if (!['https:', 'http:'].includes(url.protocol) || url.username || url.password) throw new Error('Unsupported image URL');
    return `<span class="note-image" data-src="${escape(url.href)}" data-alt="${escape(alt)}"><button class="btn btn-ghost btn-sm" type="button">Load image${alt ? `: ${escape(alt)}` : ''}</button></span>`;
  } catch {
    return `<span class="muted">${alt ? `${escape(alt)} · ` : ''}Image unavailable: use an HTTP or HTTPS URL.</span>`;
  }
};

export const renderNoteMarkdownHtml = (text: string): string => markdown.render(text);

export function renderNoteMarkdown(container: HTMLElement, text: string, access?: { noteId: string; client: ApiClient }): void {
  if (!text.trim()) {
    container.textContent = 'This note has no content.';
    return;
  }
  container.innerHTML = renderNoteMarkdownHtml(text);
  container.querySelectorAll<HTMLElement>('.note-attachment').forEach((placeholder) => {
    if (!access || placeholder.dataset.noteId !== access.noteId) {
      placeholder.textContent = 'This image belongs to a different note.';
      return;
    }
    void access.client.readNoteImage(access.noteId, placeholder.dataset.imageId!).then((blob) => {
      if (!placeholder.isConnected) return;
      const url = URL.createObjectURL(blob);
      const img = new Image();
      img.alt = placeholder.dataset.alt ?? '';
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
  });
  container.querySelectorAll<HTMLElement>('.note-image').forEach((placeholder) => {
    const button = placeholder.querySelector<HTMLButtonElement>('button')!;
    button.addEventListener('click', () => {
      const img = new Image();
      button.disabled = true;
      img.alt = placeholder.dataset.alt ?? '';
      img.referrerPolicy = 'no-referrer';
      img.decoding = 'async';
      img.onload = () => placeholder.replaceChildren(img);
      img.onerror = () => {
        button.disabled = false;
        button.textContent = 'Image didn’t load. Try again';
      };
      img.src = placeholder.dataset.src!;
    });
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
