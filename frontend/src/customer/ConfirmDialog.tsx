import { useEffect, type ReactNode } from "react";

export function ConfirmDialog({
  title,
  children,
  confirmLabel = "确认",
  busy = false,
  onConfirm,
  onCancel,
}: {
  title: string;
  children: ReactNode;
  confirmLabel?: string;
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape" && !busy) {
        onCancel();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [busy, onCancel]);

  return (
    <div
      aria-modal="true"
      className="customer-modal-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !busy) {
          onCancel();
        }
      }}
      role="presentation"
    >
      <section aria-label={title} className="customer-modal" role="dialog">
        <span className="customer-modal-kicker">操作确认</span>
        <h2>{title}</h2>
        <div className="customer-modal-body">{children}</div>
        <div className="customer-modal-actions">
          <button
            className="button"
            disabled={busy}
            onClick={onCancel}
            type="button"
          >
            取消
          </button>
          <button
            className="button primary"
            disabled={busy}
            onClick={onConfirm}
            type="button"
          >
            {busy ? "处理中…" : confirmLabel}
          </button>
        </div>
      </section>
    </div>
  );
}
