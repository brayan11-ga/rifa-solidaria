import { Link } from "react-router-dom";
import { raffleSite, whatsappLink } from "../../config/site";
import styles from "./Hero.module.css";

const whatsappUrl = whatsappLink("Hola, quiero participar en la Rifa Solidaria y conocer los números disponibles.");

function Hero() {
  return (
    <section id="inicio" className={styles.hero}>
      <div className={`container ${styles.container}`}>
        <div className={styles.content}>
          <p className={styles.eyebrow}>Rifa solidaria</p>

          <h1 className={styles.title}>
            Tus manos,
            <span> su avance.</span>
          </h1>

          <p className={styles.description}>
            Estamos realizando esta rifa para apoyar a Gabriel Vera,
            conocido por su familia como “El Negro”, en su proceso de
            recuperación y terapias después de una cirugía cerebral.
          </p>

          <div className={styles.actions}>
            <a
              href={whatsappUrl}
              className={styles.button}
              target="_blank"
              rel="noopener noreferrer"
            >
              Quiero participar
            </a>

            <Link to="/comprar" className={styles.secondary}>
              Comprar número
            </Link>

            <a href="#historia" className={styles.secondary}>
              Conocer su historia
            </a>
          </div>

          <div className={styles.date}>
            <span className={styles.dateDay}>{raffleSite.drawDay}</span>

            <div>
              <span className={styles.dateMonth}>{raffleSite.drawMonth}</span>

              <span className={styles.dateLabel}>
                Fecha del sorteo · {raffleSite.lottery}
              </span>
            </div>
          </div>
        </div>

        <div className={styles.visual}>
          <div className={styles.imagePlaceholder}>
            <div className={styles.visualContent}>
              <span>Rifa Solidaria</span>
              <strong>Tus manos, su avance.</strong>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

export default Hero;
