/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    "./practice/templates/**/*.html",
    "./practice/**/*.py",
    "./practice/static/app.js",
  ],
  theme: {
    extend: {
      fontFamily: {
        sans: ['"Open Sans"', "ui-sans-serif", "system-ui", "sans-serif"],
        oswald: ["Oswald", "sans-serif"],
      },
    },
  },
  plugins: [],
};
