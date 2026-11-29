import { expect, test } from 'bun:test';
import { renderNoteMarkdownHtml } from '../src/note-markdown';

test('renders headings, list formatting, tables and ordinary code fences', () => {
  const html = renderNoteMarkdownHtml('# Project\n\n- **Owner**: Jo\n\n| Milestone | Date |\n| --- | --- |\n| Launch | Friday |\n\n```ts\nconst ready = true;\n```');
  expect(html).toContain('<h1>Project</h1>');
  expect(html).toContain('<li><strong>Owner</strong>: Jo</li>');
  expect(html).toContain('<table>');
  expect(html).toContain('<code class="language-ts">');
});

test('keeps Mermaid source escaped and uses inert placeholders for external images', () => {
  const html = renderNoteMarkdownHtml('```mermaid\nflowchart LR\n  A["a < b"] --> B\n```\n\n![Launch photo](https://example.test/photo.png)\n\n![Inline](data:image/png;base64,AA)\n\n<b>Not HTML</b>');
  expect(html).toContain('<figure class="note-diagram">');
  expect(html).toContain('a &lt; b');
  expect(html).toContain('Load image: Launch photo');
  expect(html).toContain('data-src="https://example.test/photo.png"');
  expect(html).toContain('Image unavailable');
  expect(html).not.toContain('<img');
  expect(html).not.toContain('<b>');
});

test('renders escaped image captions under private and linked images, separate from alt text', () => {
  const ref = 'note-image:aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa/bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb';
  const html = renderNoteMarkdownHtml(`![Alt text](${ref} "Caption <plain>")\n\n![Link](https://example.test/photo.png "Linked caption")`);
  expect(html).toContain('data-alt="Alt text"');
  expect(html).toContain('Loading attached image…</span><span class="note-image-caption">Caption &lt;plain&gt;</span>');
  expect(html).toContain('Load image: Link</button></span><span class="note-image-caption">Linked caption</span>');
  expect(html).not.toContain('<img');
});
