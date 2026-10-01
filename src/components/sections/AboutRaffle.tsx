import styles from "./AboutRaffle.module.css";

function AboutRaffle() {
  return (
    <section id="historia" className={styles.section}>
      <div className={`container ${styles.container}`}>
        <div className={styles.content}>
          <p className={styles.eyebrow}>Conoce la causa</p>
          <h2 className={styles.title}>Una historia de esfuerzo y recuperación</h2>
          <p className={styles.text}>
            Gabriel Vera, conocido por su familia como “Negro”, es un hombre trabajador,
            de campo y de profundas raíces familiares. Durante muchos años, levantarse
            cada día para trabajar y salir adelante fue parte de su vida.
          </p>
          <p className={styles.text}>
            Una situación de salud requirió una cirugía cerebral que cambió su día a día.
            Después de ella, Gabriel tuvo que enfrentar dificultades en el habla y en su
            movilidad, capacidades que antes hacían parte de su vida cotidiana.
          </p>
          <p className={styles.text}>
            Su familia lo acompaña en un proceso de recuperación que requiere terapias,
            cuidados y dedicación. El objetivo de esta rifa es ayudar a que pueda
            continuar con sus terapias y seguir avanzando en su recuperación.
          </p>
        </div>
      </div>
    </section>
  );
}

export default AboutRaffle;
