import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./features/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ops: {
          bg: "#050810",
          panel: "#0b1120",
          panelAlt: "#111b30",
          border: "#1c2b45",
          text: "#eaf1fa",
          muted: "#95a8c4",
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
      },
      keyframes: {
        shimmerX: {
          "0%": { transform: "translateX(-100%)" },
          "100%": { transform: "translateX(200%)" },
        },
      },
    },
  },
  plugins: [],
};
export default config;
