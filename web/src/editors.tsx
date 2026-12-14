import { useState } from "react";
import { Plus, Trash2, Fingerprint, KeyRound } from "lucide-react";
import { labels, request, type Character, type Provider } from "./api";
type Refresh = () => Promise<void>;
function Editor({
  p,
  c,
  refresh,
  close,
}: {
  p?: Provider;
  c?: Character;
  refresh: Refresh;
  close: () => void;
}) {
  const [error, set] = useState("");
  const [saving, busy] = useState(false);
  const url = p
    ? "/admin/providers/" + p.name
    : "/admin/characters" + (c?.id ? "/" + c.id : "");
  async function save(method: string, body?: unknown, suffix = "") {
    busy(true);
    try {
      await request(url + suffix, method, body);
      await refresh();
      close();
    } catch (e) {
      set(String(e));
    } finally {
      busy(false);
    }
  }
  return (
    <section>
      <div className="row">
        <h2>{p ? labels[p.name] : c?.name || "New character"}</h2>
        <button onClick={close}>Cancel</button>
      </div>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          const f = new FormData(event.currentTarget);
          if (p)
            void save("PUT", {
              model: f.get("model"),
              enabled: f.has("enabled"),
              priority: Number(f.get("priority")),
              key: f.has("remove") ? "" : f.get("key") || null,
              input_price: Number(f.get("input")),
              output_price: Number(f.get("output")),
            });
          else void save(c?.id ? "PUT" : "POST", Object.fromEntries(f));
        }}
      >
        {p ? (
          <>
            <label>
              Model ID
              <input required name="model" defaultValue={p.model} />
            </label>
            <div className="grid sm:grid-cols-3 gap-3">
              {(
                [
                  ["Priority (1 first)", "priority", p.priority],
                  ["Input USD / 1M", "input", p.input_price],
                  ["Output USD / 1M", "output", p.output_price],
                ] as const
              ).map(([title, k, v]) => (
                <label key={k}>
                  {title}
                  <input
                    type="number"
                    step={k === "priority" ? 1 : "any"}
                    min={k === "priority" ? 1 : 0}
                    max={k === "priority" ? 99 : 100000}
                    required
                    name={k}
                    defaultValue={v}
                  />
                </label>
              ))}
            </div>
            {p.name !== "ollama" && (
              <>
                <label>
                  API key
                  <input
                    name="key"
                    type="password"
                    autoComplete="new-password"
                    placeholder={
                      p.configured
                        ? "Leave blank to keep current key"
                        : "Paste provider key"
                    }
                  />
                </label>
                {p.configured && (
                  <label>
                    <input type="checkbox" name="remove" /> Remove key (disable
                    first)
                  </label>
                )}
              </>
            )}
            <label>
              <input
                name="enabled"
                type="checkbox"
                defaultChecked={p.enabled}
              />{" "}
              Enabled for auto routing and direct requests
            </label>
          </>
        ) : (
          <>
            <label>
              Name
              <input
                name="name"
                required
                maxLength={60}
                defaultValue={c?.name}
              />
            </label>
            <label>
              Personality
              <textarea
                name="personality"
                placeholder="Voice, style and mannerisms"
                defaultValue={c?.personality}
              />
            </label>
            <label>
              System prompt
              <textarea rows={4} name="prompt" defaultValue={c?.prompt} />
            </label>
            <label>
              Persistent memory
              <textarea
                name="memory"
                placeholder="Facts to include in every conversation"
                defaultValue={c?.memory}
              />
            </label>
            <label>
              Remember recent exchanges per session (0–20)
              <input
                type="number"
                name="turns"
                required
                min={0}
                max={20}
                defaultValue={c?.turns || 0}
              />
            </label>
            <small>
              Zero clears all saved conversations for this character. Memory is
              stored locally in plain text.
            </small>
          </>
        )}
        {error && <p role="alert">{error}</p>}
        <div className="flex flex-wrap gap-3">
          <button disabled={saving} className="primary">
            Save changes
          </button>
          {!!c?.id && (
            <>
              <button
                type="button"
                onClick={() =>
                  confirm("Forget all sessions?") &&
                  save("DELETE", undefined, "/memory")
                }
              >
                Clear sessions
              </button>
              <button
                type="button"
                className="bad"
                onClick={() =>
                  confirm("Delete character and memory?") && save("DELETE")
                }
              >
                <Trash2 size={16} />
                Delete
              </button>
            </>
          )}
        </div>
      </form>
    </section>
  );
}
export function Editors({
  providers,
  characters,
  refresh,
}: {
  providers?: Provider[];
  characters: Character[];
  refresh: Refresh;
}) {
  const [edit, select] = useState<{ p?: Provider; c?: Character } | null>(null);
  if (edit)
    return <Editor {...edit} refresh={refresh} close={() => select(null)} />;
  return providers ? (
    <>
      <p>
        Auto tries enabled providers in priority order. Your prompt and memory
        may reach any of them.
      </p>
      {providers.map((p) => (
        <section className="row flex-wrap" key={p.name}>
          <div className="flex items-center gap-4 min-w-0">
            <KeyRound />
            <div className="min-w-0">
              <h2>
                {labels[p.name]} <small> · Priority {p.priority}</small>
              </h2>
              <p className="break-all">{p.model}</p>
            </div>
          </div>
          <div className="flex items-center gap-4">
            <small className={p.enabled ? "good" : ""}>
              {p.enabled ? "Enabled" : p.configured ? "Disabled" : "No key"}
            </small>
            <button onClick={() => select({ p })}>Configure</button>
          </div>
        </section>
      ))}
    </>
  ) : (
    <>
      <div className="row flex-wrap">
        <p>Define a voice and memory for each persona.</p>
        <button className="primary" onClick={() => select({})}>
          <Plus size={16} />
          New character
        </button>
      </div>
      {characters.map((c) => (
        <section key={c.id} className="row">
          <div className="min-w-0">
            <h2 className="break-all">
              {c.name} <small>#{c.id}</small>
            </h2>
            <p className="truncate">{c.personality || "No personality set"}</p>
            <small>{c.turns} saved turns per session</small>
          </div>
          <button onClick={() => select({ c })}>Edit</button>
        </section>
      ))}
      {!characters.length && (
        <section className="empty">
          <Fingerprint />
          Create a character to use in Playground or via API.
        </section>
      )}
    </>
  );
}
