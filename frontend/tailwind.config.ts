import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // painted steel, lamp light, and the yellow of a fibre patch cable
        ops: {
          bg: "#07080b",
          plate: "#16181d",
          well: "#0a0b0e",
          line: "#2b2e36",
          text: "#eceae5",
          lamp: "#fff6e6",
          muted: "#a9adb6",
          accent: "#ffd21f",
          ok: "#5fe0a5",
          warn: "#ffb95c",
          bad: "#ff8a80",
        },
      },
      fontFamily: {
        sans: ["var(--font-archivo)", "Archivo", "system-ui", "sans-serif"],
        mono: ["var(--font-martian)", "Martian Mono", "ui-monospace", "monospace"],
      },
    },
  },
  plugins: [],
};
export default config;
