import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./features/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ops: {
          bg: "#0b0f17",
          panel: "#111827",
          panelAlt: "#162032",
          border: "#233046",
          text: "#e5ecf6",
          muted: "#8ea0ba",
          accent: "#38bdf8",
          ok: "#34d399",
          warn: "#fbbf24",
          bad: "#f87171",
          purple: "#a78bfa",
        },
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "monospace"],
      },
    },
  },
  plugins: [],
};
export default config;