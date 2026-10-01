import { Link } from "react-router-dom";
import { useState } from "react";
import { raffleSite } from "../../config/site";
import styles from "./Footer.module.css";

function Footer() {
  const [currentYear] = useState(() => new Date().getFullYear());
  return (
    <footer className={styles.footer}>
      <div className="container">
        <div className={styles.main}>
          <div className={styles.brand}>
            <Link to="/" className={styles.logo}>Rifa Solidaria</Link>
            <p>Una ayuda puede cambiar una historia.</p>
          </div>
          <nav className={styles.navigation} aria-label="Navegación del pie de página">
            <Link to="/#historia">La causa</Link>
            <Link to="/#premios">Premios</Link>
            <Link to="/#participar">Cómo participar</Link>
            <Link to="/comprar">Elegir números</Link>
          </nav>
        </div>
        <div className={styles.bottom}>
          <p>© {currentYear} Rifa Solidaria. Una iniciativa familiar.</p>
          <p>Sorteo: {raffleSite.drawDate} · {raffleSite.lottery}.</p>
        </div>
      </div>
    </footer>
  );
}

export default Footer;
