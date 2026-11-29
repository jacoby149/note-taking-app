import { expect, test } from 'bun:test';
import { getSchema } from '@tiptap/core';
import { MarkdownManager } from '@tiptap/markdown';
import { noteEditorExtensions, noteEditorMarkdownOptions } from '../src/rich-note-editor';

const extensions = noteEditorExtensions();
const schema = getSchema(extensions);
const markdown = new MarkdownManager({ extensions, markedOptions: noteEditorMarkdownOptions });

test('rich editor round-trips formatting, inline images, tables and Mermaid', () => {
  const text = '## Plan\n\n**Bold** and *italic*.\n\n![Diagram](https://example.test/diagram.png)\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n\n```mermaid\nflowchart LR\n  A --> B\n```';
  const parsed = schema.nodeFromJSON(markdown.parse(text));
  parsed.check();
  expect(parsed.child(1).child(0).marks[0].type.name).toBe('bold');
  expect(parsed.child(2).firstChild?.type.name).toBe('image');
  expect(parsed.child(3).type.name).toBe('table');
  expect(parsed.child(4).attrs.language).toBe('mermaid');
  const roundTrip = schema.nodeFromJSON(markdown.parse(markdown.serialize(parsed.toJSON())));
  expect(roundTrip.eq(parsed)).toBe(true);
});

test('rich editor treats raw HTML as literal text and preserves longer code fences', () => {
  const html = '<img src="https://example.test/pixel.png">';
  const text = `${html}\n\n\`\`\`\`text\n\`\`\`\n\`\`\`\``;
  const parsed = schema.nodeFromJSON(markdown.parse(text));
  parsed.check();
  expect(parsed.firstChild?.firstChild?.text).toBe(html);
  expect(parsed.firstChild?.firstChild?.marks).toHaveLength(0);
  expect(parsed.child(1).textContent).toBe('```');
  expect(schema.nodeFromJSON(markdown.parse(markdown.serialize(parsed.toJSON()))).eq(parsed)).toBe(true);
});

test('rich editor preserves private image references as Markdown image destinations', () => {
  const reference = 'note-image:aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa/bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb';
  const parsed = schema.nodeFromJSON(markdown.parse(`![Team photo](${reference})`));
  parsed.check();
  expect(parsed.firstChild?.firstChild?.attrs.src).toBe(reference);
  expect(schema.nodeFromJSON(markdown.parse(markdown.serialize(parsed.toJSON()))).eq(parsed)).toBe(true);
});

test('multiple attached images round-trip at an inline insertion point', () => {
  const ref = 'note-image:aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa/bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb';
  const parsed = schema.nodeFromJSON(markdown.parse(`Before ![Screenshot](${ref})![Diagram](${ref}) after`));
  parsed.check();
  expect(parsed.firstChild?.content.content.map((node) => node.type.name)).toEqual(['text', 'image', 'image', 'text']);
  expect(schema.nodeFromJSON(markdown.parse(markdown.serialize(parsed.toJSON()))).eq(parsed)).toBe(true);
});

test('the image caption and alt text survive Markdown serialization independently', () => {
  const ref = 'note-image:aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa/bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb';
  const doc = schema.node('doc', null, [schema.node('paragraph', null, [
    schema.node('image', { src: ref, alt: 'Dashboard screenshot', title: 'The "weekly" view' }),
  ])]);
  const parsed = schema.nodeFromJSON(markdown.parse(markdown.serialize(doc.toJSON())));
  expect(parsed.firstChild?.firstChild?.attrs).toMatchObject({ alt: 'Dashboard screenshot', title: 'The "weekly" view' });
});
