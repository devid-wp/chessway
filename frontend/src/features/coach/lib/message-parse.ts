/**
 * Splits a coach answer into renderable blocks. The model is told to write plain
 * Markdown-ish text with ```variation fences; this is deliberately a small, safe
 * subset parser (no HTML, no links) rather than a full Markdown renderer.
 */
export type Inline =
  | { type: "text"; text: string }
  | { type: "bold"; text: string }
  | { type: "code"; text: string }
  | { type: "move"; text: string; number: number; color: "white" | "black"; san: string };

export type Block =
  | { type: "paragraph"; inlines: Inline[] }
  | { type: "list"; items: Inline[][] }
  | { type: "variation"; body: string }
  | { type: "code"; text: string };

const SAN = String.raw`(?:O-O-O|O-O|[KQRBN]?[a-h]?[1-8]?x?[a-h][1-8](?:=[QRBN])?)[+#]?[!?]{0,2}`;
// "14.Nf3", "14. Nf3", "14...Qxd4", "14…Qxd4"
const MOVE_REF = String.raw`(?<![\w.])(\d{1,3})(\.\.\.|…|\.)\s?(${SAN})(?![\w])`;
const INLINE = new RegExp(String.raw`\*\*(.+?)\*\*|` + "`([^`\\n]+)`|" + MOVE_REF, "g");
const FENCE = /```([A-Za-z]*)[^\S\n]*\n?([\s\S]*?)```/g;
const BULLET = /^\s*[-*•]\s+/;

/** SAN without check/annotation marks, for comparing moves written in different styles. */
export const bareSan = (san: string) => san.replace(/[+#!?]+$/, "");

export function parseInline(text: string): Inline[] {
  const result: Inline[] = [];
  let last = 0;
  for (const match of text.matchAll(INLINE)) {
    const index = match.index ?? 0;
    if (index > last) result.push({ type: "text", text: text.slice(last, index) });
    if (match[1] !== undefined) result.push({ type: "bold", text: match[1] });
    else if (match[2] !== undefined) result.push({ type: "code", text: match[2] });
    else {
      result.push({
        type: "move",
        text: match[0],
        number: Number(match[3]),
        color: match[4] === "." ? "white" : "black",
        san: bareSan(match[5] ?? ""),
      });
    }
    last = index + match[0].length;
  }
  if (last < text.length) result.push({ type: "text", text: text.slice(last) });
  return result;
}

function textBlocks(text: string): Block[] {
  const blocks: Block[] = [];
  let paragraph: string[] = [];
  let list: Inline[][] = [];
  const flushParagraph = () => {
    if (paragraph.length) {
      blocks.push({ type: "paragraph", inlines: parseInline(paragraph.join(" ")) });
      paragraph = [];
    }
  };
  const flushList = () => {
    if (list.length) {
      blocks.push({ type: "list", items: list });
      list = [];
    }
  };
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (line === "") {
      flushParagraph();
      flushList();
    } else if (BULLET.test(raw)) {
      flushParagraph();
      list.push(parseInline(line.replace(BULLET, "")));
    } else {
      flushList();
      paragraph.push(line.replace(/^#{1,6}\s+/, ""));
    }
  }
  flushParagraph();
  flushList();
  return blocks;
}

export function parseMessage(content: string): Block[] {
  const blocks: Block[] = [];
  let last = 0;
  for (const match of content.matchAll(FENCE)) {
    const index = match.index ?? 0;
    blocks.push(...textBlocks(content.slice(last, index)));
    const body = (match[2] ?? "").trim();
    if ((match[1] ?? "").toLowerCase() === "variation") {
      // One variation per line.
      for (const line of body.split("\n")) {
        if (line.trim()) blocks.push({ type: "variation", body: line.trim() });
      }
    } else if (body) {
      blocks.push({ type: "code", text: body });
    }
    last = index + match[0].length;
  }
  blocks.push(...textBlocks(content.slice(last)));
  return blocks;
}
