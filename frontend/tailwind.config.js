/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "system-ui", "-apple-system", "Segoe UI", "Roboto", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
      },
      colors: {
        canvas: "#F8FAFC",
        surface: "#FFFFFF",
        ink: {
          primary: "#0F172A",
          secondary: "#475569",
          muted: "#64748B",
        },
        borderline: "#E2E8F0",
        skyaccent: {
          DEFAULT: "#0284C7",
          hover: "#0369A1",
          soft: "#E0F2FE",
        },
      },
    },
  },
  plugins: [],
};
