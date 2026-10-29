/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: { sans: ["Inter", "system-ui", "-apple-system", "Segoe UI", "sans-serif"] },
      colors: {
        // brand: deep teal for UI chrome (never used as a data series)
        brand: { 50: "#ecf6f4", 100: "#d3ebe6", 200: "#a8d6cd", 400: "#3f9d8f", 500: "#1f7a70", 600: "#18645c", 700: "#124d47", 800: "#0d3834", 900: "#0a2926" },
        ink: { DEFAULT: "#0b0b0b", 2: "#52514e", 3: "#898781" },
        plane: "#f6f6f3",
        surface: "#fcfcfb",
        hair: "#e1e0d9",
        // status palette (reserved: only when colour MEANS good / warning / serious / critical)
        good: "#0ca30c", warning: "#fab219", serious: "#ec835a", critical: "#d03b3b",
      },
      boxShadow: {
        card: "0 1px 2px rgba(11,11,11,0.04), 0 1px 1px rgba(11,11,11,0.03)",
        lift: "0 8px 24px -8px rgba(11,11,11,0.12), 0 2px 6px rgba(11,11,11,0.05)",
      },
      borderRadius: { xl: "14px", "2xl": "18px" },
    },
  },
  plugins: [],
};
