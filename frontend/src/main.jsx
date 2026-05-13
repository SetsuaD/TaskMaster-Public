import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'

/* Note: React StrictMode is intentionally NOT used here because it causes
   double mount/unmount cycles in development, which breaks long-lived
   WebSocket connections (the connection gets opened, immediately closed
   by the cleanup, then reopened — causing a 3-second reconnect loop).
   In production builds, StrictMode has no effect anyway. */
createRoot(document.getElementById('root')).render(
  <App />,
)
