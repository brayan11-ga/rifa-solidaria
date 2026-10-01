import Hero from "../../components/sections/Hero";
import AboutRaffle from "../../components/sections/AboutRaffle";
import Prizes from "../../components/sections/Prizes";
import HowToParticipate from "../../components/sections/HowToParticipate";
import DrawInformation from "../../components/sections/DrawInformation";
import FAQ from "../../components/sections/FAQ";
import FinalCTA from "../../components/sections/FinalCTA";

function HomePage() {
  return (
    <>
      <Hero />
      <AboutRaffle />
      <Prizes />
      <HowToParticipate />
      <DrawInformation />
      <FAQ />
      <FinalCTA />
    </>
  );
}

export default HomePage;
