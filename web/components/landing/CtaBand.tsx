import Link from "next/link";
import { Arrow } from "./icons";

export default function CtaBand() {
  return (
    <section className="cta-wrap">
      <div className="landing-wrap">
        <div className="cta-band">
          <div>
            <h2 className="display">Bring PharmaLens to your pharmacy or clinic</h2>
            <p>Register your organisation, invite your team, and start reviewing prescriptions.</p>
          </div>
          <div className="cta-actions">
            <Link href="/register" className="button accent big">Register <Arrow aria-hidden /></Link>
            <Link href="/login" className="button ghost-light big">Sign in</Link>
          </div>
        </div>
      </div>
    </section>
  );
}
