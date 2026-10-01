import { useEffect, useState, type FormEvent } from "react";
import { UploadCloud } from "lucide-react";
import { api, getApiErrorMessage } from "../../api";
import type { Order } from "../../types/purchase";
import styles from "./ReceiptUpload.module.css";

interface Props {
  orderId: number;
  uploadToken: string | null;
  expiresAt: string | null;
  onSuccess: (order: Order) => void;
}

export function ReceiptUpload({ orderId, uploadToken, expiresAt, onSuccess }: Props) {
  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");
  const [isExpired, setIsExpired] = useState(() => !expiresAt || Date.parse(expiresAt) <= Date.now());

  useEffect(() => {
    const updateExpiration = () => setIsExpired(!expiresAt || Date.parse(expiresAt) <= Date.now());
    updateExpiration();
    const timer = window.setInterval(updateExpiration, 1000);
    return () => window.clearInterval(timer);
  }, [expiresAt]);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!file || !uploadToken || isExpired) return;
    setUploading(true);
    setError("");

    const formData = new FormData();
    formData.append("file", file);
    try {
      const response = await api.post<Order>(`/orders/${orderId}/receipt`, formData, {
        headers: { "X-Order-Token": uploadToken },
      });
      onSuccess(response.data);
    } catch (uploadError: unknown) {
      setError(getApiErrorMessage(uploadError, "No fue posible enviar el comprobante. Inténtalo de nuevo."));
    } finally {
      setUploading(false);
    }
  };

  return (
    <section className={styles.container} aria-labelledby="receipt-title">
      <h2 id="receipt-title" className={styles.title}>Sube el comprobante</h2>
      {isExpired && <p className={styles.notice} role="alert">La reserva venció; vuelve a elegir números disponibles.</p>}
      {error && <p className={styles.error} role="alert">{error}</p>}
      <form onSubmit={handleSubmit} className={styles.form}>
        <div className={styles.inputGroup}>
          <label htmlFor="receipt-file">Comprobante (JPEG, PNG o PDF; máximo 5 MB) *</label>
          <div className={styles.fileUpload}>
            <UploadCloud size={30} color="var(--color-primary)" aria-hidden="true" />
            <input
              id="receipt-file"
              name="receipt"
              type="file"
              required
              accept="image/jpeg,image/png,application/pdf,.jpg,.jpeg,.png,.pdf"
              disabled={isExpired || uploading}
              onChange={(event) => setFile(event.currentTarget.files?.[0] ?? null)}
            />
          </div>
        </div>
        {file && <p className={styles.notice} aria-live="polite">Archivo seleccionado: {file.name}</p>}
        <button type="submit" className={styles.button} disabled={uploading || !file || isExpired}>
          {uploading ? "Enviando…" : "Enviar comprobante"}
        </button>
      </form>
    </section>
  );
}
