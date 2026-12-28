/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        obsidian: '#101114',
        surface: '#191B20',
        'surface-2': '#22252C',
        accent: '#C6FF3D',
        'accent-hover': '#B4F024',
        muted: '#A0A3AA',
        line: '#2A2E37',
      },
      fontFamily: {
        display: ['"Space Grotesk"', 'system-ui', 'sans-serif'],
        sans: ['Inter', 'system-ui', 'sans-serif'],
      },
      boxShadow: {
        glow: '0 0 28px rgba(198, 255, 61, 0.16)',
      },
    },
  },
  plugins: [],
}
