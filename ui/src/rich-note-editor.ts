import { Editor } from '@tiptap/core';
import CodeBlock from '@tiptap/extension-code-block';
import Image from '@tiptap/extension-image';
import Paragraph from '@tiptap/extension-paragraph';
import { TableKit } from '@tiptap/extension-table';
import { Markdown } from '@tiptap/markdown';
import StarterKit from '@tiptap/starter-kit';
import { Tokenizer } from 'marked';
import { icon } from './icons';
import { enableNoteImage, loadNoteAttachment, noteAttachment, noteImageUrl, type NoteImageAccess } from './note-markdown';

// Match the reader's literal treatment of raw HTML. Fenced code and Markdown
// autolinks are handled by Marked's separate tokenizers.
const tokenizer = new Tokenizer();
tokenizer.html = () => undefined;
tokenizer.tag = () => undefined;
tokenizer.url = () => undefined; // The reader only links explicit Markdown links and autolinks.

const noteImageExtension = (access?: NoteImageAccess) => Image.extend({
  parseHTML() {
    return [{
      tag: 'span[data-note-image]',
      getAttrs: (element) => ({
        src: element.getAttribute('data-note-image'),
        alt: element.getAttribute('data-alt'),
        title: element.getAttribute('data-title'),
      }),
    }];
  },
  renderHTML({ node }) {
    // Also used for HTML copied from the editor; never emit a remote img tag.
    return ['span', {
      'data-note-image': node.attrs.src,
      'data-alt': node.attrs.alt,
      'data-title': node.attrs.title,
    }, node.attrs.alt || 'Linked image'];
  },
  renderMarkdown(node) {
    const alt = String(node.attrs?.alt ?? '').replace(/[\\[\]]/g, '\\$&');
    const src = String(node.attrs?.src ?? '').replace(/[\r\n]/g, '').replace(/[\\<>]/g, '\\$&');
    const title = String(node.attrs?.title ?? '').trim().replace(/[\r\n]+/g, ' ').replace(/[\\"]/g, '\\$&');
    return `![${alt}](<${src}>${title ? ` "${title}"` : ''})`;
  },
  addNodeView() {
    return ({ node, editor, getPos }) => {
      const dom = document.createElement('span');
      dom.className = 'note-image-frame';
      dom.contentEditable = 'false';
      const preview = dom.appendChild(document.createElement('span'));
      const { src, alt } = node.attrs;
      const attached = typeof src === 'string' ? noteAttachment(src) : undefined;
      if (attached) {
        preview.className = 'note-attachment';
        preview.textContent = 'Loading attached image…';
        loadNoteAttachment(preview, attached.noteId, attached.imageId, alt ?? '', access);
      } else if (typeof src === 'string' && noteImageUrl(src)) {
        preview.className = 'note-image';
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'btn btn-ghost btn-sm';
        button.textContent = alt ? `Load image: ${alt}` : 'Load image';
        preview.append(button);
        enableNoteImage(preview, button, src, alt ?? '');
      } else {
        preview.textContent = alt ? `${alt} · Image unavailable` : 'Image unavailable';
      }
      const caption = dom.appendChild(document.createElement('input'));
      caption.type = 'text';
      caption.className = 'note-image-caption';
      caption.placeholder = 'Add caption…';
      caption.setAttribute('aria-label', alt ? `Caption for ${alt}` : 'Image caption');
      caption.value = node.attrs.title ?? '';
      caption.readOnly = !editor.isEditable;
      caption.addEventListener('input', () => {
        const pos = getPos();
        const current = pos === undefined ? null : editor.state.doc.nodeAt(pos);
        if (!editor.isEditable || pos === undefined || current?.type !== node.type) return;
        const title = caption.value || null;
        if (title === current.attrs.title) return;
        editor.view.dispatch(editor.state.tr.setNodeMarkup(pos, undefined, { ...current.attrs, title }, current.marks));
      });
      caption.addEventListener('keydown', (event) => {
        if (event.key === 'Enter' && !event.isComposing) event.preventDefault();
      });
      return {
        dom,
        update: (next) => {
          if (next.type !== node.type || next.attrs.src !== src || next.attrs.alt !== alt) return false;
          const title = next.attrs.title ?? '';
          if (caption.value !== title) caption.value = title;
          return true;
        },
        stopEvent: (event) => event.target === caption || event.target instanceof HTMLButtonElement,
      };
    };
  },
}).configure({ inline: true });

const NoteParagraph = Paragraph.extend({
  parseMarkdown(token, helpers) {
    const tokens = token.tokens ?? [];
    // The stock paragraph unwraps a lone image as a block. Our images are
    // inline, so a standalone Markdown image still needs its paragraph.
    if (tokens.length === 1 && tokens[0].type === 'image') {
      return helpers.createNode('paragraph', undefined, helpers.parseInline(tokens));
    }
    return this.parent?.(token, helpers) ?? helpers.createNode('paragraph', undefined, helpers.parseInline(tokens));
  },
});

const NoteCodeBlock = CodeBlock.extend({
  parseMarkdown: (token, helpers) => helpers.createNode(
    'codeBlock', { language: token.lang || null }, token.text ? [helpers.createTextNode(token.text)] : [],
  ),
  renderMarkdown(node) {
    const source = node.content?.map((part) => part.text ?? '').join('') ?? '';
    const language = String(node.attrs?.language ?? '');
    const character = language.includes('`') ? '~' : '`';
    let length = 3;
    for (const run of source.matchAll(character === '`' ? /`+/g : /~+/g)) length = Math.max(length, run[0].length + 1);
    const fence = character.repeat(length);
    return `${fence}${language}\n${source}\n${fence}`;
  },
  addNodeView() {
    return ({ node }) => {
      const dom = document.createElement('div');
      const pre = document.createElement('pre');
      const contentDOM = pre.appendChild(document.createElement('code'));
      dom.append(pre);
      const diagram = document.createElement('div');
      diagram.contentEditable = 'false';
      let timer: number | undefined;
      let diagramSource: string | undefined;
      const update = (next: typeof node) => {
        const language = String(next.attrs.language ?? '');
        contentDOM.className = language ? `language-${language}` : '';
        const isDiagram = language.trim() === 'mermaid';
        dom.className = isDiagram ? 'note-diagram editable-diagram' : 'editable-code-block';
        const source = isDiagram ? next.textContent : undefined;
        if (source === diagramSource) return true;
        diagramSource = source;
        window.clearTimeout(timer);
        diagram.replaceChildren();
        if (source === undefined) {
          diagram.remove();
          return true;
        }
        dom.append(diagram);
        const output = document.createElement('div');
        output.className = 'diagram-output';
        output.setAttribute('role', 'status');
        output.textContent = source.trim() ? 'Rendering diagram…' : 'Write Mermaid source above.';
        diagram.append(output);
        if (source.trim()) {
          timer = window.setTimeout(() => {
            void import('./note-mermaid').then(
              ({ renderNoteDiagram }) => renderNoteDiagram(source, output),
              () => { output.textContent = 'Couldn’t load the diagram renderer.'; },
            );
          }, 300);
        }
        return true;
      };
      update(node);
      return {
        dom, contentDOM,
        update: (next) => next.type === node.type && update(next),
        ignoreMutation: (mutation) => mutation.type !== 'selection' && !contentDOM.contains(mutation.target),
        destroy: () => window.clearTimeout(timer),
      };
    };
  },
});

export const noteEditorExtensions = (access?: NoteImageAccess) => [
  StarterKit.configure({ codeBlock: false, paragraph: false, link: { openOnClick: false }, underline: false, trailingNode: false }),
  NoteParagraph,
  NoteCodeBlock,
  noteImageExtension(access),
  TableKit.configure({ table: { renderWrapper: true } }),
  Markdown.configure({ markedOptions: noteEditorMarkdownOptions }),
];

export const noteEditorMarkdownOptions = { tokenizer, breaks: true, gfm: true };

export function mountRichNoteEditor(
  host: HTMLElement, toolbar: HTMLElement, original: string, access: NoteImageAccess | undefined,
  onImageFiles: (files: File[], position: number) => void,
) {
  const editor: Editor = new Editor({
    element: host,
    injectCSS: false,
    extensions: noteEditorExtensions(access),
    contentType: 'markdown',
    content: original,
    editorProps: {
      attributes: { role: 'textbox', 'aria-label': 'Content', 'aria-multiline': 'true', 'data-placeholder': 'Start writing…' },
      handleDOMEvents: {
        paste: (view, event) => {
          const clipboard = event.clipboardData;
          if (!clipboard) return false;
          const files = Array.from(clipboard.files).filter((file) => file.type.startsWith('image/'));
          if (!files.length) return false;
          event.preventDefault();
          onImageFiles(files, view.state.selection.to);
          return true;
        },
        dragover: (view, event) => {
          if (!event.dataTransfer?.types.includes('Files')) return false;
          event.preventDefault();
          event.dataTransfer.dropEffect = view.editable ? 'copy' : 'none';
          host.classList.toggle('is-image-drop-target', view.editable);
          return true;
        },
        dragleave: (view, event) => {
          if (!(event.relatedTarget instanceof Node) || !view.dom.contains(event.relatedTarget)) {
            host.classList.remove('is-image-drop-target');
          }
          return false;
        },
        drop: (view, event) => {
          host.classList.remove('is-image-drop-target');
          const files = Array.from(event.dataTransfer?.files ?? []);
          if (!files.length) return false;
          event.preventDefault();
          const position = view.posAtCoords({ left: event.clientX, top: event.clientY })?.pos;
          onImageFiles(files, position ?? view.state.selection.to);
          return true;
        },
      },
      transformPastedHTML: () => '',
      handlePaste: (view, event) => {
        const text = event.clipboardData?.getData('text/plain');
        if (!text) return false;
        if (!editor.isActive('codeBlock')) {
          try {
            if (editor.commands.insertContent(text, { contentType: 'markdown' })) return true;
          } catch {
            // Unsupported markup can still be pasted as literal text.
          }
        }
        view.dispatch(view.state.tr.insertText(text));
        return true;
      },
    },
  });
  // Keep the original bytes if the user only edits the title or undoes all
  // body changes. Markdown serializers can normalize whitespace and markers.
  const initial = editor.state.doc;
  const tools = [
    { label: 'Bold', html: '<strong>B</strong>', key: 'Control+B Meta+B', active: () => editor.isActive('bold'), run: () => editor.chain().focus().toggleBold().run() },
    { label: 'Italic', html: '<em>I</em>', key: 'Control+I Meta+I', active: () => editor.isActive('italic'), run: () => editor.chain().focus().toggleItalic().run() },
    { label: 'Heading', html: 'H', active: () => editor.isActive('heading', { level: 2 }), run: () => editor.chain().focus().toggleHeading({ level: 2 }).run() },
    { label: 'Bullet list', html: icon('bulletList'), active: () => editor.isActive('bulletList'), run: () => editor.chain().focus().toggleBulletList().run() },
    { label: 'Numbered list', html: icon('orderedList'), active: () => editor.isActive('orderedList'), run: () => editor.chain().focus().toggleOrderedList().run() },
    { label: 'Quote', html: icon('quote'), active: () => editor.isActive('blockquote'), run: () => editor.chain().focus().toggleBlockquote().run() },
    { label: 'Inline code', html: icon('code'), active: () => editor.isActive('code'), run: () => editor.chain().focus().toggleCode().run() },
  ];
  const buttons = tools.map((tool) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'btn document-format-button';
    button.innerHTML = tool.html;
    button.title = tool.label;
    button.setAttribute('aria-label', tool.label);
    if (tool.key) button.setAttribute('aria-keyshortcuts', tool.key);
    button.addEventListener('mousedown', (event) => event.preventDefault());
    button.addEventListener('click', () => tool.run());
    toolbar.append(button);
    return button;
  });
  const refresh = () => {
    host.classList.toggle('is-empty', editor.isEmpty);
    buttons.forEach((button, index) => button.setAttribute('aria-pressed', String(tools[index].active())));
  };
  editor.on('transaction', refresh);
  refresh();
  return {
    getMarkdown: () => editor.state.doc.eq(initial) ? original : editor.getMarkdown(),
    isDirty: () => !editor.state.doc.eq(initial),
    focus: () => editor.commands.focus('start'),
    imagePosition: () => editor.state.selection.to,
    insertAttachments(attachments: { src: string; alt: string }[], position: number) {
      const { doc, schema } = editor.state;
      const images = attachments.map((attrs) => ({ type: 'image', attrs }));
      const $pos = doc.resolve(position);
      const index = $pos.index();
      const inline = $pos.parent.inlineContent && $pos.parent.canReplaceWith(index, index, schema.nodes.image);
      // Code blocks can't hold an image; append a paragraph rather than changing the code.
      const added = editor.commands.insertContentAt(
        inline ? position : doc.content.size,
        inline ? images : { type: 'paragraph', content: images },
      );
      if (!added) throw new Error('Couldn’t insert the attached image.');
    },
    setLocked(locked: boolean) {
      editor.setEditable(!locked, false);
      host.querySelectorAll<HTMLInputElement>('input.note-image-caption').forEach((caption) => { caption.readOnly = locked; });
      buttons.forEach((button) => { button.disabled = locked; });
    },
    destroy: () => editor.destroy(),
  };
}
