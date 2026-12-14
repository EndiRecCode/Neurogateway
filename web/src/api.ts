export type Provider = {
  name: string;
  configured: boolean;
  enabled: boolean;
  model: string;
  priority: number;
  input_price: number;
  output_price: number;
};
export type Character = {
  id: number;
  name: string;
  prompt: string;
  memory: string;
  personality: string;
  turns: number;
};
export type State = {
  providers: Provider[];
  characters: Character[];
  stats: {
    start: number;
    series: { hour: number; requests: number; tokens: number }[];
    totals: {
      requests: number;
      tokens: number;
      cost: number;
      latency: number;
      missing: number;
      retries: number;
      errors: number;
    };
    recent: {
      ts: number;
      provider: string;
      model: string;
      input: number;
      output: number;
      status: number;
      ms: number;
      attempts: number;
      measured: number;
    }[];
  };
};
export const labels: Record<string, string> = {
  groq: "Groq",
  fireworks: "Fireworks AI",
  openrouter: "OpenRouter",
  ollama: "Ollama",
};
export let token = "";
export function authorize(value: string) {
  token = value;
}
export async function request(
  url: string,
  method = "GET",
  body?: unknown,
  signal?: AbortSignal,
) {
  const r = await fetch(url, {
    method,
    signal,
    headers: {
      Authorization: "Bearer " + token,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(body),
  });
  if (!r.ok) throw Error((await r.json()).error.message);
  return r;
}
export async function generate(
  body: unknown,
  signal: AbortSignal,
  onText: (text: string, provider: string) => void,
) {
  const r = await request("/v1/chat/completions", "POST", body, signal);
  const reader = r.body!.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "",
    text = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) throw Error("Connection interrupted");
      buffer += value;
      const lines = buffer.split("\n");
      buffer = lines.pop()!;
      for (const line of lines) {
        if (!line.startsWith("data:")) continue;
        const payload = line.slice(5).trim();
        if (payload === "[DONE]") return;
        const data = JSON.parse(payload);
        if (data.error) throw Error(data.error.message);
        text += data.choices[0]?.delta?.content || "";
        onText(text, labels[r.headers.get("x-neuro-provider")!]);
      }
    }
  } finally {
    reader.releaseLock();
  }
}
