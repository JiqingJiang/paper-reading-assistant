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
        supported: "var(--supported)",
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
        card: "0 1px 2px rgba(17, 24, 39, 0.04), 0 4px 16px -4px rgba(17, 24, 39, 0.05)",
        "card-hover":
          "0 4px 10px -2px rgba(17, 24, 39, 0.06), 0 14px 28px -6px rgba(59, 91, 255, 0.12)",
        elevated:
          "0 8px 24px -4px rgba(17, 24, 39, 0.08), 0 24px 48px -12px rgba(17, 24, 39, 0.12)",
        "btn-primary":
          "0 2px 6px rgba(59, 91, 255, 0.28), inset 0 1px 0 rgba(255, 255, 255, 0.22)",
      },
    },
  },
  plugins: [],
};
