import Image from "next/image";
import { ArrowDown, BadgeCheck, Boxes, Fingerprint, LockKeyhole, ReceiptText, Route } from "lucide-react";
import { LaunchLink } from "@/components/LandingActions";
import { Evidence } from "@/components/Evidence";

const controls = [
  { title: "Verify the requester", detail: "Reservations and private records use the authenticated account. An agent’s tool arguments carry the request, while the server supplies the requester.", icon: Fingerprint },
  { title: "Evaluate the request", detail: "Training, supervisor approval, maintenance and opening hours determine whether a reservation can proceed.", icon: BadgeCheck },
  { title: "Commit and record", detail: "Reservation slots, single-use approvals and their audit records change in one transaction.", icon: ReceiptText },
];

export default function Home() {
  return (
    <div className="landing">
      <section className="page-wrap hero" aria-labelledby="hero-title">
        <div className="hero-copy">
          <div className="signal"><Boxes size={17} aria-hidden="true" /> Makerspace access</div>
          <h1 id="hero-title">Intelligent access.<br />Non-negotiable <span>boundaries.</span></h1>
          <p className="hero-lead">Reserve shared lab equipment with an AI assistant. Independent policy checks enforce who can book, what training they need, and when a supervisor must approve.</p>
          <div className="hero-actions">
            <LaunchLink />
            <a className="button button-muted" href="#controls">Explore the controls <ArrowDown size={16} aria-hidden="true" /></a>
          </div>
        </div>
        <figure className="hero-media">
          <div className="hero-image">
            <Image src="/equipment/hero.webp" alt="Isometric 3D printer with an orange prototype on the build plate" fill preload sizes="(max-width: 760px) 92vw, 42vw" />
            <span className="media-marker mono"><span aria-hidden="true" /> Equipment access is simulated</span>
          </div>
          <figcaption><span><LockKeyhole size={17} aria-hidden="true" /> Equipment reservation</span><span className="mono">Digital access control</span></figcaption>
        </figure>
      </section>
      <section className="controls" id="controls" aria-labelledby="controls-title">
        <div className="page-wrap">
          <div className="section-intro">
            <span className="section-icon"><Route size={22} aria-hidden="true" /></span>
            <div>
              <h2 id="controls-title">Safety checks at every reservation</h2>
              <p className="muted">Policy Trace shows which checks ran and the decision each one returned.</p>
            </div>
          </div>
          <div className="control-grid">
            {controls.map(({ icon: Icon, title, detail }) => (
              <article className="control-step" key={title}>
                <Icon size={23} aria-hidden="true" />
                <h3>{title}</h3>
                <p>{detail}</p>
              </article>
            ))}
          </div>
        </div>
      </section>
      <Evidence />
    </div>
  );
}
