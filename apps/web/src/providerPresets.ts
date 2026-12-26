import anthropicLogo from "./assets/providers/anthropic.svg";
import deepseekLogo from "./assets/providers/deepseek.svg";
import doubaoLogo from "./assets/providers/doubao.svg";
import geminiLogo from "./assets/providers/gemini.svg";
import groqLogo from "./assets/providers/groq.svg";
import hunyuanLogo from "./assets/providers/hunyuan.svg";
import lmstudioLogo from "./assets/providers/lmstudio.svg";
import minimaxLogo from "./assets/providers/minimax.svg";
import mistralLogo from "./assets/providers/mistral.svg";
import moonshotLogo from "./assets/providers/moonshot.svg";
import ollamaLogo from "./assets/providers/ollama.svg";
import openaiLogo from "./assets/providers/openai.svg";
import openrouterLogo from "./assets/providers/openrouter.svg";
import perplexityLogo from "./assets/providers/perplexity.svg";
import qwenLogo from "./assets/providers/qwen.svg";
import siliconflowLogo from "./assets/providers/siliconflow.svg";
import togetherLogo from "./assets/providers/together.svg";
import vllmLogo from "./assets/providers/vllm.svg";
import xaiLogo from "./assets/providers/xai.svg";
import zhipuLogo from "./assets/providers/zhipu.svg";

export type ProviderCategory = "domestic" | "global" | "local";

export interface ProviderPreset {
  id: string;
  name: string;
  baseUrl: string;
  isLocal: boolean;
  category: ProviderCategory;
  logo: string;
}

export const PROVIDER_CATEGORIES: Array<{ id: ProviderCategory; label: string }> = [
  { id: "domestic", label: "国内常用" },
  { id: "global", label: "国外常用" },
  { id: "local", label: "本地部署" },
];

export const PROVIDER_PRESETS: ProviderPreset[] = [
  {
    id: "deepseek",
    name: "DeepSeek",
    baseUrl: "https://api.deepseek.com/v1",
    isLocal: false,
    category: "domestic",
    logo: deepseekLogo,
  },
  {
    id: "qwen",
    name: "通义千问",
    baseUrl: "https://dashscope.aliyuncs.com/compatible-mode/v1",
    isLocal: false,
    category: "domestic",
    logo: qwenLogo,
  },
  {
    id: "moonshot",
    name: "Kimi",
    baseUrl: "https://api.moonshot.cn/v1",
    isLocal: false,
    category: "domestic",
    logo: moonshotLogo,
  },
  {
    id: "minimax",
    name: "MiniMax",
    baseUrl: "https://api.minimaxi.com/v1",
    isLocal: false,
    category: "domestic",
    logo: minimaxLogo,
  },
  {
    id: "zhipu",
    name: "智谱 GLM",
    baseUrl: "https://open.bigmodel.cn/api/paas/v4",
    isLocal: false,
    category: "domestic",
    logo: zhipuLogo,
  },
  {
    id: "doubao",
    name: "豆包（火山方舟）",
    baseUrl: "https://ark.cn-beijing.volces.com/api/v3",
    isLocal: false,
    category: "domestic",
    logo: doubaoLogo,
  },
  {
    id: "siliconflow",
    name: "硅基流动",
    baseUrl: "https://api.siliconflow.cn/v1",
    isLocal: false,
    category: "domestic",
    logo: siliconflowLogo,
  },
  {
    id: "hunyuan",
    name: "腾讯混元",
    baseUrl: "https://api.hunyuan.cloud.tencent.com/v1",
    isLocal: false,
    category: "domestic",
    logo: hunyuanLogo,
  },
  {
    id: "openai",
    name: "OpenAI",
    baseUrl: "https://api.openai.com/v1",
    isLocal: false,
    category: "global",
    logo: openaiLogo,
  },
  {
    id: "anthropic",
    name: "Anthropic",
    baseUrl: "https://api.anthropic.com/v1",
    isLocal: false,
    category: "global",
    logo: anthropicLogo,
  },
  {
    id: "gemini",
    name: "Google Gemini",
    baseUrl: "https://generativelanguage.googleapis.com/v1beta/openai",
    isLocal: false,
    category: "global",
    logo: geminiLogo,
  },
  {
    id: "openrouter",
    name: "OpenRouter",
    baseUrl: "https://openrouter.ai/api/v1",
    isLocal: false,
    category: "global",
    logo: openrouterLogo,
  },
  {
    id: "groq",
    name: "Groq",
    baseUrl: "https://api.groq.com/openai/v1",
    isLocal: false,
    category: "global",
    logo: groqLogo,
  },
  {
    id: "mistral",
    name: "Mistral AI",
    baseUrl: "https://api.mistral.ai/v1",
    isLocal: false,
    category: "global",
    logo: mistralLogo,
  },
  {
    id: "xai",
    name: "xAI",
    baseUrl: "https://api.x.ai/v1",
    isLocal: false,
    category: "global",
    logo: xaiLogo,
  },
  {
    id: "together",
    name: "Together AI",
    baseUrl: "https://api.together.xyz/v1",
    isLocal: false,
    category: "global",
    logo: togetherLogo,
  },
  {
    id: "perplexity",
    name: "Perplexity",
    baseUrl: "https://api.perplexity.ai",
    isLocal: false,
    category: "global",
    logo: perplexityLogo,
  },
  {
    id: "ollama",
    name: "Ollama",
    baseUrl: "http://127.0.0.1:11434/v1",
    isLocal: true,
    category: "local",
    logo: ollamaLogo,
  },
  {
    id: "lmstudio",
    name: "LM Studio",
    baseUrl: "http://127.0.0.1:1234/v1",
    isLocal: true,
    category: "local",
    logo: lmstudioLogo,
  },
  {
    id: "vllm",
    name: "vLLM",
    baseUrl: "http://127.0.0.1:8000/v1",
    isLocal: true,
    category: "local",
    logo: vllmLogo,
  },
];

export function normalizePresetUrl(url: string): string {
  return url.trim().replace(/\/+$/, "").toLowerCase();
}

export function findPresetByBaseUrl(baseUrl: string): ProviderPreset | undefined {
  if (!baseUrl.trim()) {
    return undefined;
  }
  const normalized = normalizePresetUrl(baseUrl);
  const exact = PROVIDER_PRESETS.find((preset) => normalizePresetUrl(preset.baseUrl) === normalized);
  if (exact) {
    return exact;
  }
  // Older configs may omit the /v1 suffix (or add one); match on origin + path prefix.
  return PROVIDER_PRESETS.find((preset) => {
    const candidate = normalizePresetUrl(preset.baseUrl);
    const shorter = candidate.length <= normalized.length ? candidate : normalized;
    const longer = candidate.length <= normalized.length ? normalized : candidate;
    return shorter.startsWith("http") && longer.startsWith(shorter.replace(/\/v\d+(\.\d+)?$/, ""));
  });
}
