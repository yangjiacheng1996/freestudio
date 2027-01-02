import { useEffect, useMemo, useRef, useState, type ReactElement } from "react";

import { Modal } from "./Modal";

export interface CommandPaletteItem {
  id: string;
  label: string;
  description: string;
  keywords?: string;
  run: () => void | Promise<void>;
}

export function CommandPalette({
  items,
  onClose,
}: {
  items: CommandPaletteItem[];
  onClose: () => void;
}): ReactElement {
  const [query, setQuery] = useState("");
  const [index, setIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return items;
    return items.filter((item) =>
      `${item.label} ${item.description} ${item.keywords ?? ""}`.toLowerCase().includes(needle),
    );
  }, [items, query]);

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  useEffect(() => {
    setIndex(0);
  }, [query]);

  function execute(item: CommandPaletteItem | undefined): void {
    if (!item) return;
    onClose();
    void item.run();
  }

  return (
    <Modal title="命令面板" onClose={onClose}>
      <div className="command-palette">
        <input
          ref={inputRef}
          aria-label="搜索命令"
          placeholder="搜索命令或操作，例如：撤销、/compact、工作树..."
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "ArrowDown") {
              event.preventDefault();
              setIndex((current) => (filtered.length ? (current + 1) % filtered.length : 0));
            } else if (event.key === "ArrowUp") {
              event.preventDefault();
              setIndex((current) =>
                filtered.length ? (current - 1 + filtered.length) % filtered.length : 0,
              );
            } else if (event.key === "Enter") {
              event.preventDefault();
              execute(filtered[index]);
            }
          }}
        />
        <div className="command-palette-list" role="listbox" aria-label="命令列表">
          {filtered.length === 0 ? <p className="hint">没有匹配的命令</p> : null}
          {filtered.map((item, itemIndex) => (
            <button
              key={item.id}
              type="button"
              role="option"
              aria-selected={itemIndex === index}
              className={
                itemIndex === index ? "command-palette-item selected" : "command-palette-item"
              }
              onMouseEnter={() => setIndex(itemIndex)}
              onClick={() => execute(item)}
            >
              <strong>{item.label}</strong>
              <span>{item.description}</span>
            </button>
          ))}
        </div>
        <div className="modal-actions">
          <button type="button" className="secondary" onClick={onClose}>
            关闭
          </button>
        </div>
      </div>
    </Modal>
  );
}
