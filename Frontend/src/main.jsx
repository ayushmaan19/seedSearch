import React, { useEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "";
const EXAMPLES = ["stripe.com", "hubspot.com", "notion.so", "linear.app"];
const TEMPLATES = ["growth", "problem", "social", "direct"];

const emptyRun = {
  run_id: "",
  seed_domain: "",
  template: "growth",
  status: "idle",
  logs: [],
  stats: { domains: null, contacts: null, emails: null, sent: null },
  contacts: [],
  error_message: null,
};

const previewContacts = [
  {
    first_name: "Sarah",
    last_name: "Chen",
    title: "CEO",
    company_domain: "acmepay.io",
    email: "s.chen@acmepay.io",
  },
  {
    first_name: "James",
    last_name: "Patel",
    title: "VP Sales",
    company_domain: "vertexpay.com",
    email: "j.patel@vertexpay.com",
  },
  {
    first_name: "Elena",
    last_name: "Avery",
    title: "CTO",
    company_domain: "streamfinance.co",
    email: "e.avery@streamfinance.co",
  },
];

function App() {
  const [domain, setDomain] = useState("");
  const [template, setTemplate] = useState("growth");
  const [view, setView] = useState("input");
  const [run, setRun] = useState(emptyRun);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const pollRef = useRef(null);

  const validDomain = domain.trim().length > 3 && domain.includes(".");
  const activeStage = getActiveStage(run.status, view);
  const contacts = run.contacts?.length ? run.contacts : previewContacts;
  const stats = normalizeStats(run, domain);
  const logs = useMemo(() => normalizeLogs(run, domain, template), [run, domain, template]);

  useEffect(() => {
    if (!run.run_id) return undefined;

    const shouldPoll = [
      "pending",
      "stage1_running",
      "stage2_running",
      "awaiting_approval",
      "stage3_running",
    ].includes(run.status);

    if (!shouldPoll) return undefined;

    pollRef.current = window.setInterval(() => {
      refreshRun(run.run_id, false);
    }, 1200);

    return () => window.clearInterval(pollRef.current);
  }, [run.run_id, run.status]);

  useEffect(() => {
    if (run.status === "awaiting_approval") setView("confirm");
    if (run.status === "completed") setView("complete");
    if (run.status === "failed") setView("confirm");
  }, [run.status]);

  async function request(path, options = {}) {
    const response = await fetch(`${API_BASE}${path}`, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });

    let data = null;
    try {
      data = await response.json();
    } catch {
      data = null;
    }

    if (!response.ok) {
      throw new Error(data?.detail || data?.message || `Request failed: ${response.status}`);
    }
    return data;
  }

  async function refreshRun(runId, showErrors = true) {
    try {
      const data = await request(`/api/run/${runId}`);
      setRun(data);
    } catch (err) {
      if (showErrors) setError(err.message);
    }
  }

  async function startRun(event) {
    event.preventDefault();
    if (!validDomain || busy) return;

    setBusy(true);
    setError("");
    setView("running");
    setRun({
      ...emptyRun,
      seed_domain: cleanDomain(domain),
      template,
      status: "pending",
      logs: [
        {
          id: 0,
          level: "system",
          message: `Starting pipeline · seed: ${cleanDomain(domain)} · template: ${template}`,
          time: new Date().toISOString(),
        },
      ],
    });

    try {
      const started = await request("/api/run", {
        method: "POST",
        body: JSON.stringify({ seed_domain: cleanDomain(domain), template }),
      });
      const data = await request(`/api/run/${started.run_id}`);
      setRun(data);
    } catch (err) {
      setRun((current) => ({ ...current, status: "failed", error_message: err.message }));
      setView("confirm");
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function confirmRun() {
    if (!run.run_id || run.status !== "awaiting_approval") return;
    setBusy(true);
    setError("");
    try {
      await request(`/api/run/${run.run_id}/confirm`, { method: "POST" });
      await refreshRun(run.run_id);
      setView("running");
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function abortRun() {
    if (!run.run_id || run.status !== "awaiting_approval") return;
    setBusy(true);
    setError("");
    try {
      await request(`/api/run/${run.run_id}/abort`, { method: "POST" });
      await refreshRun(run.run_id);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  function resetRun() {
    setView("input");
    setRun(emptyRun);
    setError("");
    setBusy(false);
  }

  return (
    <main className="shell">
      <section className="app">
        <Header activeStage={activeStage} />
        <Nav view={view} status={run.status} onSelect={setView} />

        {view === "input" && (
          <InputScreen
            domain={domain}
            setDomain={setDomain}
            template={template}
            setTemplate={setTemplate}
            validDomain={validDomain}
            busy={busy}
            error={error}
            onSubmit={startRun}
          />
        )}

        {view === "running" && (
          <RunningScreen run={run} stats={stats} contacts={contacts} logs={logs} activeStage={activeStage} />
        )}

        {view === "confirm" && (
          <ConfirmScreen
            run={run}
            stats={stats}
            contacts={contacts}
            logs={logs}
            error={error}
            busy={busy}
            onConfirm={confirmRun}
            onAbort={abortRun}
            onReset={resetRun}
          />
        )}

        {view === "complete" && <CompleteScreen stats={stats} seed={stats.seed} onReset={resetRun} />}
      </section>
    </main>
  );
}

function Header({ activeStage }) {
  const stages = ["APOLLO", "PROSPEO", "BREVO"];
  return (
    <header className="topbar">
      <div className="brand">
        <div className="brand-mark" aria-hidden="true">
          <svg viewBox="0 0 16 16" fill="none">
            <path d="M3 8h10M8 3l5 5-5 5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </div>
        <div>
          <div className="brand-name">
            Vocallabs <span>OutreachOS</span>
          </div>
          <div className="brand-sub">sourcing → enrichment → mailing</div>
        </div>
      </div>
      <div className="topbar-right">
        <div className="status-pill">
          <span className="pulse-dot" />
          all systems online
        </div>
        <div className="stage-track">
          {stages.map((stage, index) => {
            const number = index + 1;
            const className = number < activeStage ? "stage-pill done" : number === activeStage ? "stage-pill on" : "stage-pill";
            return (
              <span className={className} key={stage}>
                {stage}
              </span>
            );
          })}
        </div>
      </div>
    </header>
  );
}

function Nav({ view, status, onSelect }) {
  const tabs = [
    ["input", "01 · Input"],
    ["running", "02 · Running"],
    ["confirm", "03 · Confirm"],
    ["complete", "04 · Complete"],
  ];

  return (
    <nav className="nav-tabs">
      {tabs.map(([key, label]) => {
        const disabled = key !== "input" && status === "idle";
        return (
          <button className={`nav-tab ${view === key ? "cur" : ""}`} disabled={disabled} key={key} onClick={() => onSelect(key)}>
            {label}
          </button>
        );
      })}
    </nav>
  );
}

function InputScreen({ domain, setDomain, template, setTemplate, validDomain, busy, error, onSubmit }) {
  return (
    <form className="screen input-screen on" onSubmit={onSubmit}>
      <div className="input-wrap">
        <div className="eyebrow">step 1 of 1</div>
        <h1>Enter your best customer&apos;s domain</h1>
        <p>
          We&apos;ll find companies just like them, surface decision-makers, verify their emails, and send personalised outreach automatically.
        </p>

        <div className={`domain-box ${validDomain ? "valid" : ""}`}>
          <span>https://</span>
          <input
            value={domain}
            onChange={(event) => setDomain(event.target.value)}
            placeholder="yourbestcustomer.com"
            autoComplete="off"
            spellCheck="false"
          />
          {validDomain && <strong>✓</strong>}
        </div>

        <button className="run-btn" disabled={!validDomain || busy} type="submit">
          <span>▶</span>
          {busy ? "Starting..." : "Run Pipeline"}
        </button>

        <div className="example-row">
          <span>Try an example:</span>
          {EXAMPLES.map((item) => (
            <button type="button" key={item} onClick={() => setDomain(item)}>
              {item}
            </button>
          ))}
        </div>

        <div className="template-row">
          <span>email template:</span>
          {TEMPLATES.map((item) => (
            <button type="button" className={template === item ? "selected" : ""} key={item} onClick={() => setTemplate(item)}>
              {item}
            </button>
          ))}
        </div>

        {error && <div className="error-banner">{error}</div>}

        <div className="stage-cards">
          <StageCard number="01" name="Apollo.io" description="Lookalike company discovery" />
          <StageCard number="02" name="Prospeo" description="Decision-makers + emails" />
          <StageCard number="03" name="Review gate" description="You approve before send" />
          <StageCard number="04" name="Brevo" description="Personalised outreach sent" />
        </div>
      </div>
    </form>
  );
}

function StageCard({ number, name, description }) {
  return (
    <div className="stage-card">
      <span>{number}</span>
      <div>
        <strong>{name}</strong>
        <small>{description}</small>
      </div>
    </div>
  );
}

function RunningScreen({ run, stats, contacts, logs, activeStage }) {
  return (
    <section className="screen run-screen on">
      <ProgressPanel activeStage={activeStage} stats={stats} />
      <div className="log-area">
        <Terminal title="pipeline · live log" live logs={logs} status={run.status} />
      </div>
      <SideSummary stats={stats} contacts={contacts} variant="running" />
    </section>
  );
}

function ConfirmScreen({ run, stats, contacts, logs, error, busy, onConfirm, onAbort, onReset }) {
  const failed = run.status === "failed";
  const aborted = run.status === "aborted";
  const ready = run.status === "awaiting_approval";

  return (
    <section className="screen confirm-screen on">
      <div className="confirm-log">
        <Terminal title={failed ? "pipeline · error" : "pipeline · awaiting approval"} logs={logs} status={run.status} />
      </div>
      <aside className="confirm-side">
        <ContactsBox contacts={contacts} total={stats.emails || stats.contacts} />
        {failed && <StateCard tone="error" title="Pipeline failed" body={run.error_message || error || "Something stopped the run."} action="Run again" onAction={onReset} />}
        {aborted && <StateCard title="Run aborted" body="No emails were sent. You can start a new run when ready." action="Start new run" onAction={onReset} />}
        {ready && (
          <div className="gate">
            <div className="gate-top">
              <div className="gate-icon">⚡</div>
              <div className="gate-title">Ready to send</div>
            </div>
            <p>
              Pipeline found <strong>{stats.emails} verified contacts</strong>. Review the list, then confirm to fire personalised emails via Brevo.
            </p>
            <div className="gate-nums">
              <Metric value={stats.domains} label="companies" />
              <Metric value={stats.contacts} label="contacts" />
              <Metric value={stats.emails} label="to send" highlight />
            </div>
            <div className="gate-note">Cannot be undone. Emails send immediately on confirmation.</div>
            <div className="gate-actions">
              <button className="btn-confirm" disabled={busy} onClick={onConfirm}>
                ✓ Confirm &amp; Send {stats.emails} Emails
              </button>
              <button className="btn-abort" disabled={busy} onClick={onAbort}>
                ✕ Abort - don&apos;t send
              </button>
            </div>
          </div>
        )}
      </aside>
    </section>
  );
}

function CompleteScreen({ stats, seed, onReset }) {
  return (
    <section className="screen complete-screen on">
      <div className="done-ring">✓</div>
      <h2>Pipeline complete</h2>
      <p>
        <strong>{stats.sent} emails sent</strong> to decision-makers at companies similar to <span>{seed}</span>. Check your Brevo dashboard for delivery stats.
      </p>
      <div className="done-grid">
        <Metric value={stats.domains} label="companies" />
        <Metric value={stats.contacts} label="contacts" />
        <Metric value={stats.sent} label="emails sent" highlight />
      </div>
      <button className="reset-btn" onClick={onReset}>
        ← Run again with new domain
      </button>
    </section>
  );
}

function ProgressPanel({ activeStage, stats }) {
  const stages = [
    ["Apollo.io", "Stage 1"],
    ["Prospeo", "Stage 2"],
    ["Brevo", "Stage 3"],
  ];

  return (
    <aside className="progress-panel">
      <div className="panel-title">Pipeline Progress</div>
      <div className="progress-stages">
        {stages.map(([name, desc], index) => {
          const number = index + 1;
          const className = number < activeStage ? "progress-stage done" : number === activeStage ? "progress-stage active" : "progress-stage";
          return (
            <React.Fragment key={name}>
              <div className={className}>
                <div className="progress-icon">{number < activeStage ? "✓" : number === activeStage ? <span className="spinner" /> : number}</div>
                <div>
                  <strong>{name}</strong>
                  <small>{desc}</small>
                </div>
              </div>
              {number < stages.length && <div className={`progress-line ${number < activeStage ? "done" : ""}`} />}
            </React.Fragment>
          );
        })}
      </div>
      <div className="panel-stats">
        <StatRow label="seed" value={stats.seed || "pending"} />
        <StatRow label="companies" value={stats.domains} />
        <StatRow label="contacts" value={stats.contacts} />
        <StatRow label="emails" value={stats.emails} />
        <StatRow label="sent" value={stats.sent} green />
      </div>
    </aside>
  );
}

function SideSummary({ stats, contacts }) {
  return (
    <aside className="side-summary">
      <div className="stats-box">
        <div className="box-head">
          <span>Run Stats</span>
          <strong>{stats.seed}</strong>
        </div>
        <div className="stats-grid">
          <Metric value={stats.domains} label="companies" />
          <Metric value={stats.contacts} label="contacts" />
          <Metric value={stats.emails} label="emails" />
          <Metric value={stats.sent} label="sent" highlight />
        </div>
      </div>
      <ContactsBox contacts={contacts} total={stats.contacts || contacts.length} />
    </aside>
  );
}

function ContactsBox({ contacts, total }) {
  const display = contacts.slice(0, 3);
  const remaining = Math.max(0, (total || contacts.length) - display.length);

  return (
    <div className="contacts-box">
      <div className="box-head">
        <span>Contacts to mail</span>
        <strong>{total || contacts.length}</strong>
      </div>
      {display.map((contact, index) => (
        <ContactRow contact={contact} key={`${contact.email || contact.linkedin_url || contact.first_name}-${index}`} />
      ))}
      {remaining > 0 && <div className="more-row">+ {remaining} more contacts</div>}
    </div>
  );
}

function ContactRow({ contact }) {
  const name = `${contact.first_name || ""} ${contact.last_name || ""}`.trim() || "Unknown contact";
  const initials = name
    .split(" ")
    .map((part) => part[0])
    .join("")
    .slice(0, 2);

  return (
    <div className="contact-row">
      <div className="avatar">{initials}</div>
      <div>
        <strong>{name}</strong>
        <small>
          {contact.title || "Decision-maker"} · {contact.company_domain || "company"}
        </small>
        <em>{contact.email || "email pending"}</em>
      </div>
    </div>
  );
}

function Terminal({ title, logs, live = false, status }) {
  return (
    <div className="terminal">
      <div className="terminal-head">
        <div className="dots">
          <span style={{ background: "#ff5f57" }} />
          <span style={{ background: "#febc2e" }} />
          <span style={{ background: "#28c840" }} />
        </div>
        <span>{title}</span>
        {live && (
          <div className="live">
            <i />
            LIVE
          </div>
        )}
      </div>
      <div className="terminal-body">
        {logs.map((log, index) => (
          <LogLine log={log} key={log.id ?? index} />
        ))}
        {["pending", "stage1_running", "stage2_running", "stage3_running", "awaiting_approval"].includes(status) && <span className="cursor" />}
      </div>
    </div>
  );
}

function LogLine({ log }) {
  const level = normalizeLevel(log.level);
  return (
    <div className="log-line">
      <span className="log-time">{formatTime(log.time)}</span>
      <span className={`tag ${level.className}`}>{level.label}</span>
      <span className="log-message">{log.message}</span>
    </div>
  );
}

function Metric({ value, label, highlight = false }) {
  return (
    <div className={`metric ${highlight ? "highlight" : ""}`}>
      <strong>{value ?? "—"}</strong>
      <span>{label}</span>
    </div>
  );
}

function StatRow({ label, value, green = false }) {
  return (
    <div className="stat-row">
      <span>{label}</span>
      <strong className={green ? "green" : ""}>{value ?? "—"}</strong>
    </div>
  );
}

function StateCard({ tone = "neutral", title, body, action, onAction }) {
  return (
    <div className={`state-card ${tone}`}>
      <strong>{title}</strong>
      <p>{body}</p>
      <button className="reset-btn" onClick={onAction}>
        {action}
      </button>
    </div>
  );
}

function cleanDomain(value) {
  return value.trim().toLowerCase().replace("https://", "").replace("http://", "").replace("www.", "").split("/")[0];
}

function getActiveStage(status, view) {
  if (view === "input" || status === "idle") return 0;
  if (status === "stage1_running" || status === "pending") return 1;
  if (status === "stage2_running") return 2;
  if (["awaiting_approval", "stage3_running", "completed", "aborted"].includes(status) || view === "confirm" || view === "complete") return 3;
  return 0;
}

function normalizeStats(run, domain) {
  const contacts = run.contacts?.length || run.stats?.contacts;
  return {
    seed: run.seed_domain || cleanDomain(domain) || "stripe.com",
    domains: run.stats?.domains,
    contacts,
    emails: run.stats?.emails || contacts,
    sent: run.stats?.sent,
  };
}

function normalizeLogs(run, domain, template) {
  if (run.logs?.length) return run.logs;

  const seed = run.seed_domain || cleanDomain(domain) || "stripe.com";
  return [
    { id: 0, level: "system", message: `Pipeline ready · seed: ${seed} · template: ${template}`, time: new Date().toISOString() },
  ];
}

function normalizeLevel(level = "info") {
  const map = {
    system: ["SYS", "sys"],
    stage: ["STAGE", "stage"],
    ok: ["OK", "ok"],
    info: ["INFO", "info"],
    warn: ["WAIT", "warn"],
    error: ["ERR", "error"],
  };
  const [label, className] = map[level] || map.info;
  return { label, className };
}

function formatTime(value) {
  if (!value) return "--:--:--";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "--:--:--";
  return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });
}

createRoot(document.getElementById("root")).render(<App />);
