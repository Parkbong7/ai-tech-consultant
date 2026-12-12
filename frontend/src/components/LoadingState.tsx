interface LoadingStateProps {
  lines?: number;
  label?: string;
}

export function LoadingState({ lines = 3, label = "Loading..." }: LoadingStateProps) {
  return (
    <div className="card" aria-busy="true" aria-label={label}>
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
