import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  LayoutDashboard,
  MessageSquare,
  Users,
  Network,
  Sun,
  Moon,
  LogOut,
  ArrowRight,
  ArrowUp,
  Square,
  RotateCcw,
  RefreshCw,
  AudioLines,
  KeyRound,
  BookOpen,
} from "lucide-react";
import "@fontsource-variable/inter";
import "./style.css";
import { authorize, generate, request, labels, type State } from "./api";
import { Dashboard } from "./dashboard";
import { Editors } from "./editors";

const tabs = ["Dashboard", "Playground", "Characters", "Providers"];
const icons = [LayoutDashboard, MessageSquare, Users, Network];
function Brand() {
  return (
    <div className="brand">
      <b>
        <AudioLines size={23} />
      </b>
      NeuroGateway
    </div>
  );
}
function Wave() {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 640 230"
      preserveAspectRatio="none"
      className="wave"
    >
      <defs>
        <linearGradient id="t">
          <stop stopColor="#52e6f4" />
          <stop offset=".52" stopColor="#9072ff" />
          <stop offset="1" stopColor="#ef88ff" />
        </linearGradient>
      </defs>
      {Array.from({ length: 44 }, (_, i) => (
        <path
          key={i}
          d={`M-5 ${136 + i} C155 ${140 - i * 5},174 ${-125 + i * 10},335 ${104 + i} S516 ${252 - i * 7},648 ${50 + i * 3}`}
          stroke="url(#t)"
          strokeOpacity={0.35 + i / 100}
          strokeWidth=".95"
          fill="none"
        />
      ))}
    </svg>
  );
}
function Playground({ data }: { data: State }) {
  const [model, choose] = useState("auto"),
    [cid, select] = useState(0),
    [text, type] = useState(""),
    [loading, busy] = useState(false),
    [error, set] = useState("");
  const [messages, show] = useState<
    { role: string; content: string; provider?: string }[]
  >([]);
  const session = useRef(crypto.randomUUID()),
    abort = useRef<AbortController | null>(null),
    end = useRef<HTMLDivElement>(null);
  useEffect(() => () => abort.current?.abort(), []);
  useEffect(() => {
    end.current?.scrollIntoView();
  }, [messages, error]);
  const character = data.characters.find((c) => c.id === cid);
  function reset() {
    session.current = crypto.randomUUID();
    show([]);
    set("");
  }
  async function send() {
    if (loading || !text.trim()) return;
    busy(true);
    set("");
    type("");
    const question = { role: "user", content: text };
    const history = [...messages, question];
    show(history);
    abort.current = new AbortController();
    try {
      await generate(
        {
          model,
          stream: true,
          character: cid || undefined,
          session: character?.turns ? session.current : undefined,
          messages: character?.turns
            ? [question]
            : history
                .slice(-31)
                .map((m) => ({ role: m.role, content: m.content })),
        },
        abort.current.signal,
        (content, provider) =>
          show([...history, { role: "assistant", content, provider }]),
      );
    } catch (e) {
      set(abort.current.signal.aborted ? "Generation stopped" : String(e));
    } finally {
      busy(false);
    }
  }
  return (
    <section className="chat">
      <div className="flex flex-wrap gap-3">
        <select
          aria-label="Model"
          disabled={loading}
          value={model}
          onChange={(e) => choose(e.target.value)}
        >
          <option value="auto">Auto routing</option>
          {data.providers
            .filter((p) => p.enabled)
            .map((p) => (
              <option value={p.name} key={p.name}>
                {labels[p.name]} · {p.model}
              </option>
            ))}
        </select>
        <select
          aria-label="Character"
          value={cid}
          disabled={loading}
          onChange={(e) => {
            select(Number(e.target.value));
            reset();
          }}
        >
          <option value={0}>No character</option>
          {data.characters.map((c) => (
            <option value={c.id} key={c.id}>
              {c.name}
            </option>
          ))}
        </select>
        <button className="ml-auto" disabled={loading} onClick={reset}>
          <RotateCcw size={15} />
          New chat
        </button>
      </div>
      <div className="overflow-auto grow py-5">
        {messages.length === 0 && (
          <div className="empty h-full">
            <Wave />
            <h2>{character?.name || "Start a conversation"}</h2>
            <p>
              {character?.turns
                ? "Session memory enabled"
                : "Choose a model or let the gateway route your message."}
            </p>
          </div>
        )}
        {messages.map((m, i) => (
          <article key={i}>
            <strong>
              {m.role === "user" ? "You" : character?.name || "Assistant"}{" "}
              <small>{m.provider}</small>
            </strong>
            <div>{m.content}</div>
          </article>
        ))}
        {loading && <small>Generating…</small>}
        {error && <p role="alert">{error}</p>}
        <div ref={end} />
      </div>
      <div className="row composer">
        <textarea
          aria-label="Message"
          value={text}
          onChange={(e) => type(e.target.value)}
          onKeyDown={(e) => {
            if (
              e.key === "Enter" &&
              !e.shiftKey &&
              !e.nativeEvent.isComposing
            ) {
              e.preventDefault();
              void send();
            }
          }}
          placeholder="Message the model…"
        />
        <button
          className="primary"
          aria-label={loading ? "Stop" : "Send"}
          onClick={() => (loading ? abort.current?.abort() : send())}
        >
          {loading ? <Square size={17} /> : <ArrowUp size={18} />}
        </button>
      </div>
    </section>
  );
}
function App() {
  const [data, display] = useState<State | null>(null),
    [tab, move] = useState(0),
    [hours, range] = useState(24),
    [error, set] = useState(""),
    [light, theme] = useState(localStorage.theme === "light");
  const sequence = useRef(0);
  useEffect(() => {
    document.documentElement.classList.toggle("light", light);
    localStorage.theme = light ? "light" : "dark";
  }, [light]);
  async function refresh(h = hours) {
    const id = ++sequence.current;
    try {
      const next = await (await request("/admin/state?hours=" + h)).json();
      if (sequence.current === id) {
        display(next);
        range(h);
        set("");
      }
    } catch (e) {
      set(String(e));
      throw e;
    }
  }
  function load(h = hours) {
    refresh(h).catch(() => {});
  }
  const toggle = (
    <button aria-label="Switch theme" onClick={() => theme(!light)}>
      {light ? <Moon size={18} /> : <Sun size={18} />}
    </button>
  );
  if (!data)
    return (
      <main className="login">
        <div className="absolute right-6 top-6">{toggle}</div>
        <section>
          <div className="art">
            <Brand />
            <Wave />
          </div>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              authorize(
                String(new FormData(e.currentTarget).get("token")).trim(),
              );
              load();
            }}
          >
            <h1>Gateway console</h1>
            <p>Enter your admin token to manage this gateway.</p>
            <label>
              <span>
                <KeyRound size={15} />
                Admin token
              </span>
              <input
                name="token"
                autoComplete="current-password"
                type="password"
                placeholder="NG_ADMIN"
                required
              />
            </label>
            {error && <p role="alert">{error}</p>}
            <button className="primary">
              Open console <ArrowRight size={17} />
            </button>
            <small>Stored in memory only. Reload to sign out.</small>
          </form>
        </section>
      </main>
    );
  return (
    <div className="shell">
      <aside>
        <Brand />
        <small>WORKSPACE</small>
        <nav>
          {tabs.map((name, i) => {
            const Icon = icons[i];
            return (
              <button
                key={i}
                className={tab === i ? "active" : ""}
                onClick={() => {
                  move(i);
                  load();
                }}
              >
                <Icon size={18} />
                {name}
              </button>
            );
          })}
        </nav>
        <footer>
          <a
            href="https://github.com/EndiRecCode/Neurogateway#readme"
            target="_blank"
            rel="noreferrer"
          >
            <BookOpen size={16} />
            Documentation
          </a>
          <small>NeuroGateway · v0.1.0</small>
        </footer>
      </aside>
      <div className="min-w-0">
        <header className="row">
          <span className="good">
            <i />
            Gateway online
          </span>
          <div className="flex gap-2">
            {toggle}
            <button
              aria-label="Sign out"
              onClick={() => {
                sequence.current++;
                authorize("");
                display(null);
                move(0);
                set("");
              }}
            >
              <LogOut size={17} />
            </button>
          </div>
        </header>
        <main>
          <div className="row flex-wrap">
            <h1>{tabs[tab]}</h1>
            {tab === 0 && (
              <div className="flex gap-2">
                <select
                  aria-label="Period"
                  value={hours}
                  onChange={(e) => load(+e.target.value)}
                >
                  <option value={24}>Last 24 hours</option>
                  <option value={168}>Last 7 days</option>
                </select>
                <button aria-label="Refresh" onClick={() => load()}>
                  <RefreshCw size={15} />
                </button>
              </div>
            )}
          </div>
          {error && <p role="alert">{error}</p>}
          {tab === 0 ? (
            <Dashboard data={data} hours={hours} manage={() => move(3)} />
          ) : tab === 1 ? (
            <Playground data={data} />
          ) : (
            <Editors
              key={tab}
              providers={tab === 3 ? data.providers : undefined}
              characters={data.characters}
              refresh={refresh}
            />
          )}
        </main>
      </div>
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
