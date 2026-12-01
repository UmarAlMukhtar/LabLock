import Image from "next/image";
import { LaunchLink } from "@/components/LandingActions";
import { Evidence } from "@/components/Evidence";

const controls = [
  "Training must stay valid through the reservation.",
  "Restricted equipment needs supervisor approval for the exact slot.",
  "Bookings start and end on the hour or half hour during equipment hours.",
];

export default function Home() {
  return (
    <div className="landing">
      <section className="page-wrap hero" aria-labelledby="hero-title">
        <div className="hero-copy view-enter">
          <h1 id="hero-title">Reserve equipment</h1>
          <p>Find time on a 3D printer or laser cutter and see what training or approval you need to book it.</p>
          <LaunchLink />
        </div>
        <figure className="hero-media view-enter">
          <div className="hero-image">
            <Image src="/equipment/hero.webp" alt="Isometric 3D printer with an orange prototype on the build plate" fill preload sizes="(max-width: 760px) 92vw, (max-width: 1152px) 50vw, 580px" />
          </div>
          <figcaption>Equipment access is simulated</figcaption>
        </figure>
      </section>
      <section className="page-wrap landing-section" id="controls" aria-labelledby="controls-title">
        <h2 id="controls-title" className="reveal-on-scroll">How it works</h2>
        <ul className="control-list">
          {controls.map((condition) => <li key={condition}>{condition}</li>)}
        </ul>
      </section>
      <Evidence />
    </div>
  );
}
