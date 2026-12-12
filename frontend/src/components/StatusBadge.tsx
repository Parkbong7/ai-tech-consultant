export type BadgeVariant = "ok" | "warn" | "err" | "violet" | "neutral";

interface StatusBadgeProps {
  variant: BadgeVariant;
  label: string;
}

export function StatusBadge({ variant, label }: StatusBadgeProps) {
  return <span className={`badge badge-${variant}`}>{label}</span>;
}
