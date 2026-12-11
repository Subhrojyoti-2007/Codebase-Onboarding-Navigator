import { OrbitHero } from "@/components/ui/orbit-cards-hero";
import type { AuthUser } from "@/types/navigator";

type ActiveTab = "map" | "ask" | "s1" | "s2" | "s3" | "s4" | "s5";

interface LandingPageProps {
  authUser: AuthUser | null;
  authChecking: boolean;
  onOpenAuth: (mode: "login" | "register", tabAfter?: ActiveTab) => void;
  onEnterDashboard: (tab?: ActiveTab, sampleIngest?: boolean) => void;
}

export function LandingPage({
  authUser,
  authChecking,
  onOpenAuth,
  onEnterDashboard,
}: LandingPageProps) {
  const handleNavClick = (item: string) => {
    const tab: ActiveTab =
      item === "Architecture Map"
        ? "map"
        : item === "GraphRAG Q&A"
        ? "ask"
        : item === "AST & Graph"
        ? "s2"
        : item === "Dual Index"
        ? "s5"
        : "map";

    if (!authUser) {
      onOpenAuth("login", tab);
      return;
    }
    onEnterDashboard(tab, false);
  };

  return (
    <div className="min-h-screen bg-[#fbfaf7] text-[#141414]">
      <OrbitHero
        brand="Navigator"
        titleLine1="Understand any repo"
        titleLine2="in minutes, not weeks."
        subtitle={
          "5-stage Tree-sitter AST parsing, ELKjs 3-level architecture maps,\nguided entry-point walkthroughs, and grounded GraphRAG Q&A."
        }
        primaryCta={
          authChecking
            ? "Checking session..."
            : authUser
            ? "Open dashboard"
            : "Sign in to workspace"
        }
        secondaryCta={authUser ? "Try sample repo" : "Create account"}
        appCta={authUser ? "Dashboard" : "Sign in"}
        navItems={["Architecture Map", "GraphRAG Q&A", "AST & Graph", "Dual Index"]}
        onPrimaryClick={() => {
          if (!authUser) {
            onOpenAuth("login", "map");
            return;
          }
          onEnterDashboard("map", false);
        }}
        onSecondaryClick={() => {
          if (!authUser) {
            onOpenAuth("register", "map");
            return;
          }
          onEnterDashboard("map", true);
        }}
        onAppClick={() => {
          if (!authUser) {
            onOpenAuth("login");
            return;
          }
          onEnterDashboard("map", false);
        }}
        onNavSelect={handleNavClick}
      />
    </div>
  );
}
