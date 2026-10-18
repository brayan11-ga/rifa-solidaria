import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { getApiErrorMessage } from "../../api";
import { raffleSite } from "../../config/site";
import { NumberBlockNavigation } from "../../components/purchase/NumberBlockNavigation";
import { NumberGrid } from "../../components/purchase/NumberGrid";
import { getRaffleNumbers } from "../../services/raffleNumbers";
import type { RaffleNumber } from "../../types/purchase";
import { countNumberStatuses, getNumberBlock } from "../../utils/numberAvailability";
import styles from "./NumberAvailabilityPage.module.css";

const blockCount = 9;

export default function NumberAvailabilityPage() {
  const [numbers, setNumbers] = useState<RaffleNumber[]>([]);
  const [blockIndex, setBlockIndex] = useState(0);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const [shareFeedback, setShareFeedback] = useState("");

  const loadNumbers = useCallback(async () => {
    try {
      setNumbers(await getRaffleNumbers(raffleSite.id));
      setError("");
    } catch (requestError: unknown) {
      setError(getApiErrorMessage(requestError, "No fue posible consultar los números. Inténtalo de nuevo."));
    } finally {
      setLoading(false);
    }
  }, []);

  const refreshNumbers = useCallback(async () => {
    setRefreshing(true);
    try {
      await loadNumbers();
    } finally {
      setRefreshing(false);
    }
  }, [loadNumbers]);

  useEffect(() => {
    // oxlint-disable-next-line react/set-state-in-effect -- The initial request synchronizes public availability from the server.
    void loadNumbers();
    const refreshIfVisible = () => {
      if (document.visibilityState === "visible") void refreshNumbers();
    };
    const interval = window.setInterval(refreshIfVisible, 30_000);
    window.addEventListener("focus", refreshIfVisible);
    return () => {
      window.clearInterval(interval);
      window.removeEventListener("focus", refreshIfVisible);
    };
  }, [loadNumbers, refreshNumbers]);

  const statusCounts = useMemo(() => countNumberStatuses(numbers), [numbers]);
  const hasSnapshot = numbers.length > 0;
  const blockNumbers = useMemo(() => getNumberBlock(numbers, blockIndex), [numbers, blockIndex]);
  const blockStart = 100 + blockIndex * 100;
  const blockEnd = Math.min(blockStart + 99, 999);
  const shareUrl = `${window.location.origin}/numeros-disponibles`;

  const shareAvailability = async () => {
    setShareFeedback("");
    try {
      if (navigator.share) {
        await navigator.share({
          title: "Números disponibles · Rifa Solidaria",
          text: "Consulta los números disponibles de la Rifa Solidaria.",
          url: shareUrl,
        });
        setShareFeedback("Enlace compartido.");
      } else if (navigator.clipboard) {
        await navigator.clipboard.writeText(shareUrl);
        setShareFeedback("Enlace copiado.");
      } else {
        setShareFeedback("Copia el enlace público que aparece abajo.");
      }
    } catch {
      setShareFeedback("No se pudo compartir desde este navegador. Copia el enlace público que aparece abajo.");
    }
  };

  return (
    <main className={styles.container}>
      <section className={styles.page} aria-labelledby="availability-title">
        <p className={styles.eyebrow}>Rifa Solidaria</p>
        <h1 id="availability-title">Números disponibles</h1>
        <p className={styles.intro}>
          Consulta el estado actual de cada número. Esta vista es pública y no selecciona ni reserva números.
        </p>

        <div className={styles.statusSummary} aria-label="Resumen de estados">
          <p><strong>{hasSnapshot ? statusCounts.AVAILABLE : "—"}</strong><span>Disponibles</span></p>
          <p><strong>{hasSnapshot ? statusCounts.RESERVED : "—"}</strong><span>Apartados</span></p>
          <p><strong>{hasSnapshot ? statusCounts.SOLD : "—"}</strong><span>Vendidos</span></p>
        </div>

        <div className={styles.sharePanel}>
          <button type="button" className={styles.shareButton} onClick={() => void shareAvailability()}>
            Compartir disponibilidad
          </button>
          <p className={styles.shareFeedback} role="status" aria-live="polite">{shareFeedback}</p>
          <a className={styles.shareUrl} href={shareUrl}>{shareUrl}</a>
        </div>

        {error && <p className={styles.error} role="alert">{error}</p>}

        <div className={styles.gridSection} aria-busy={loading || refreshing}>
          <div className={styles.gridHeading}>
            <h2>Estado de los números</h2>
            <button
              type="button"
              className={styles.refreshButton}
              onClick={() => void refreshNumbers()}
              disabled={loading || refreshing}
            >
              {refreshing ? "Actualizando…" : "Actualizar disponibilidad"}
            </button>
          </div>

          <ul className={styles.legend} aria-label="Significado de las letras">
            <li><span className={styles.availableKey}>D</span> Disponible</li>
            <li><span className={styles.reservedKey}>A</span> Apartado</li>
            <li><span className={styles.soldKey}>V</span> Vendido</li>
          </ul>

          <NumberBlockNavigation
            blockIndex={blockIndex}
            onChange={(nextIndex) => setBlockIndex(Math.max(0, Math.min(blockCount - 1, nextIndex)))}
          />

          {loading ? (
            <p className={styles.loading} role="status">Consultando disponibilidad…</p>
          ) : blockNumbers.length ? (
            <NumberGrid
              numbers={blockNumbers}
              selectedNumbers={[]}
              readOnly
              ariaLabel={`Estado de los números del ${blockStart} al ${blockEnd}`}
            />
          ) : (
            <p className={styles.empty} role="status">No se recibieron números para este bloque.</p>
          )}
          <p className={styles.snapshot}>La disponibilidad se actualiza cada 30 segundos, al regresar a esta página y al actualizarla. El estado puede cambiar mientras consultas.</p>
        </div>

        <nav className={styles.actions} aria-label="Navegación de la rifa">
          <Link to="/" className={styles.secondaryLink}>Volver al inicio</Link>
          <Link to="/consultar-boleta" className={styles.secondaryLink}>Consultar mi boleta</Link>
          <Link to="/comprar" className={styles.buyLink}>Iniciar una compra</Link>
        </nav>
      </section>
    </main>
  );
}
