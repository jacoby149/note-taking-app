import MarkdownIt from 'markdown-it';

const markdown = new MarkdownIt({ html: false, breaks: true });
const escape = markdown.utils.escapeHtml;
const fence = markdown.renderer.rules.fence!;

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
  const src = noteImageUrl(String(token.attrGet('src') ?? ''));
  if (src) return `<span class="note-image" data-src="${escape(src)}" data-alt="${escape(alt)}"><button class="btn btn-ghost btn-sm" type="button">Load image${alt ? `: ${escape(alt)}` : ''}</button></span>`;
  return `<span class="muted">${alt ? `${escape(alt)} · ` : ''}Image unavailable: use an HTTP or HTTPS URL.</span>`;
};

export const renderNoteMarkdownHtml = (text: string): string => markdown.render(text);

export function renderNoteMarkdown(container: HTMLElement, text: string): void {
  if (!text.trim()) {
    container.textContent = 'This note has no content.';
    return;
  }
  container.innerHTML = renderNoteMarkdownHtml(text);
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
