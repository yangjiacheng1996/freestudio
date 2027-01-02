import type { RuntimeClient, WebSettingsApiModel } from "@freestudio/core";
import { useEffect, useState, type FormEvent, type ReactElement } from "react";

import { useAppStore } from "./store";

const PROVIDERS: Array<[string, string]> = [
  ["duckduckgo", "DuckDuckGo HTML（无需 API Key）"],
  ["brave", "Brave Search API（需要 API Key）"],
  ["tavily", "Tavily Search API（需要 API Key）"],
  ["searxng", "SearXNG（需要 Base URL，可选 API Key）"],
];

export function WebSettingsPage({ client }: { client: RuntimeClient }): ReactElement {
  const [settings, setSettings] = useState<WebSettingsApiModel | null>(null);
  const [enabled, setEnabled] = useState(true);
  const [provider, setProvider] = useState("duckduckgo");
  const [baseUrl, setBaseUrl] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [searchTimeout, setSearchTimeout] = useState("15");
  const [maxResults, setMaxResults] = useState("5");
  const [rateLimit, setRateLimit] = useState("30");
  const [fetchTimeout, setFetchTimeout] = useState("20");
  const [fetchMaxBytes, setFetchMaxBytes] = useState(String(5 * 1024 * 1024));
  const [fetchMaxChars, setFetchMaxChars] = useState("20000");
  const [instructions, setInstructions] = useState("");
  const [instructionsPath, setInstructionsPath] = useState("");
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [savingInstructions, setSavingInstructions] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    void (async () => {
      try {
        const [web, globalInstructions] = await Promise.all([
          client.getWebSettings(),
          client.getGlobalInstructions(),
        ]);
        if (cancelled) return;
        setSettings(web);
        setEnabled(web.web_search_enabled);
        setProvider(web.search_provider);
        setBaseUrl(web.search_base_url);
        setSearchTimeout(String(web.search_timeout_seconds));
        setMaxResults(String(web.search_max_results));
        setRateLimit(String(web.search_rate_limit_per_minute));
        setFetchTimeout(String(web.fetch_timeout_seconds));
        setFetchMaxBytes(String(web.fetch_max_bytes));
        setFetchMaxChars(String(web.fetch_max_chars));
        setInstructions(globalInstructions.content);
        setInstructionsPath(globalInstructions.path);
      } catch (caught) {
        if (!cancelled) {
          setError(caught instanceof Error ? caught.message : String(caught));
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [client]);

  async function handleSaveWeb(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    setMessage(null);
    setError(null);
    try {
      const updated = await client.updateWebSettings({
        web_search_enabled: enabled,
        search_provider: provider,
        search_base_url: baseUrl.trim(),
        search_timeout_seconds: Number(searchTimeout),
        search_max_results: Number(maxResults),
        search_rate_limit_per_minute: Number(rateLimit),
        fetch_timeout_seconds: Number(fetchTimeout),
        fetch_max_bytes: Number(fetchMaxBytes),
        fetch_max_chars: Number(fetchMaxChars),
        ...(apiKey ? { api_key: apiKey } : {}),
      });
      setSettings(updated);
      setApiKey("");
      setMessage("联网设置已保存；API Key 已加密存储");
      useAppStore.setState({ alertMessage: "联网设置已保存" });
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    }
  }

  async function handleSaveInstructions(): Promise<void> {
    setSavingInstructions(true);
    setMessage(null);
    setError(null);
    try {
      const saved = await client.updateGlobalInstructions(instructions);
      setInstructionsPath(saved.path);
      setMessage("全局 AGENTS.md 已保存，将在下一次模型调用前生效");
      useAppStore.setState({ alertMessage: "全局 AGENTS.md 已保存" });
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setSavingInstructions(false);
    }
  }

  if (loading) {
    return <p className="hint">正在加载联网与指令配置...</p>;
  }

  return (
    <div className="settings-page">
      <h2>联网设置与全局指令</h2>
      <p className="hint">
        这里配置 <code>web_fetch</code> / <code>web_search</code> 的直接 HTTP 行为、搜索
        Provider（API Key 加密存储并脱敏）、限流与禁用开关，以及全局{" "}
        <code>AGENTS.md</code>。全局指令与工作区、嵌套目录及 Agent 自定义 instructions
        会在每次模型调用前重新读取（热更新）。
      </p>
      {message ? <p className="settings-message">{message}</p> : null}
      {error ? <p className="error">{error}</p> : null}

      <section className="settings-panel">
        <h3>Web 抓取与搜索</h3>
        <form className="settings-form" onSubmit={(event) => void handleSaveWeb(event)}>
          <label className="checkbox-option">
            <input
              type="checkbox"
              checked={enabled}
              onChange={(event) => setEnabled(event.target.checked)}
            />
            <span>启用 web_search（关闭后 web_fetch 仍可直接抓取 HTTP(S) 页面）</span>
          </label>
          <div className="form-row">
            <label>
              搜索 Provider
              <select value={provider} onChange={(event) => setProvider(event.target.value)}>
                {PROVIDERS.map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Provider Base URL（Tavily / SearXNG）
              <input
                value={baseUrl}
                onChange={(event) => setBaseUrl(event.target.value)}
                placeholder="例如 https://searx.example.com"
              />
            </label>
          </div>
          <label>
            API Key（{settings?.has_search_api_key ? "已保存，留空保持不变" : "未设置"}）
            <input
              type="password"
              value={apiKey}
              onChange={(event) => setApiKey(event.target.value)}
              placeholder={settings?.has_search_api_key ? "留空保持现有密钥" : "输入 Provider API Key"}
              autoComplete="off"
            />
          </label>
          <div className="form-row">
            <label>
              搜索超时（秒）
              <input
                type="number"
                min={1}
                max={120}
                value={searchTimeout}
                onChange={(event) => setSearchTimeout(event.target.value)}
              />
            </label>
            <label>
              默认结果数
              <input
                type="number"
                min={1}
                max={20}
                value={maxResults}
                onChange={(event) => setMaxResults(event.target.value)}
              />
            </label>
            <label>
              每分钟限流
              <input
                type="number"
                min={1}
                max={300}
                value={rateLimit}
                onChange={(event) => setRateLimit(event.target.value)}
              />
            </label>
          </div>
          <div className="form-row">
            <label>
              web_fetch 超时（秒）
              <input
                type="number"
                min={1}
                max={120}
                value={fetchTimeout}
                onChange={(event) => setFetchTimeout(event.target.value)}
              />
            </label>
            <label>
              最大下载字节
              <input
                type="number"
                min={1024}
                value={fetchMaxBytes}
                onChange={(event) => setFetchMaxBytes(event.target.value)}
              />
            </label>
            <label>
              最大返回字符
              <input
                type="number"
                min={1000}
                value={fetchMaxChars}
                onChange={(event) => setFetchMaxChars(event.target.value)}
              />
            </label>
          </div>
          <div className="modal-actions">
            <button type="submit">保存联网设置</button>
          </div>
        </form>
      </section>

      <section className="settings-panel">
        <div className="extension-panel-head">
          <h3>全局 AGENTS.md</h3>
          <small className="hint">{instructionsPath}</small>
        </div>
        <p className="hint">
          对所有 Agent 生效的全局指令；项目根目录及上层目录链的 AGENTS.md/CLAUDE.md 也会自动加载。
          未找到 AGENTS.md 时会回退到同目录的 CLAUDE.md。
        </p>
        <textarea
          rows={10}
          value={instructions}
          onChange={(event) => setInstructions(event.target.value)}
          placeholder="例如：全局编码约定、语言偏好..."
        />
        <div className="modal-actions">
          <button type="button" disabled={savingInstructions} onClick={() => void handleSaveInstructions()}>
            {savingInstructions ? "保存中..." : "保存全局 AGENTS.md"}
          </button>
        </div>
      </section>
    </div>
  );
}
