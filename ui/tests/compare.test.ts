import { expect, test } from 'bun:test';
import { compareNotes, draftContent, renderCompareText } from '../src/compare';

test('formats review text without rendering raw HTML, remote images, or unsafe links', () => {
  const html = renderCompareText(['## Plan\n', '\n', '- **Review**\n', '\n', '<script>alert(1)</script>\n', '\n', '![photo](https://example.test/photo.png)\n', '\n', '[link](javascript:alert(1))']);
  expect(html).toContain('<h2>Plan</h2>');
  expect(html).toContain('<li><strong>Review</strong></li>');
  expect(html).not.toContain('<script>');
  expect(html).not.toContain('<img');
  expect(html).not.toContain('href="javascript:');
});

test('groups changed sections and preserves each source when every choice picks that side', () => {
  const first = 'intro\nold plan\n\nwrap-up\nold ending';
  const second = 'intro\nnew plan\n\nwrap-up\nnew ending\n';
  const { sections } = compareNotes(first, second);
  expect(sections.filter((s) => s.kind === 'change').map((s) => [s.firstLine, s.secondLine])).toEqual([[2, 2], [5, 5]]);
  expect(draftContent(sections, new Map())).toBe(first);
  expect(draftContent(sections, new Map([[1, 'second'], [3, 'second']]))).toBe(second);
  expect(draftContent(sections, new Map([[1, 'second'], [3, 'both']]))).toBe('intro\nnew plan\n\nwrap-up\nold ending\nnew ending\n');
  expect(draftContent(sections, new Map([[1, 'neither'], [3, 'neither']]))).toBe('intro\n\nwrap-up\n');
});

test('uses each source’s line numbers after insertions and deletions', () => {
  const { sections } = compareNotes('A\nB\nremove\nC\n', 'A\ninsert\nB\nC\n');
  expect(sections.filter((s) => s.kind === 'change')).toEqual([
    { kind: 'change', first: [], second: ['insert\n'], firstLine: 2, secondLine: 2 },
    { kind: 'change', first: ['remove\n'], second: [], firstLine: 3, secondLine: 4 },
  ]);
  expect(draftContent(sections, new Map([[1, 'second']]))).toBe('A\ninsert\nB\nremove\nC\n');
});

test('handles empty bodies, identical contents, and CRLF without adding spurious lines', () => {
  expect(compareNotes('', '').sections).toEqual([]);
  const { sections } = compareNotes('', '\n');
  expect(draftContent(sections, new Map([[0, 'second']]))).toBe('\n');
  const identical = compareNotes('one\r\n\r\ntwo', 'one\n\ntwo');
  expect(identical.sections).toEqual([{ kind: 'same', lines: ['one\n', '\n', 'two'] }]);
});
