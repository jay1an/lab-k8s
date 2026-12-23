import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
import { returnFolder } from './lib/trainingPicker'
import './styles.css'

const root = document.getElementById('root')
if (!root) throw new Error('Root element missing')

if (!returnFolder(root)) ReactDOM.createRoot(root).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
)
