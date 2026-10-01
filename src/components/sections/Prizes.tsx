import { motion, useReducedMotion } from "motion/react";
import { prizes } from "../../data/prizes";
import styles from "./Prizes.module.css";

function Prizes() {
  const shouldReduceMotion = useReducedMotion();

  return (
    <section id="premios" className={styles.section}>
      <div className={`container ${styles.container}`}>
        <div className={styles.header}>
          <p className={styles.eyebrow}>Los premios</p>
          <h2 className={styles.title}>Tu aporte ayuda. Y también puedes ganar.</h2>
          <p className={styles.description}>
            El día del sorteo tendremos cuatro premios para los participantes de esta rifa solidaria.
          </p>
        </div>

        <div className={styles.grid}>
          {prizes.map((prize, index) => (
            <motion.article
              key={prize.place}
              className={`${styles.card} ${index === 0 ? styles.mainPrize : ""}`}
              initial={shouldReduceMotion ? false : { opacity: 0, y: 24 }}
              whileInView={shouldReduceMotion ? undefined : { opacity: 1, y: 0 }}
              viewport={{ once: true, amount: 0.15 }}
              transition={{ duration: shouldReduceMotion ? 0 : 0.45, delay: shouldReduceMotion ? 0 : Math.min(index, 2) * 0.08 }}
            >
              <div className={styles.image}>
                <img src={prize.image} alt={prize.imageAlt} loading="lazy" />
              </div>
              <div className={styles.info}>
                <span className={styles.label}>{prize.place}</span>
                <h3>{prize.name}</h3>
                <p>{prize.description}</p>
              </div>
            </motion.article>
          ))}
        </div>
      </div>
    </section>
  );
}

export default Prizes;
