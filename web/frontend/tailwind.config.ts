import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{js,ts,jsx,tsx,mdx}", "./components/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        forest: "#244536",
        moss: "#557763",
        brass: "#b38a4d",
        paper: "#f5f4ef",
        ink: "#17231d",
        line: "#dfe3dc"
      },
      boxShadow: {
        panel: "0 12px 40px rgba(23, 35, 29, 0.08)"
      }
    }
  },
  plugins: []
};

export default config;
