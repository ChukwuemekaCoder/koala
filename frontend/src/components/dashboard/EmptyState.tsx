import type { ReactNode } from "react";

interface EmptyStateProps {
  title: string;
  children: ReactNode;
  // "attention" uses the one attention color family; "calm" is neutral.
  tone?: "calm" | "attention";
  actionLabel?: string;
  onAction?: () => void;
  actionDisabled?: boolean;
}

export function EmptyState({
  title,
  children,
  tone = "calm",
  actionLabel,
  onAction,
  actionDisabled,
}: EmptyStateProps) {
  return (
    <div className={`empty-state empty-state--${tone}`} role="status">
      <p className="empty-state-title">{title}</p>
      <p className="empty-state-body">{children}</p>
      {actionLabel && onAction && (
        <button
          type="button"
          className="btn-secondary btn-small empty-state-action"
          onClick={onAction}
          disabled={actionDisabled}
        >
          {actionLabel}
        </button>
      )}
    </div>
  );
}
