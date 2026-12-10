import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource-variable/eb-garamond'
import '@fontsource-variable/bricolage-grotesque'
import './styles.css'
import App from './App.jsx'
import { start } from './lib/store'

start()

createRoot(document.getElementById('root')).render(
	<StrictMode>
		<App />
	</StrictMode>,
)

if ('serviceWorker' in navigator && import.meta.env.PROD) {
	navigator.serviceWorker.register('/sw.js').catch(() => {
		// no offline support; the app still works online
	})
}
