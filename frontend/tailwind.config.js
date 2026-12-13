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
        highlight: "var(--highlight)",
        partial: "var(--partial)",
        unsupported: "var(--unsupported)",
        focus: "var(--focus)",
      },
      fontFamily: {
        sans: ['"IBM Plex Sans"', '"PingFang SC"', '"Microsoft YaHei"', "sans-serif"],
        serif: ['"Source Serif 4"', '"Noto Serif SC"', '"Songti SC"', "serif"],
      },
    },
  },
  plugins: [],
};
