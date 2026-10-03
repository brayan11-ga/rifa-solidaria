import { useState, type FormEvent } from "react";
import axios from "axios";
import { UploadCloud } from "lucide-react";
import { api, getApiErrorMessage } from "../../api";
import type { Order } from "../../types/purchase";
import styles from "./ReceiptUpload.module.css";

interface Props {
  orderId: number;
  canUpload: boolean;
  isCheckingReservation: boolean;
  onSuccess: (order: Order) => void;
  onExpired: () => void;
}

export function ReceiptUpload({ orderId, canUpload, isCheckingReservation, onSuccess, onExpired }: Props) {
  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!file || !canUpload || isCheckingReservation) return;
    setUploading(true);
    setError("");

    const formData = new FormData();
    formData.append("file", file);
    try {
      const response = await api.post<Order>(`/orders/${orderId}/receipt`, formData);
      onSuccess(response.data);
    } catch (uploadError: unknown) {
      if (axios.isAxiosError(uploadError)) {
        const detail = uploadError.response?.data?.detail;
        if (uploadError.response?.status === 410 || detail === "The reservation has expired") {
          onExpired();
          return;
        }
      }
      setError(getApiErrorMessage(uploadError, "No fue posible enviar el comprobante. Inténtalo de nuevo."));
    } finally {
      setUploading(false);
    }
  };

  return (
    <section className={styles.container} aria-labelledby="receipt-title">
      <div className={styles.stepHeading}>
        <span className={styles.stepNumber}>4</span>
        <div>
          <h2 id="receipt-title" className={styles.title}>Sube el comprobante</h2>
          <p className={styles.help}>Elige el archivo que guardaste después del pago. Debe corresponder a estos números y ser legible. La reserva no participa hasta que confirmemos el pago.</p>
        </div>
      </div>
      {isCheckingReservation && <p className={styles.notice} role="status">Estamos verificando con el servidor si tu reserva sigue vigente.</p>}
      {!canUpload && !isCheckingReservation && <p className={styles.notice} role="status">El contador llegó a cero. Confirma la vigencia de la reserva antes de enviar el comprobante.</p>}
      {error && <p className={styles.error} role="alert">{error}</p>}
      <form onSubmit={handleSubmit} className={styles.form}>
        <div className={styles.inputGroup}>
          <label htmlFor="receipt-file">Comprobante (JPEG, PNG, WEBP o PDF; máximo 5 MB) *</label>
          <div className={styles.fileUpload}>
            <UploadCloud size={30} color="var(--color-primary)" aria-hidden="true" />
            <input
              id="receipt-file"
              name="receipt"
              type="file"
              required
              accept="image/jpeg,image/png,image/webp,application/pdf,.jpg,.jpeg,.png,.webp,.pdf"
              disabled={!canUpload || isCheckingReservation || uploading}
              onChange={(event) => setFile(event.currentTarget.files?.[0] ?? null)}
            />
          </div>
        </div>
        {file && <p className={styles.notice} aria-live="polite">Archivo seleccionado: {file.name}</p>}
        <button type="submit" className={styles.button} disabled={uploading || !file || !canUpload || isCheckingReservation}>
          {uploading ? "Enviando…" : "Enviar comprobante para revisión"}
        </button>
      </form>
      <p className={styles.reviewNote}>El envío no aprueba el pago automáticamente. La orden quedará pendiente de revisión administrativa y podrá ser aprobada o rechazada. El sistema no promete un tiempo de revisión.</p>
    </section>
  );
}
