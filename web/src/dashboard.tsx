import { useState } from "react";
import {
  Activity,
  Layers,
  Timer,
  Coins,
  ArrowUpRight,
  Inbox,
  Radio,
} from "lucide-react";
import { labels, type State } from "./api";
export function Dashboard({
  data,
  hours,
  manage,
}: {
  data: State;
  hours: number;
  manage: () => void;
}) {
  const { totals: t, recent, series, start } = data.stats;
  const [metric, set] = useState<"requests" | "tokens">("requests");
  const bars = Array.from(
    { length: hours },
    (_, i) => series.find((r) => r.hour === start + i * 3600)?.[metric] || 0,
  );
  const max = Math.max(1, ...bars);
  const tick = (i: number) =>
    new Date((start + i * 3600) * 1000).toLocaleString(
      "en-US",
      hours > 24
        ? { weekday: "short" }
        : { hour: "2-digit", minute: "2-digit", hour12: false },
    );
  return (
    <>
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        {(
          [
            [Activity, "Requests", t.requests.toLocaleString()],
            [Layers, "Total tokens", (t.tokens || 0).toLocaleString()],
            [Coins, "Est. cost", "$" + (t.cost || 0).toFixed(4)],
            [
              Timer,
              "Avg. latency",
              t.requests ? Math.round(t.latency) + " ms" : "—",
            ],
          ] as const
        ).map(([Icon, name, value], i) => (
          <section key={name} className={"metric c" + i}>
            <span>
              <Icon size={17} />
              {name}
            </span>
            <strong>{value}</strong>
          </section>
        ))}
      </div>
      <div className="grid lg:grid-cols-[1.8fr_1fr] gap-5">
        <section>
          <div className="row">
            <h2>Usage over time</h2>
            <button
              className="soft"
              onClick={() => set(metric === "requests" ? "tokens" : "requests")}
            >
              {metric === "requests" ? "Requests" : "Tokens"} ↔
            </button>
          </div>
          <div className="chart">
            {[1, 0.75, 0.5, 0.25, 0].map((n) => (
              <div key={n} className="gridline">
                {+(max * n).toFixed(2)}
                <hr />
              </div>
            ))}
            <div className="bars">
              {bars.map((v, i) => (
                <div
                  key={i}
                  title={
                    new Date((start + i * 3600) * 1000).toLocaleString() +
                    " · " +
                    v +
                    " " +
                    metric
                  }
                >
                  <i style={{ height: (100 * v) / max + "%" }} />
                </div>
              ))}
            </div>
            {!t.requests && (
              <small>Usage will appear after your first request</small>
            )}
          </div>
          <div className="row ticks">
            {Array.from({ length: 5 }, (_, i) => (
              <span key={i}>{tick(Math.round(((hours - 1) * i) / 4))}</span>
            ))}
          </div>
        </section>
        <section>
          <div className="row">
            <h2>Providers</h2>
            <button onClick={manage} className="link">
              Manage <ArrowUpRight size={14} />
            </button>
          </div>
          {data.providers.map((p) => (
            <div key={p.name} className="row provider">
              <span>
                <Radio size={16} />
                {labels[p.name]}
              </span>
              <small className={p.enabled ? "good" : ""}>
                ● &nbsp;
                {p.enabled ? "Enabled" : p.configured ? "Disabled" : "No key"}
              </small>
            </div>
          ))}
        </section>
      </div>
      <section>
        <div className="row">
          <h2>Recent requests</h2>
          <small>
            {t.errors || 0} failed · {t.retries || 0} retries
          </small>
        </div>
        <div className="overflow-auto">
          <table>
            <thead>
              <tr>
                {[
                  "Time",
                  "Provider",
                  "Model",
                  "Tokens",
                  "Latency",
                  "Status",
                ].map((x) => (
                  <th key={x}>{x}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {recent.map((r, i) => (
                <tr key={i}>
                  <td>{new Date(r.ts * 1000).toLocaleTimeString()}</td>
                  <td>{labels[r.provider]}</td>
                  <td>{r.model}</td>
                  <td>{r.measured ? r.input + r.output : "—"}</td>
                  <td>{r.ms} ms</td>
                  <td className={r.status === 200 ? "good" : "bad"}>
                    {r.status}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!recent.length && (
          <div className="empty">
            <Inbox />
            No requests in this period
          </div>
        )}
        <small>
          Costs use your configured rates. {t.missing || 0} requests without
          token counts.
        </small>
      </section>
    </>
  );
}
