import { X } from "lucide-react";
import { useEffect, useId, useRef, type ReactNode } from "react";
import styles from "./AdminDialog.module.css";

interface Props {
  open: boolean;
  title: string;
  closeDisabled?: boolean;
  onClose: () => void;
  children: ReactNode;
}

export function AdminDialog({ open, title, closeDisabled = false, onClose, children }: Props) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  if (!open) return null;

  return (
    <dialog
      ref={dialogRef}
      className={styles.dialog}
      aria-labelledby={titleId}
      onCancel={(event) => { if (closeDisabled) event.preventDefault(); }}
      onClose={() => { if (open && !closeDisabled) onClose(); }}
      onClick={(event) => { if (event.target === event.currentTarget && !closeDisabled) onClose(); }}
    >
      <h2 id={titleId} className={styles.visuallyHidden}>{title}</h2>
      <button type="button" className={styles.closeButton} aria-label="Cerrar ventana" onClick={onClose} disabled={closeDisabled}>
        <X size={20} aria-hidden="true" />
      </button>
      <div className={styles.content}>{children}</div>
    </dialog>
  );
}
