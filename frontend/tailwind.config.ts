import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./features/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ops: {
          bg: "#03050a",
          surface: "#080c14",
          panel: "#0b1120",
          panelAlt: "#10192c",
          border: "#1c2a42",
          text: "#eef4fc",
          muted: "#9db0cc",
          accent: "#38bdf8",
          ok: "#10b981",
          warn: "#fbbf24",
          bad: "#fb7185",
          purple: "#a78bfa",
        },
      },
      fontFamily: {
        display: ["var(--font-display)", "Space Grotesk", "system-ui", "sans-serif"],
        sans: ["var(--font-inter)", "Inter", "system-ui", "sans-serif"],
        mono: ["var(--font-mono)", "JetBrains Mono", "ui-monospace", "monospace"],
      },
      animation: {
        "pulse-slow": "pulse 4s cubic-bezier(0.4, 0, 0.6, 1) infinite",
        "shimmer-x": "shimmerX 2.6s linear infinite",
        "beam-breathe": "beamBreathe 6s ease-in-out infinite",
      },
      keyframes: {
        shimmerX: {
          "0%": { transform: "translateX(-100%)" },
          "100%": { transform: "translateX(200%)" },
        },
        beamBreathe: {
          "0%, 100%": { opacity: "0.72" },
          "50%": { opacity: "1" },
        },
      },
    },
  },
  plugins: [],
};
export default config;
