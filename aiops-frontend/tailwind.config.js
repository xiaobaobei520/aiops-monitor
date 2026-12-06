/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{vue,js}'],
  theme: {
    extend: {
      colors: {
        // 飞书设计语言色板
        primary: '#3370ff',       // 飞书蓝
        primaryHover: '#2b5fd9',
        page: '#f2f3f5',          // 页面底色
        panel: '#ffffff',         // 卡片白
        subtle: '#f5f6f7',        // 卡片内嵌套块浅灰
        edge: '#e5e6eb',          // 分割线/边框
        ink: '#1f2329',           // 主文字
        sub: '#646a73',           // 次要文字
        muted: '#8f959e',         // 弱文字/占位
      },
      boxShadow: {
        card: '0 1px 2px rgba(31,35,41,0.06), 0 1px 4px rgba(31,35,41,0.04)',
      },
    },
  },
  plugins: [],
}
