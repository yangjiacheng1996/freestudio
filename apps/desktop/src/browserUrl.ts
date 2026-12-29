export function normalizeBrowserUrl(raw: string): string {
  const value = raw.trim();
  if (!value) {
    throw new Error("请输入网址");
  }
  const hasScheme = /^[a-zA-Z][a-zA-Z\d+.-]*:\/\//.test(value);
  const candidate = hasScheme ? value : `http://${value}`;
  let parsed: URL;
  try {
    parsed = new URL(candidate);
  } catch {
    throw new Error("invalid URL");
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    throw new Error("only http/https URLs are allowed");
  }
  if (!parsed.hostname) {
    throw new Error("invalid URL");
  }
  return parsed.toString();
}
