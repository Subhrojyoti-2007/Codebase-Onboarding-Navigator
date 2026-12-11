import { useEffect, useId, useState } from "react";
import mermaid from "mermaid";

mermaid.initialize({
  startOnLoad: false,
  theme: "base",
  themeVariables: {
    background: "#fdfcfa",
    primaryColor: "#f3f1ec",
    primaryTextColor: "#141414",
    primaryBorderColor: "#d8d4ca",
    lineColor: "#7d7c79",
    secondaryColor: "#ffffff",
    tertiaryColor: "#fbfaf7",
    actorBkg: "#ffffff",
    actorBorder: "#d8d4ca",
    actorTextColor: "#141414",
    signalColor: "#141414",
    signalTextColor: "#141414",
    noteBkgColor: "#fbfaf7",
    noteTextColor: "#1b1b1b",
    noteBorderColor: "#e6e3dc",
  },
  securityLevel: "loose",
});

export function MermaidDiagram({ code }: { code: string }) {
  const uid = useId().replace(/:/g, "_");
  const [svg, setSvg] = useState<string>("");
  const [error, setError] = useState<boolean>(false);

  useEffect(() => {
    let active = true;
    if (!code) {
      setSvg("");
      return;
    }
    mermaid
      .render(`m_${uid}_${Date.now()}`, code)
      .then((res) => {
        if (active) {
          setSvg(res.svg);
          setError(false);
        }
      })
      .catch(() => {
        if (active) setError(true);
      });
    return () => {
      active = false;
    };
  }, [code, uid]);

  if (!code) return null;
  if (error || !svg) {
    return (
      <pre className="overflow-x-auto rounded-xl border border-[#e6e3dc] bg-[#fdfcfa] p-3 text-xs text-[#2c2c2c]">
        {code}
      </pre>
    );
  }
  return (
    <div
      className="overflow-x-auto rounded-xl border border-[#e6e3dc] bg-[#fdfcfa] p-3"
      dangerouslySetInnerHTML={{ __html: svg }}
    />
  );
}
