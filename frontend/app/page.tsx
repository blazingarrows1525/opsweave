import { Landing, type LandingFacts } from "@/components/landing/landing";
import facts from "@/public/demo/landing.json";

const { healthy, external } = facts.numbers;

export default function HomePage() {
  return (
    <Landing
      facts={{
        gate: facts.gate,
        policy: facts.policy,
        evidence: facts.evidence,
        cases: facts.cases as LandingFacts["cases"],
        falseAlarms: {
          blamed: healthy.reduce((sum, h) => sum + h.supported, 0),
          windows: healthy.reduce((sum, h) => sum + h.n, 0),
        },
        elsewhere: { right: Math.round(external.acc_at_1 * external.n), total: external.n },
      }}
    />
  );
}
