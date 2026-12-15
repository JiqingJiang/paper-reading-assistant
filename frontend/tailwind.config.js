export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        paper: "var(--paper)",
        sheet: "var(--sheet)",
        ink: "var(--ink)",
        "ink-2": "var(--ink-2)",
        rule: "var(--rule)",
        accent: "var(--accent)",
        "accent-hover": "var(--accent-hover)",
        "accent-soft": "var(--accent-soft)",
        "accent-soft-hover": "var(--accent-soft-hover)",
        highlight: "var(--highlight)",
        partial: "var(--partial)",
        unsupported: "var(--unsupported)",
        focus: "var(--focus)",
      },
      fontFamily: {
        sans: [
          '"Inter"',
          '"PingFang SC"',
          '"Hiragino Sans GB"',
          '"Microsoft YaHei"',
          "-apple-system",
          "BlinkMacSystemFont",
          "sans-serif",
        ],
        serif: ['"Source Serif 4"', '"Noto Serif SC"', '"Songti SC"', "serif"],
      },
      boxShadow: {
        card: "0 1px 2px rgba(15, 23, 42, 0.04), 0 4px 12px -2px rgba(15, 23, 42, 0.04)",
        "card-hover":
          "0 2px 4px rgba(15, 23, 42, 0.05), 0 10px 24px -4px rgba(79, 70, 229, 0.08)",
        elevated:
          "0 4px 6px -1px rgba(15, 23, 42, 0.05), 0 18px 40px -8px rgba(15, 23, 42, 0.10)",
        "btn-primary":
          "0 1px 2px rgba(79, 70, 229, 0.28), inset 0 1px 0 rgba(255, 255, 255, 0.18)",
      },
    },
  },
  plugins: [],
};
