import mermaid from 'mermaid';

mermaid.initialize({
  startOnLoad: false,
  securityLevel: 'strict',
  theme: 'dark',
  htmlLabels: false,
  suppressErrorRendering: true,
  maxTextSize: 20_000,
  maxEdges: 300,
  secure: [...new Set([
    ...(mermaid.mermaidAPI.defaultConfig.secure ?? []),
    'secure', 'securityLevel', 'startOnLoad', 'htmlLabels', 'dompurifyConfig',
    'suppressErrorRendering', 'maxTextSize', 'maxEdges', 'themeCSS', 'themeVariables',
  ])],
});

let sequence = 0;
export async function renderNoteDiagrams(diagrams: HTMLElement[]): Promise<void> {
  for (const figure of diagrams) {
    if (!figure.isConnected) continue;
    const output = figure.querySelector<HTMLElement>('.diagram-output')!;
    const source = figure.querySelector('code')!.textContent!;
    if (!(await renderNoteDiagram(source, output))) figure.querySelector('details')!.open = true;
  }
}

export async function renderNoteDiagram(source: string, output: HTMLElement): Promise<boolean> {
  if (!output.isConnected) return false;
  // Mermaid image nodes and stylesheet URLs can fetch resources while the
  // diagram is drawn. Keep external media in the note's opt-in image blocks.
  if (/\bimg["']?\s*:|\burl\s*\(|@import/i.test(source)) {
    output.textContent = 'Images inside Mermaid diagrams aren’t supported. Add the image to the note instead.';
    return false;
  }
  try {
    const { svg } = await mermaid.render(`note-mermaid-${++sequence}`, source);
    if (!output.isConnected) return false;
    // Display an image, not interactive SVG inserted into the note's DOM.
    const image = new Image();
    image.alt = 'Mermaid diagram';
    image.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
    output.replaceChildren(image);
    return true;
  } catch {
    output.textContent = 'Couldn’t render this Mermaid diagram.';
    return false;
  }
}
