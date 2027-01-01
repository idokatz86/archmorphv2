/**
 * The picture of a system for a slide: the whole graph as a PNG, drawn by the browser itself.
 * The shown graph is copied with the page's own styles into an SVG image and painted on a canvas,
 * so nothing is sent anywhere and nothing is loaded from another website.
 */

/** Wide enough to be sharp on a slide. */
export const pictureWidth = 2400;
/** No side is longer, so that browsers can still draw and open it. */
export const pictureLimit = 8000;
/** No more pixels than Safari on a phone can draw on a canvas. */
export const pictureArea = 16_777_216;
/** A small system is not blown up beyond four times its size. */
const maxScale = 4;
const minScale = 2;
const margin = 32;
const background = "#fff";
/** How long the picture waits for the icons of the parts, in milliseconds. */
const catalogWait = 10_000;

export type PictureSize = { width: number; height: number; scale: number; reduced: boolean };

/** The size of the picture of a system that is `width` by `height` pixels at full size. */
export function pictureSize(width: number, height: number): PictureSize {
  const longest = Math.max(width, height, 1);
  let scale = Math.min(maxScale, Math.max(minScale, pictureWidth / Math.max(width, 1)));
  const area = Math.max(width, 1) * Math.max(height, 1);
  const reduced = longest * scale > pictureLimit || area * scale * scale > pictureArea;
  if (reduced) scale = Math.min(pictureLimit / longest, Math.sqrt(pictureArea / area));
  return {
    width: Math.min(pictureLimit, Math.max(1, Math.floor(width * scale))),
    height: Math.min(pictureLimit, Math.max(1, Math.floor(height * scale))),
    scale,
    reduced,
  };
}

/** A file name from the name of the system, in any script, without characters files cannot have. */
export function pictureName(name: string) {
  const clean = name
    .normalize("NFC")
    .replace(/[\p{Cc}\p{Cf}<>:"/\\|?*]+/gu, " ")
    .replace(/\s+/g, " ")
    .trim()
    .replace(/^\.+|\.+$/g, "");
  // Cut between whole characters as people see them, so that no letter or emoji is split.
  const short = Array.from(new Intl.Segmenter().segment(clean), ({ segment }) => segment)
    .slice(0, 100)
    .join("")
    .trim();
  return `${short || "system"}.png`;
}

export class PictureError extends Error {}

/** Text that XML can hold: characters it forbids, which HTML shows, are replaced. */
export function xmlSafe(text: string) {
  return text.replace(/[^\t\n\r\u0020-\uD7FF\uE000-\uFFFD\u{10000}-\u{10FFFF}]/gu, "\uFFFD");
}

function readAsDataUrl(blob: Blob) {
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(blob);
  });
}

const inlined = new Map<string, Promise<string>>();

/** A file of this website as a data URL. Files from other websites are never loaded. */
function dataUrl(url: string) {
  const address = new URL(url, window.location.href);
  if (address.protocol === "data:") return Promise.resolve(url);
  if (address.origin !== window.location.origin) return Promise.resolve("");
  let result = inlined.get(address.href);
  if (!result) {
    // A redirect to another website is refused before anything is sent there.
    result = fetch(address.href, { mode: "same-origin" })
      .then((response) => {
        if (!response.ok) throw new PictureError(`${address.pathname} could not be read.`);
        return response.blob();
      })
      .then(readAsDataUrl);
    result.catch(() => inlined.delete(address.href));
    inlined.set(address.href, result);
  }
  return result;
}

/**
 * The rules that apply in this window. A media query in the picture would ask about the size of
 * the picture, not of the window the system was laid out in, so it is decided here.
 */
function applying(rules: CSSRuleList, into: string[]) {
  for (const rule of Array.from(rules)) {
    if (rule instanceof CSSMediaRule) {
      if (window.matchMedia(rule.media.mediaText).matches) applying(rule.cssRules, into);
    } else {
      into.push(rule.cssText);
    }
  }
}

/** The page's styles, with its fonts inside, so that the picture looks like the page. */
async function pageStyles() {
  const rules: string[] = [];
  for (const sheet of Array.from(document.styleSheets)) {
    try {
      applying(sheet.cssRules, rules);
    } catch {
      // A style sheet from another website cannot be read, and is not needed.
    }
  }
  const css = rules.join("\n");
  const urls = new Set(
    Array.from(css.matchAll(/url\(\s*["']?([^"')]+)["']?\s*\)/g), (match) => match[1] ?? ""),
  );
  const data = new Map<string, string>();
  await Promise.all(
    Array.from(urls, async (url) => {
      if (!url || url.startsWith("#") || url.startsWith("data:")) return;
      data.set(url, await dataUrl(url).catch(() => ""));
    }),
  );
  return css.replace(/url\(\s*["']?([^"')]+)["']?\s*\)/g, (whole, url: string) =>
    data.has(url) ? `url("${data.get(url)}")` : whole,
  );
}

/** What the picture shows, in the coordinates of the graph. */
function boundsOf(viewport: HTMLElement) {
  const zoom = new DOMMatrixReadOnly(getComputedStyle(viewport).transform).a || 1;
  const origin = viewport.getBoundingClientRect();
  let left = Infinity;
  let top = Infinity;
  let right = -Infinity;
  let bottom = -Infinity;
  const parts = viewport.querySelectorAll(
    ".react-flow__node, .graph-area, .react-flow__edge path, .react-flow__edgelabel-renderer > *",
  );
  for (const part of Array.from(parts)) {
    const rect = part.getBoundingClientRect();
    if (!rect.width && !rect.height) continue;
    left = Math.min(left, (rect.left - origin.left) / zoom);
    top = Math.min(top, (rect.top - origin.top) / zoom);
    right = Math.max(right, (rect.right - origin.left) / zoom);
    bottom = Math.max(bottom, (rect.bottom - origin.top) / zoom);
  }
  if (!Number.isFinite(left)) return null;
  return {
    x: Math.floor(left - margin),
    y: Math.floor(top - margin),
    width: Math.ceil(right - left + margin * 2),
    height: Math.ceil(bottom - top + margin * 2),
  };
}

/**
 * The picture of the graph in `canvas`: every part, line, area and icon, also those outside the
 * window, in the light theme, without controls or selection.
 */
export async function graphPicture(
  canvas: Element,
  signal?: AbortSignal,
): Promise<{ blob: Blob; size: PictureSize }> {
  // The icons of the parts come with the catalog, so the picture waits for it. What is shown may
  // change while it waits, so the picture stops then.
  const view = canvas.closest(".graph-view");
  for (let waited = 0; view?.querySelector(".catalog-status[data-loading]"); waited += 100) {
    signal?.throwIfAborted();
    if (waited >= catalogWait) {
      throw new PictureError("The icons of the parts are still loading. Wait a moment.");
    }
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
  signal?.throwIfAborted();
  const viewport = canvas.querySelector<HTMLElement>(".react-flow__viewport");
  const bounds = viewport && boundsOf(viewport);
  if (!viewport || !bounds) throw new PictureError("The system is not shown yet.");
  const size = pictureSize(bounds.width, bounds.height);

  const copy = viewport.cloneNode(true) as HTMLElement;
  copy.style.transform = `translate(${-bounds.x}px, ${-bounds.y}px)`;
  for (const element of Array.from(
    copy.querySelectorAll(
      "button, input, select, textarea, .react-flow__handle, .react-flow__nodesselection",
    ),
  )) {
    element.remove();
  }
  for (const element of Array.from(copy.querySelectorAll(".selected"))) {
    element.classList.remove("selected");
  }
  await Promise.all(
    Array.from(copy.querySelectorAll("img"), async (image) => {
      const source = await dataUrl(image.getAttribute("src") ?? "");
      if (source) image.setAttribute("src", source);
      else image.remove();
    }),
  );

  // The parents keep their classes, so the page's styles apply, but not their place or size.
  const place = `position:relative;inset:auto;margin:0;padding:0;border:0;transform:none;overflow:visible;background:none;width:${bounds.width}px;height:${bounds.height}px;`;
  let content: Element = copy;
  for (
    let parent = viewport.parentElement;
    parent && parent !== document.body;
    parent = parent.parentElement
  ) {
    const shell = parent.cloneNode(false) as HTMLElement;
    shell.removeAttribute("id");
    shell.removeAttribute("hidden");
    for (const name of Array.from(shell.classList)) {
      if (name.startsWith("zoom-")) shell.classList.remove(name);
    }
    shell.setAttribute("style", place);
    shell.append(content);
    content = shell;
  }

  const page = document.createElement("div");
  page.setAttribute(
    "style",
    `${place}color:var(--color-text);font-family:"Figtree Variable",sans-serif;line-height:1.5;`,
  );
  const style = document.createElement("style");
  // An image shows the first moment of an animation, so the picture shows the last one.
  style.textContent = `${await pageStyles()}\n* { animation: none !important; transition: none !important; }`;
  page.append(style, content);

  const xhtml = xmlSafe(new XMLSerializer().serializeToString(page));
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${size.width}" height="${size.height}" viewBox="0 0 ${bounds.width} ${bounds.height}"><foreignObject x="0" y="0" width="${bounds.width}" height="${bounds.height}">${xhtml}</foreignObject></svg>`;
  const image = new Image(size.width, size.height);
  image.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
  await image.decode().catch(() => {
    throw new PictureError("The browser could not draw the system.");
  });

  const paper = document.createElement("canvas");
  paper.width = size.width;
  paper.height = size.height;
  const context = paper.getContext("2d");
  if (!context) throw new PictureError("The browser could not draw the system.");
  context.fillStyle = background;
  context.fillRect(0, 0, size.width, size.height);
  context.drawImage(image, 0, 0, size.width, size.height);
  const blob = await new Promise<Blob | null>((resolve) => paper.toBlob(resolve, "image/png"));
  if (!blob) throw new PictureError("The picture is too large for this browser.");
  signal?.throwIfAborted();
  return { blob, size };
}
