import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'
import { brand } from './src/brand.ts'

/** Fills %BRAND_NAME% and %BRAND_DESCRIPTION% in index.html from src/brand.ts. */
function brandHtml(): Plugin {
  return {
    name: 'brand-html',
    transformIndexHtml: (html) =>
      html.replaceAll('%BRAND_NAME%', brand.name).replaceAll('%BRAND_DESCRIPTION%', brand.description),
  }
}

// The Django platform service, which answers the API, the MCP server and Git over HTTP.
const platform = 'http://localhost:8000'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), brandHtml()],
  server: {
    proxy: {
      '/api': platform,
      '/mcp': platform,
      '/git': platform,
    },
  },
})
