import { Landing, type LandingFacts } from "@/components/landing/landing";
import facts from "@/public/demo/landing.json";

const healthy = facts.numbers.gate;

export default function HomePage() {
  return (
    <Landing
      facts={{
        gate: facts.gate,
        policy: facts.policy,
        evidence: facts.evidence,
        cases: facts.cases as LandingFacts["cases"],
        falseAlarms: {
          blamed: healthy.pl_re2.supported + healthy.pl_re3.supported,
          windows: healthy.pl_re2.n + healthy.pl_re3.n,
        },
      }}
    />
  );
}
