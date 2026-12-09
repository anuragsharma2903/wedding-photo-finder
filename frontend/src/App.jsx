import { Link, Route, Routes } from 'react-router-dom'
import AdminDashboard from './pages/AdminDashboard.jsx'
import AdminEvent from './pages/AdminEvent.jsx'
import GuestEvent from './pages/GuestEvent.jsx'
import Home from './pages/Home.jsx'
import Privacy from './pages/Privacy.jsx'

export default function App() {
  return (
    <div className="min-h-screen">
      <Routes>
        <Route path="/" element={<Home />} />
        <Route path="/admin" element={<AdminDashboard />} />
        <Route path="/admin/events/:id" element={<AdminEvent />} />
        <Route path="/event/:slug" element={<GuestEvent />} />
        <Route path="/privacy" element={<Privacy />} />
        <Route
          path="*"
          element={
            <div className="mx-auto max-w-md p-10 text-center">
              <h1 className="font-serif text-4xl">Page not found</h1>
              <Link className="btn-ghost mt-6" to="/">
                Go home
              </Link>
            </div>
          }
        />
      </Routes>
    </div>
  )
}
