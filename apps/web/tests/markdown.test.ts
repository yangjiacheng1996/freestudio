import { describe, expect, it } from "vitest";

import { parseMarkdownBlocks } from "../src/markdownBlocks";

describe("markdown parser", () => {
  it("parses headings, paragraphs, lists and fenced code", () => {
    const blocks = parseMarkdownBlocks(
      [
        "## 标题",
        "",
        "第一段 **加粗** 文本。",
        "",
        "- 项目一",
        "- 项目二",
        "",
        "```python",
        "print('hello')",
        "```",
      ].join("\n"),
    );
    expect(blocks).toEqual([
      { kind: "heading", level: 2, text: "标题" },
      { kind: "paragraph", text: "第一段 **加粗** 文本。" },
      { kind: "list", ordered: false, start: 1, items: ["项目一", "项目二"] },
      { kind: "code", language: "python", code: "print('hello')" },
    ]);
  });

  it("parses ordered lists, blockquotes, tables and horizontal rules", () => {
    const blocks = parseMarkdownBlocks(
      [
        "1. 第一步",
        "2. 第二步",
        "",
        "> 引用内容",
        "",
        "| 名称 | 数量 |",
        "| :--- | ---: |",
        "| 苹果 | 3 |",
        "",
        "---",
      ].join("\n"),
    );
    expect(blocks).toEqual([
      { kind: "list", ordered: true, start: 1, items: ["第一步", "第二步"] },
      { kind: "blockquote", blocks: [{ kind: "paragraph", text: "引用内容" }] },
      {
        kind: "table",
        header: ["名称", "数量"],
        align: ["left", "right"],
        rows: [["苹果", "3"]],
      },
      { kind: "hr" },
    ]);
  });
});
