import { Link, Route, Routes } from 'react-router-dom'
import Dashboard from './pages/Dashboard.jsx'
import Viewer from './pages/Viewer.jsx'

export default function App() {
  return (
    <div className="app">
      <header className="topbar">
        <Link to="/" className="brand">
          <img src="/favicon.svg" alt="" width="28" height="28" />
          <span>HoloSurg<b>-X</b></span>
        </Link>
        <span className="tagline">Open-source AR pre-operative visualisation</span>
      </header>
      <Routes>
        <Route path="/" element={<Dashboard />} />
        <Route path="/study/:id" element={<Viewer />} />
      </Routes>
    </div>
  )
}
