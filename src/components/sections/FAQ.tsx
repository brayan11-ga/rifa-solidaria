import { formatCop, raffleSite } from "../../config/site";
import { prizes } from "../../data/prizes";
import { Link } from "react-router-dom";
import styles from "./FAQ.module.css";

function FAQ() {
  return (
    <section className={styles.section}>
      <div className={`container ${styles.container}`}>
        <div className={styles.header}>
          <p className={styles.eyebrow}>Preguntas frecuentes</p>

          <h2 className={styles.title}>
            Algunas respuestas antes de participar.
          </h2>
        </div>

        <div className={styles.questions}>
          <details className={styles.item}>
            <summary>¿Cuánto cuesta participar?</summary>

            <p>
              Cada número tiene un valor de {formatCop(raffleSite.pricePerNumberCop)}.
            </p>
          </details>

          <details className={styles.item}>
            <summary>¿Qué números puedo elegir?</summary>

            <p>
              Puedes elegir cualquier número disponible entre el 100 y el 999. En la página de <Link to="/comprar">compra</Link> puedes ver el estado actualizado.
            </p>
          </details>

          <details className={styles.item}>
            <summary>¿Cuándo se realiza el sorteo?</summary>

            <p>
              El sorteo está programado para el {raffleSite.drawDate} y se realizará
              tomando como referencia el resultado de la {raffleSite.lottery}.
            </p>
          </details>

          <details className={styles.item}>
            <summary>
              ¿Cómo se determinan los números ganadores?
            </summary>

            <p>
              Los números ganadores se determinarán utilizando las
              últimas tres cifras del resultado correspondiente de
              la Lotería de Bogotá.
            </p>

            <p>
              Por ejemplo, si el resultado utilizado termina en
              882, el número correspondiente será el 882.
            </p>
          </details>

          <details className={styles.item}>
            <summary>¿Cuáles son los premios?</summary>

            <p>
              La rifa cuenta con {prizes.length} premios. El premio principal es
              de {formatCop(raffleSite.mainPrizeCop)}; los demás son los que aparecen
              en la sección de premios.
            </p>
          </details>

          <details className={styles.item}>
            <summary>
              ¿Qué pasa si un número ganador no fue vendido?
            </summary>

            <p>
              Las condiciones para este caso serán definidas y
              publicadas previamente en las reglas de la rifa, para
              que todos los participantes conozcan el procedimiento
              antes del sorteo.
            </p>
          </details>

          <details className={styles.item}>
            <summary>¿Cómo puedo participar?</summary>

            <p>
              Elige números disponibles en la página de compra, completa tus datos,
              realiza el pago a DaviPlata y sube el comprobante en 15 minutos. La
              familia revisará el pago antes de confirmar la participación.
            </p>
          </details>
        </div>
      </div>
    </section>
  );
}

export default FAQ;

