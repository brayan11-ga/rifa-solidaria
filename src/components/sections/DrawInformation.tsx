import { formatCop, raffleSite } from "../../config/site";
import { prizes } from "../../data/prizes";
import styles from "./DrawInformation.module.css";

function DrawInformation() {
  return (
    <section className={styles.section}>
      <div className={`container ${styles.container}`}>
        <div className={styles.header}>
          <p className={styles.eyebrow}>El sorteo</p>

          <h2 className={styles.title}>
            Toda la información importante, en un solo lugar.
          </h2>
        </div>

        <div className={styles.content}>
          <div className={styles.details}>
            <div className={styles.detail}>
              <span>Fecha del sorteo</span>
              <strong>{raffleSite.drawDate}</strong>
            </div>

            <div className={styles.detail}>
              <span>Lotería</span>
              <strong>{raffleSite.lottery}</strong>
            </div>

            <div className={styles.detail}>
              <span>Números disponibles</span>
              <strong>100 — 999</strong>
            </div>

            <div className={styles.detail}>
              <span>Valor por número</span>
              <strong>{formatCop(raffleSite.pricePerNumberCop)}</strong>
            </div>

            <div className={styles.detail}>
              <span>Total de premios</span>
              <strong>{prizes.length} premios</strong>
            </div>

            <div className={styles.detail}>
              <span>Premio principal</span>
              <strong>{formatCop(raffleSite.mainPrizeCop)}</strong>
            </div>
          </div>

          <div className={styles.method}>
            <span className={styles.methodLabel}>
              ¿Cómo se determinarán los números ganadores?
            </span>

            <h3>Se toman las últimas tres cifras de los resultados oficiales de la Lotería de Bogotá.</h3>

            <ol>
              <li>Las últimas tres cifras del número ganador de cuatro cifras del premio mayor determinan el premio mayor de la rifa.</li>
              <li>Las últimas tres cifras del primer seco determinan el segundo premio.</li>
              <li>Las últimas tres cifras del siguiente seco determinan el tercer premio.</li>
              <li>Las últimas tres cifras del siguiente seco determinan el cuarto premio.</li>
            </ol>

            <div className={styles.example}>
              <span>Ejemplo</span>

              <strong>9882 → 882</strong>

              <p>Para el premio mayor se usarían las últimas tres cifras del resultado ganador: 882.</p>
            </div>

            <div className={styles.note}>
              <strong>Importante</strong>

              <p>
                Si el número ganador no fue vendido, el premio correspondiente no se entrega. No se reasigna a otro número ni se realiza un nuevo sorteo.
              </p>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

export default DrawInformation;

