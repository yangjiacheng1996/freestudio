export type MarkdownAlign = "left" | "center" | "right" | null;

export interface MarkdownTableBlock {
  kind: "table";
  header: string[];
  align: MarkdownAlign[];
  rows: string[][];
}

export interface MarkdownListBlock {
  kind: "list";
  ordered: boolean;
  start: number;
  items: string[];
}

export type MarkdownBlock =
  | { kind: "paragraph"; text: string }
  | { kind: "heading"; level: number; text: string }
  | { kind: "code"; language: string; code: string }
  | MarkdownListBlock
  | { kind: "blockquote"; blocks: MarkdownBlock[] }
  | MarkdownTableBlock
  | { kind: "hr" };

const FENCE_OPEN_RE = /^\s*(`{3,}|~{3,})\s*([\w.+-]*)\s*$/;
const FENCE_CLOSE_RE = /^\s*(`{3,}|~{3,})\s*$/;
const HEADING_RE = /^(#{1,6})\s+(.*?)\s*#*\s*$/;
const HR_RE = /^\s*(?:-{3,}|\*{3,}|_{3,})\s*$/;
const LIST_RE = /^(\s*)([-+*]|\d+[.)])\s+(.*)$/;
const TABLE_SEPARATOR_RE = /^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)*\|?\s*$/;

function lineAt(lines: string[], index: number): string {
  return lines[index] ?? "";
}

function splitTableRow(line: string): string[] {
  let trimmed = line.trim();
  if (trimmed.startsWith("|")) {
    trimmed = trimmed.slice(1);
  }
  if (trimmed.endsWith("|")) {
    trimmed = trimmed.slice(0, -1);
  }
  return trimmed.split("|").map((cell) => cell.trim());
}

function parseTableAlign(line: string): MarkdownAlign[] {
  return splitTableRow(line).map((cell) => {
    const left = cell.startsWith(":");
    const right = cell.endsWith(":");
    if (left && right) {
      return "center";
    }
    if (right) {
      return "right";
    }
    if (left) {
      return "left";
    }
    return null;
  });
}

function isTableStart(lines: string[], index: number): boolean {
  if (index + 1 >= lines.length) {
    return false;
  }
  const header = lineAt(lines, index);
  const separator = lineAt(lines, index + 1);
  return header.includes("|") && separator.includes("-") && TABLE_SEPARATOR_RE.test(separator);
}

function startsBlock(lines: string[], index: number): boolean {
  const line = lineAt(lines, index);
  if (!line.trim()) {
    return true;
  }
  return (
    FENCE_OPEN_RE.test(line) ||
    HEADING_RE.test(line) ||
    HR_RE.test(line) ||
    /^\s*>\s?/.test(line) ||
    LIST_RE.test(line) ||
    isTableStart(lines, index)
  );
}

export function parseMarkdownBlocks(source: string): MarkdownBlock[] {
  const lines = source.replace(/\r\n?/g, "\n").split("\n");
  const blocks: MarkdownBlock[] = [];
  let index = 0;

  while (index < lines.length) {
    const line = lineAt(lines, index);
    if (!line.trim()) {
      index += 1;
      continue;
    }

    const fence = FENCE_OPEN_RE.exec(line);
    if (fence) {
      const marker = fence[1] ?? "```";
      const fenceChar = marker[0] ?? "`";
      const fenceLength = marker.length;
      const language = fence[2] ?? "";
      const codeLines: string[] = [];
      index += 1;
      while (index < lines.length) {
        const candidate = lineAt(lines, index);
        const close = FENCE_CLOSE_RE.exec(candidate);
        if (
          close &&
          close[1] &&
          close[1][0] === fenceChar &&
          close[1].length >= fenceLength
        ) {
          index += 1;
          break;
        }
        codeLines.push(candidate);
        index += 1;
      }
      blocks.push({ kind: "code", language, code: codeLines.join("\n") });
      continue;
    }

    const heading = HEADING_RE.exec(line);
    if (heading) {
      blocks.push({
        kind: "heading",
        level: (heading[1] ?? "#").length,
        text: (heading[2] ?? "").trim(),
      });
      index += 1;
      continue;
    }

    if (HR_RE.test(line)) {
      blocks.push({ kind: "hr" });
      index += 1;
      continue;
    }

    if (/^\s*>\s?/.test(line)) {
      const quoteLines: string[] = [];
      while (index < lines.length && /^\s*>\s?/.test(lineAt(lines, index))) {
        quoteLines.push(lineAt(lines, index).replace(/^\s*>\s?/, ""));
        index += 1;
      }
      blocks.push({ kind: "blockquote", blocks: parseMarkdownBlocks(quoteLines.join("\n")) });
      continue;
    }

    if (isTableStart(lines, index)) {
      const header = splitTableRow(lineAt(lines, index));
      const align = parseTableAlign(lineAt(lines, index + 1));
      index += 2;
      const rows: string[][] = [];
      while (index < lines.length) {
        const candidate = lineAt(lines, index);
        if (!candidate.trim() || !candidate.includes("|")) {
          break;
        }
        const cells = splitTableRow(candidate);
        rows.push(header.map((_, cellIndex) => cells[cellIndex] ?? ""));
        index += 1;
      }
      blocks.push({ kind: "table", header, align, rows });
      continue;
    }

    const listMatch = LIST_RE.exec(line);
    if (listMatch) {
      const marker = listMatch[2] ?? "-";
      const ordered = /\d/.test(marker);
      const start = ordered ? Number.parseInt(marker, 10) || 1 : 1;
      const items: string[] = [(listMatch[3] ?? "").trim()];
      index += 1;
      while (index < lines.length) {
        const candidate = lineAt(lines, index);
        if (!candidate.trim()) {
          const nextLine = lineAt(lines, index + 1);
          if (nextLine && LIST_RE.test(nextLine)) {
            index += 1;
            continue;
          }
          break;
        }
        const nextItem = LIST_RE.exec(candidate);
        if (nextItem) {
          const nextOrdered = /\d/.test(nextItem[2] ?? "");
          if (nextOrdered !== ordered) {
            break;
          }
          items.push((nextItem[3] ?? "").trim());
          index += 1;
          continue;
        }
        if (/^\s+/.test(candidate) && !startsBlock(lines, index)) {
          items[items.length - 1] = `${items[items.length - 1] ?? ""}\n${candidate.trim()}`;
          index += 1;
          continue;
        }
        break;
      }
      blocks.push({ kind: "list", ordered, start, items });
      continue;
    }

    const paragraphLines: string[] = [line];
    index += 1;
    while (index < lines.length && !startsBlock(lines, index)) {
      paragraphLines.push(lineAt(lines, index));
      index += 1;
    }
    blocks.push({ kind: "paragraph", text: paragraphLines.join("\n") });
  }

  return blocks;
}
