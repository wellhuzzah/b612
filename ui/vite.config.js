import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
export default defineConfig({
	plugins: [react()],
	server: {
		host: '127.0.0.1',
		port: 5175,
		strictPort: true,
		// Mirrors Caddy: strip /api and send to uvicorn, which listens on 127.0.0.1 only
		proxy: {
			'/api': {
				// API_PORT lets a scratch API run beside the live service on 8002
				target: `http://127.0.0.1:${process.env.API_PORT || 8002}`,
				rewrite: (path) => path.replace(/^\/api/, ''),
			},
		},
	},
})
