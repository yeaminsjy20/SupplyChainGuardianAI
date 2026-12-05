/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        navy: {
          DEFAULT: '#0B1530',
          900: '#0B1530',
          800: '#132043',
          700: '#1B2C59',
        },
        teal: {
          DEFAULT: '#14B8A6',
          500: '#14B8A6',
          600: '#0D9488',
          50: '#F0FDFA',
        },
        page: '#F5F7FB',
      },
      fontFamily: {
        sans: ['"Inter"', '"Noto Sans Bengali"', 'system-ui', '-apple-system', 'sans-serif'],
      },
    },
  },
  plugins: [],
};
