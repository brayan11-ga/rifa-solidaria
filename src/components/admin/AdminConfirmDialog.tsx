import { AlertTriangle, BadgeCheck, CircleHelp } from "lucide-react";
import type { ReactNode } from "react";
import { AdminDialog } from "./AdminDialog";
import styles from "./AdminConfirmDialog.module.css";

type Tone = "neutral" | "danger" | "positive";

interface Props {
  open: boolean;
  title: string;
  description: string;
  confirmLabel: string;
  busyLabel?: string;
  busy?: boolean;
  tone?: Tone;
  error?: string;
  children?: ReactNode;
  onConfirm: () => void | Promise<void>;
  onCancel: () => void;
}

const toneIcon = {
  neutral: CircleHelp,
  danger: AlertTriangle,
  positive: BadgeCheck,
} satisfies Record<Tone, typeof CircleHelp>;

export function AdminConfirmDialog({
  open,
  title,
  description,
  confirmLabel,
  busyLabel = "Procesando…",
  busy = false,
  tone = "neutral",
  error,
  children,
  onConfirm,
  onCancel,
}: Props) {
  const Icon = toneIcon[tone];

  return (
    <AdminDialog open={open} title={title} closeDisabled={busy} onClose={onCancel}>
      <section className={styles.confirmation} aria-busy={busy}>
        <div className={`${styles.heading} ${styles[tone]}`}>
          <span className={styles.icon} aria-hidden="true"><Icon size={23} /></span>
          <div>
            <h2>{title}</h2>
            <p>{description}</p>
          </div>
        </div>
        {children && <div className={styles.details}>{children}</div>}
        {error && <p className={styles.error} role="alert">{error}</p>}
        <div className={styles.actions}>
          <button type="button" className={styles.cancelButton} onClick={onCancel} disabled={busy}>
            Volver
          </button>
          <button
            type="button"
            className={`${styles.confirmButton} ${styles[tone]}`}
            onClick={() => void onConfirm()}
            disabled={busy}
          >
            {busy ? busyLabel : confirmLabel}
          </button>
        </div>
      </section>
    </AdminDialog>
  );
}
