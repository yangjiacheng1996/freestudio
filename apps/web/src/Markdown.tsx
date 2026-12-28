import { useState, type ReactElement, type ReactNode } from "react";

import { parseMarkdownBlocks, type MarkdownBlock } from "./markdownBlocks";

interface MarkdownProps {
  content: string;
}

interface CodeBlockProps {
  language: string;
  code: string;
}

function sanitizeLinkUrl(raw: string): string | null {
  const url = raw.trim();
  if (/^(https?:\/\/|mailto:)/i.test(url)) {
    return url;
  }
  if (url.startsWith("#") || url.startsWith("/") || url.startsWith("./") || url.startsWith("../")) {
    return url;
  }
  return null;
}

function sanitizeImageUrl(raw: string): string | null {
  const url = raw.trim();
  if (/^https?:\/\//i.test(url)) {
    return url;
  }
  if (/^data:image\/(?:png|jpe?g|webp|gif);base64,/i.test(url)) {
    return url;
  }
  return null;
}

function findClosingToken(text: string, token: string, from: number): number {
  let found = text.indexOf(token, from);
  while (found !== -1) {
    if (found > from) {
      return found;
    }
    found = text.indexOf(token, found + 1);
  }
  return -1;
}

function findSingleClosing(text: string, char: string, from: number): number {
  for (let index = from; index < text.length; index += 1) {
    if (text[index] !== char) {
      continue;
    }
    if (text[index - 1] === char || text[index + 1] === char) {
      continue;
    }
    if (index > from && !/\s/.test(text[index - 1] ?? "")) {
      return index;
    }
  }
  return -1;
}

function renderPlain(value: string, keyPrefix: string): ReactNode[] {
  const lines = value.split("\n");
  const nodes: ReactNode[] = [];
  lines.forEach((line, lineIndex) => {
    if (line) {
      nodes.push(line);
    }
    if (lineIndex < lines.length - 1) {
      nodes.push(<br key={`${keyPrefix}-br-${lineIndex}`} />);
    }
  });
  return nodes;
}

function renderInline(text: string, keyPrefix: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  let plain = "";
  let index = 0;
  let tokenIndex = 0;

  const flushPlain = (): void => {
    if (plain) {
      nodes.push(...renderPlain(plain, `${keyPrefix}-p${tokenIndex}`));
      plain = "";
    }
  };
  const nextKey = (): string => `${keyPrefix}-${tokenIndex++}`;

  while (index < text.length) {
    const char = text[index];

    if (char === "\\" && index + 1 < text.length) {
      plain += text[index + 1];
      index += 2;
      continue;
    }

    if (char === "`") {
      let tickCount = 1;
      while (text[index + tickCount] === "`") {
        tickCount += 1;
      }
      const marker = "`".repeat(tickCount);
      const close = text.indexOf(marker, index + tickCount);
      if (close !== -1) {
        flushPlain();
        nodes.push(<code key={nextKey()}>{text.slice(index + tickCount, close)}</code>);
        index = close + tickCount;
        continue;
      }
    }

    if (char === "!" && text[index + 1] === "[") {
      const match = /^!\[([^\]]*)\]\(([^)\s]+)(?:\s+"[^"]*")?\)/.exec(text.slice(index));
      if (match) {
        const url = sanitizeImageUrl(match[2] ?? "");
        if (url) {
          flushPlain();
          nodes.push(
            <img
              key={nextKey()}
              src={url}
              alt={match[1] || "image"}
              loading="lazy"
              referrerPolicy="no-referrer"
            />,
          );
          index += match[0].length;
          continue;
        }
      }
    }

    if (char === "[") {
      const match = /^\[([^\]]+)\]\(([^)\s]+)(?:\s+"[^"]*")?\)/.exec(text.slice(index));
      if (match) {
        const url = sanitizeLinkUrl(match[2] ?? "");
        if (url) {
          flushPlain();
          nodes.push(
            <a key={nextKey()} href={url} target="_blank" rel="noreferrer noopener">
              {renderInline(match[1] ?? "", `${keyPrefix}-link${tokenIndex}`)}
            </a>,
          );
          index += match[0].length;
          continue;
        }
      }
    }

    if (char === "<") {
      const match = /^<((?:https?:\/\/|mailto:)[^>\s]+)>/.exec(text.slice(index));
      if (match && match[1]) {
        flushPlain();
        nodes.push(
          <a key={nextKey()} href={match[1]} target="_blank" rel="noreferrer noopener">
            {match[1]}
          </a>,
        );
        index += match[0].length;
        continue;
      }
    }

    if ((char === "*" || char === "_") && text[index + 1] === char) {
      const token = `${char}${char}`;
      const close = findClosingToken(text, token, index + 2);
      if (close !== -1) {
        flushPlain();
        nodes.push(
          <strong key={nextKey()}>
            {renderInline(text.slice(index + 2, close), `${keyPrefix}-strong${tokenIndex}`)}
          </strong>,
        );
        index = close + 2;
        continue;
      }
    }

    if (char === "~" && text[index + 1] === "~") {
      const close = findClosingToken(text, "~~", index + 2);
      if (close !== -1) {
        flushPlain();
        nodes.push(
          <del key={nextKey()}>
            {renderInline(text.slice(index + 2, close), `${keyPrefix}-del${tokenIndex}`)}
          </del>,
        );
        index = close + 2;
        continue;
      }
    }

    if (char === "*" || char === "_") {
      if (text[index + 1] && text[index + 1] !== " " && text[index + 1] !== char) {
        const close = findSingleClosing(text, char, index + 1);
        if (close !== -1) {
          flushPlain();
          nodes.push(
            <em key={nextKey()}>
              {renderInline(text.slice(index + 1, close), `${keyPrefix}-em${tokenIndex}`)}
            </em>,
          );
          index = close + 1;
          continue;
        }
      }
    }

    plain += char;
    index += 1;
  }

  flushPlain();
  return nodes;
}

function CodeBlock({ language, code }: CodeBlockProps): ReactElement {
  const [copied, setCopied] = useState(false);

  async function copy(): Promise<void> {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div className="markdown-code-block">
      <div className="markdown-code-header">
        <span>{language || "text"}</span>
        <button type="button" className="markdown-copy-button" onClick={() => void copy()}>
          {copied ? "已复制" : "复制"}
        </button>
      </div>
      <pre>
        <code>{code}</code>
      </pre>
    </div>
  );
}

function renderBlock(block: MarkdownBlock, key: string): ReactElement {
  switch (block.kind) {
    case "heading": {
      const level = Math.min(6, Math.max(1, block.level));
      const content = renderInline(block.text, `${key}-h`);
      if (level === 1) {
        return <h1 key={key}>{content}</h1>;
      }
      if (level === 2) {
        return <h2 key={key}>{content}</h2>;
      }
      if (level === 3) {
        return <h3 key={key}>{content}</h3>;
      }
      if (level === 4) {
        return <h4 key={key}>{content}</h4>;
      }
      if (level === 5) {
        return <h5 key={key}>{content}</h5>;
      }
      return <h6 key={key}>{content}</h6>;
    }
    case "paragraph":
      return <p key={key}>{renderInline(block.text, `${key}-p`)}</p>;
    case "code":
      return <CodeBlock key={key} language={block.language} code={block.code} />;
    case "hr":
      return <hr key={key} />;
    case "blockquote":
      return (
        <blockquote key={key}>
          {block.blocks.map((child, index) => renderBlock(child, `${key}-q${index}`))}
        </blockquote>
      );
    case "list": {
      const items = block.items.map((item, index) => (
        <li key={`${key}-li${index}`}>{renderInline(item, `${key}-li${index}`)}</li>
      ));
      if (block.ordered) {
        return (
          <ol key={key} start={block.start === 1 ? undefined : block.start}>
            {items}
          </ol>
        );
      }
      return <ul key={key}>{items}</ul>;
    }
    case "table":
      return (
        <div className="markdown-table-wrap" key={key}>
          <table>
            <thead>
              <tr>
                {block.header.map((cell, index) => (
                  <th
                    key={`${key}-th${index}`}
                    style={block.align[index] ? { textAlign: block.align[index] ?? undefined } : undefined}
                  >
                    {renderInline(cell, `${key}-th${index}`)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {block.rows.map((row, rowIndex) => (
                <tr key={`${key}-tr${rowIndex}`}>
                  {row.map((cell, cellIndex) => (
                    <td
                      key={`${key}-td${rowIndex}-${cellIndex}`}
                      style={
                        block.align[cellIndex]
                          ? { textAlign: block.align[cellIndex] ?? undefined }
                          : undefined
                      }
                    >
                      {renderInline(cell, `${key}-td${rowIndex}-${cellIndex}`)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    default:
      return <p key={key} />;
  }
}

export function Markdown({ content }: MarkdownProps): ReactElement {
  const blocks = parseMarkdownBlocks(content);
  return (
    <div className="markdown-body">
      {blocks.map((block, index) => renderBlock(block, `md-${index}`))}
    </div>
  );
}
