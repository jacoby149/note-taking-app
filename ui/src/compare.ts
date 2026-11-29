import { diffArrays } from 'diff';
import MarkdownIt from 'markdown-it';

// Render note text, not arbitrary HTML or remote images, in the review pane.
const markdown = new MarkdownIt({ html: false, breaks: true }).disable('image');

export function renderCompareText(lines: string[]): string {
  const text = lines.join('');
  return text.trim() ? markdown.render(text) : '<div class="compare-blank" aria-label="Blank lines"></div>';
}

export type Choice = 'first' | 'second' | 'both' | 'neither';

export type Section =
  | { kind: 'same'; lines: string[] }
  | { kind: 'change'; first: string[]; second: string[]; firstLine: number; secondLine: number };

// Keep the terminator with its line so an unchanged draft preserves blank
// lines and trailing newlines. The editor uses LF for all line endings.
const linesOf = (text: string) => text.replace(/\r\n?/g, '\n').match(/[^\n]*\n|[^\n]+$/g) ?? [];

export function compareNotes(firstText: string, secondText: string): { sections: Section[]; coarse: boolean } {
  const first = linesOf(firstText);
  const second = linesOf(secondText);
  const diff = diffArrays(first, second, { timeout: 200 });
  if (!diff) return { sections: [{ kind: 'change', first, second, firstLine: 1, secondLine: 1 }], coarse: true };

  const sections: Section[] = [];
  let firstLine = 1;
  let secondLine = 1;
  for (const part of diff) {
    if (!part.added && !part.removed) {
      sections.push({ kind: 'same', lines: part.value });
      firstLine += part.count;
      secondLine += part.count;
      continue;
    }
    let change = sections[sections.length - 1];
    if (change?.kind !== 'change') {
      change = { kind: 'change', first: [], second: [], firstLine, secondLine };
      sections.push(change);
    }
    if (part.removed) {
      change.first = change.first.concat(part.value);
      firstLine += part.count;
    } else {
      change.second = change.second.concat(part.value);
      secondLine += part.count;
    }
  }
  return { sections, coarse: false };
}

export function draftContent(sections: Section[], choices: ReadonlyMap<number, Choice>): string {
  return sections.map((section, index) => {
    if (section.kind === 'same') return section.lines.join('');
    const first = section.first.join('');
    const second = section.second.join('');
    switch (choices.get(index)) {
      case 'neither': return '';
      case 'second': return second;
      case 'both': return first && second && !first.endsWith('\n') ? `${first}\n${second}` : first + second;
      default: return first;
    }
  }).join('');
}
