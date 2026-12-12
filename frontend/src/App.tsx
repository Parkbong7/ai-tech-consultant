import { useState } from "react";
import { KnowledgePage } from "./pages/KnowledgePage";
import { InboxPage } from "./pages/InboxPage";
import { ScopePage } from "./pages/ScopePage";

type Tab = "knowledge" | "inbox" | "scope";

export function App() {
  const [tab, setTab] = useState<Tab>("knowledge");

  return (
    <main style={{ fontFamily: "system-ui, sans-serif", maxWidth: 880, margin: "2rem auto", padding: "0 1rem" }}>
      <h1>AI Tech Consultant</h1>
      <nav style={{ display: "flex", gap: "0.5rem", marginBottom: "1.5rem" }}>
        <button onClick={() => setTab("knowledge")}>Knowledge Brain</button>
        <button onClick={() => setTab("inbox")}>Inbox Agent</button>
        <button onClick={() => setTab("scope")}>Meeting-to-Scope</button>
      </nav>
      {tab === "knowledge" && <KnowledgePage />}
      {tab === "inbox" && <InboxPage />}
      {tab === "scope" && <ScopePage />}
    </main>
  );
}
