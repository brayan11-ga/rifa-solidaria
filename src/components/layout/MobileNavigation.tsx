import { Gift, Hash, House } from "lucide-react";
import { Link, useLocation } from "react-router-dom";
import styles from "./MobileNavigation.module.css";

function MobileNavigation() {
  const location = useLocation();
  const sectionLink = (id: string) => location.pathname === "/" ? `#${id}` : `/#${id}`;

  return (
    <nav className={styles.navigation} aria-label="Navegación principal móvil">
      <Link to="/" className={styles.link}><House size={19} aria-hidden="true" /><span>Inicio</span></Link>
      <Link to={sectionLink("premios")} className={styles.link}><Gift size={19} aria-hidden="true" /><span>Premios</span></Link>
      <Link to="/comprar" className={styles.link}><Hash size={19} aria-hidden="true" /><span>Comprar</span></Link>
    </nav>
  );
}

export default MobileNavigation;
