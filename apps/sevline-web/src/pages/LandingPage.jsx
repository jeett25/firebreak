import { AgentsSection } from './landing/AgentsSection.jsx';
import { ApprovalSection } from './landing/ApprovalSection.jsx';
import { EvalsSection } from './landing/EvalsSection.jsx';
import { Hero } from './landing/Hero.jsx';
import { HowItWorks } from './landing/HowItWorks.jsx';
import { LandingFooter } from './landing/LandingFooter.jsx';
import { LandingNav } from './landing/LandingNav.jsx';
import { ProblemSection } from './landing/ProblemSection.jsx';
import { StackSection } from './landing/StackSection.jsx';
import { LandingStyles } from './landing/primitives.jsx';

/**
 * `/` for signed-out visitors. This is the one expressive surface in the product: the app
 * screens stay calm and dense, and all the scroll-driven motion lives here. Everything it
 * claims is a description of the architecture, never a measured result — the eval numbers
 * do not exist until the suite has run.
 */
export function LandingPage() {
  return (
    <div className="min-h-dvh bg-canvas">
      <LandingStyles />
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:top-3 focus:left-3 focus:z-60 focus:rounded-[var(--radius-control)] focus:bg-accent focus:px-3 focus:py-2 focus:text-sm focus:text-accent-ink"
      >
        Skip to content
      </a>
      <LandingNav />
      <main id="main">
        <Hero />
        <ProblemSection />
        <HowItWorks />
        <AgentsSection />
        <ApprovalSection />
        <EvalsSection />
        <StackSection />
      </main>
      <LandingFooter />
    </div>
  );
}

export default LandingPage;
