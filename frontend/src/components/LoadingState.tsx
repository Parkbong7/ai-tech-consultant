import { useEffect, useState } from "react";

interface LoadingStateProps {
  lines?: number;
  label?: string;
  detail?: string;
}

export function LoadingState({
  lines = 3,
  label = "Loading...",
  detail,
}: LoadingStateProps) {
  const [elapsedMs, setElapsedMs] = useState(0);

  useEffect(() => {
    setElapsedMs(0);
    const startedAt = Date.now();
    const timer = globalThis.setInterval(() => {
      setElapsedMs(Date.now() - startedAt);
    }, 500);
    return () => globalThis.clearInterval(timer);
  }, [label, detail]);

  return (
    <div className="card" aria-busy="true" aria-label={label}>
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          gap: "0.75rem",
          marginBottom: "0.75rem",
          flexWrap: "wrap",
        }}
      >
        <div>
          <div style={{ fontWeight: 600, fontSize: "0.95rem" }}>{label}</div>
          {detail && (
            <div className="muted" style={{ fontSize: "0.84rem", marginTop: "0.15rem" }}>
              {detail}
            </div>
          )}
        </div>
        <span className="badge badge-violet">
          {(elapsedMs / 1000).toFixed(1)}s elapsed
        </span>
      </div>
      <div style={{ display: "flex", flexDirection: "column", gap: "0.65rem" }}>
        {Array.from({ length: lines }).map((_, idx) => (
          <div
            key={idx}
            className="skeleton"
            style={{ width: idx === lines - 1 ? "62%" : "100%" }}
          />
        ))}
      </div>
    </div>
  );
}
