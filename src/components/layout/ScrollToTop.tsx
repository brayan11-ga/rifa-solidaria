import { useEffect, useState } from "react";
import { ArrowUp } from "lucide-react";

import styles from "./ScrollToTop.module.css";

function ScrollToTop() {
  const [isVisible, setIsVisible] = useState(false);

  useEffect(() => {
    const handleScroll = () => {
      setIsVisible(window.scrollY > 500);
    };

    window.addEventListener("scroll", handleScroll);

    return () => {
      window.removeEventListener("scroll", handleScroll);
    };
  }, []);

  const handleClick = () => {
    window.scrollTo({
      top: 0,
      behavior: "smooth",
    });
  };

  return (
    <button
      type="button"
      className={`${styles.button} ${
        isVisible ? styles.visible : ""
      }`}
      onClick={handleClick}
      aria-label="Volver arriba"
      title="Volver arriba"
    >
      <ArrowUp size={20} strokeWidth={2} />
    </button>
  );
}

export default ScrollToTop;