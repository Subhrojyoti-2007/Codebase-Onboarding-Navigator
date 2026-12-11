import { OrbitHero } from "@/components/ui/orbit-cards-hero";

const settings = {
  brand: "Mindly",
  titleLine1: "A clearer mind",
  titleLine2: "for a brighter you.",
  subtitle:
    "Mindly helps you capture ideas, organize your thoughts,\nand stay focused — all in one beautiful space.",
  primaryCta: "Get started free",
  secondaryCta: "Watch video",
  ringSeconds: 46,
};

export default function Demo(props: Partial<typeof settings>) {
  const s = { ...settings, ...props };
  return (
    <div className="w-full bg-background">
      <OrbitHero
        brand={s.brand}
        titleLine1={s.titleLine1}
        titleLine2={s.titleLine2}
        subtitle={s.subtitle}
        primaryCta={s.primaryCta}
        secondaryCta={s.secondaryCta}
        ringSeconds={s.ringSeconds}
      />
    </div>
  );
}
