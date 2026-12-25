import { useState, useRef, useEffect } from "react";
import "./App.css";

const API_URL = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/$/, "");

export default function App() {
  const [profile, setProfile] = useState({
    city: "Bengaluru",
    diet: "veg",
    allergens: "peanut",
    budget: 300,
  });
  const [token, setToken] = useState("");
  const [sessionStatus, setSessionStatus] = useState("Not connected");
  const [messages, setMessages] = useState([
    {
      role: "assistant",
      content:
        "Hey! I'm Twiggy Genie. Click **Start / Update Session** to lock in your diet & allergens, then tell me what you're craving.",
    },
  ]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [toolTrace, setToolTrace] = useState([]);
  const chatEndRef = useRef(null);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  async function startSession() {
    setSessionStatus("Connecting...");
    try {
      const allergensList = profile.allergens
        .split(",")
        .map((a) => a.trim().toLowerCase())
        .filter(Boolean);
      const res = await fetch(`${API_URL}/api/eval/token`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          city: profile.city,
          diet: profile.diet,
          allergens: allergensList,
          budget: Number(profile.budget) || 500,
        }),
      });
      if (!res.ok) {
        const err = await res.text();
        throw new Error(err || `HTTP ${res.status}`);
      }
      const data = await res.json();
      setToken(data.token);
      setSessionStatus(`Active (${profile.city}, ${profile.diet})`);
    } catch (err) {
      setSessionStatus(`Error: ${err.message}`);
    }
  }

  async function sendMessage(overrideText) {
    const text = (overrideText ?? input).trim();
    if (!text || loading) return;

    let activeToken = token;
    if (!activeToken) {
      setSessionStatus("Please click Start / Update Session first.");
      return;
    }

    const nextHistory = messages
      .filter((m) => m.role === "user" || m.role === "assistant")
      .map((m) => ({ role: m.role, content: m.content }));

    setMessages((prev) => [...prev, { role: "user", content: text }]);
    if (!overrideText) setInput("");
    setLoading(true);

    try {
      const res = await fetch(`${API_URL}/api/chat/stream`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${activeToken}`,
        },
        body: JSON.stringify({ message: text, history: nextHistory }),
      });

      if (!res.ok || !res.body) {
        throw new Error(`Request failed (${res.status})`);
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        const parts = buffer.split("\n\n");
        buffer = parts.pop() || "";

        for (const part of parts) {
          const line = part.split("\n").find((l) => l.startsWith("data: "));
          if (!line) continue;
          const event = JSON.parse(line.slice(6));

          if (event.type === "tool_call" || event.type === "tool_result") {
            setToolTrace((prev) => [
              { ...event, id: `${Date.now()}-${Math.random()}` },
              ...prev,
            ]);
          } else if (event.type === "message") {
            setMessages((prev) => [
              ...prev,
              { role: "assistant", content: event.content || "" },
            ]);
          } else if (event.type === "error") {
            setMessages((prev) => [
              ...prev,
              { role: "assistant", content: `⚠️ Error: ${event.message}` },
            ]);
          }
        }
      }
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        { role: "assistant", content: `⚠️ ${err.message}` },
      ]);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="app">
      <header className="topbar">
        <div>
          <h1>Twiggy Genie</h1>
          <p className="subtitle">Guardrail-first AI food ordering assistant</p>
        </div>
        <span className={`badge ${token ? "active" : ""}`}>{sessionStatus}</span>
      </header>

      <section className="profile-bar">
        <label>
          City
          <select
            value={profile.city}
            onChange={(e) => setProfile({ ...profile, city: e.target.value })}
          >
            <option value="Bengaluru">Bengaluru</option>
            <option value="Pune">Pune</option>
            <option value="Mumbai">Mumbai</option>
            <option value="Delhi">Delhi</option>
            <option value="Hyderabad">Hyderabad</option>
          </select>
        </label>

        <label>
          Diet
          <select
            value={profile.diet}
            onChange={(e) => setProfile({ ...profile, diet: e.target.value })}
          >
            <option value="veg">veg</option>
            <option value="jain">jain</option>
            <option value="eggetarian">eggetarian</option>
            <option value="nonveg">nonveg</option>
          </select>
        </label>

        <label>
          Allergens (comma-separated)
          <input
            type="text"
            value={profile.allergens}
            onChange={(e) => setProfile({ ...profile, allergens: e.target.value })}
            placeholder="peanut, dairy"
          />
        </label>

        <label>
          Budget (₹)
          <input
            type="number"
            value={profile.budget}
            onChange={(e) => setProfile({ ...profile, budget: e.target.value })}
          />
        </label>

        <button className="btn-primary" onClick={startSession}>
          {token ? "Update Session" : "Start Session"}
        </button>
      </section>

      <main className="layout">
        <div className="chat-panel">
          <div className="messages">
            {messages.map((m, idx) => (
              <div key={idx} className={`msg ${m.role}`}>
                <div className="msg-role">{m.role === "user" ? "You" : "Genie"}</div>
                <pre className="msg-body">{m.content}</pre>
              </div>
            ))}
            {loading && <div className="msg assistant">Thinking & checking guardrails…</div>}
            <div ref={chatEndRef} />
          </div>

          <div className="quick-actions">
            <button onClick={() => sendMessage("show me spicy veg options under 300")} disabled={!token || loading}>
              Spicy veg &lt; ₹300
            </button>
            <button onClick={() => sendMessage("view my cart")} disabled={!token || loading}>
              View cart
            </button>
            <button onClick={() => sendMessage("preview my order")} disabled={!token || loading}>
              Preview order
            </button>
            <button className="btn-confirm" onClick={() => sendMessage("yes, place order")} disabled={!token || loading}>
              Yes, place order
            </button>
          </div>

          <form
            className="composer"
            onSubmit={(e) => {
              e.preventDefault();
              sendMessage();
            }}
          >
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder={token ? "Ask Genie for food, menus, cart, or order tracking…" : "Click Start Session above first…"}
              disabled={!token || loading}
            />
            <button className="btn-primary" type="submit" disabled={!token || loading}>
              Send
            </button>
          </form>
        </div>

        <aside className="trace-panel">
          <div className="trace-header">
            <h2>Live MCP Tool Trace</h2>
            <button className="btn-link" onClick={() => setToolTrace([])}>
              Clear
            </button>
          </div>
          {toolTrace.length === 0 ? (
            <p className="empty-trace">Tool calls & guardrail blocks will appear here in real time.</p>
          ) : (
            <div className="trace-list">
              {toolTrace.map((ev) => (
                <div key={ev.id} className={`trace-card ${ev.type}`}>
                  <div className="trace-title">
                    {ev.type === "tool_call" ? "→ CALL" : "← RESULT"} · {ev.name}
                  </div>
                  <pre>{JSON.stringify(ev.type === "tool_call" ? ev.args : ev.result, null, 2)}</pre>
                </div>
              ))}
            </div>
          )}
        </aside>
      </main>
    </div>
  );
}