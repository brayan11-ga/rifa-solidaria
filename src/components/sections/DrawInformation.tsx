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

            <h3>
              Se utilizarán las últimas tres cifras del resultado
              de la Lotería de Bogotá.
            </h3>

            <p>
              Los números de la rifa van del 100 al 999. Para
              determinar los números ganadores, se tomarán las
              últimas tres cifras del resultado correspondiente al
              sorteo.
            </p>

            <div className={styles.example}>
              <span>Ejemplo</span>

              <strong>9882 → 882</strong>

              <p>
                Si el resultado utilizado para el sorteo termina
                en 882, el número correspondiente será el 882.
              </p>
            </div>

            <div className={styles.note}>
              <strong>Importante</strong>

              <p>
                Las condiciones para los casos en que un número
                ganador no haya sido vendido serán informadas
                previamente en las reglas de la rifa.
              </p>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

export default DrawInformation;

