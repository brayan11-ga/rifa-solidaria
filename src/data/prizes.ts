export interface Prize {
  place: string;
  name: string;
  description: string;
  image: string;
  imageAlt: string;
}

export const prizes: Prize[] = [
  {
    place: "Primer premio",
    name: "$1.000.000 COP",
    description: "Premio en efectivo para el número ganador del primer premio.",
    image: "/images/prizes/unMillon.jpg",
    imageAlt: "Representación del premio en efectivo",
  },
  {
    place: "Segundo premio",
    name: "Vajilla de 16 puestos",
    description: "Colección Allure.",
    image: "/images/prizes/vajilla.jpg",
    imageAlt: "Vajilla de 16 puestos",
  },
  {
    place: "Tercer premio",
    name: "Sandwichera Grill",
    description: "Un premio práctico para disfrutar en casa.",
    image: "/images/prizes/sandwichera.webp",
    imageAlt: "Sandwichera tipo grill",
  },
  {
    place: "Cuarto premio",
    name: "Exprimidor de cítricos BELWER",
    description: "Un premio adicional para nuestros participantes.",
    image: "/images/prizes/exprimidor.webp",
    imageAlt: "Exprimidor de cítricos",
  },
];
