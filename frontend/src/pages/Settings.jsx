import { Link } from 'react-router-dom'
import Icon from '../components/Icon'
import { useAuth } from '../context/AuthContext'

// Settings hub (information-architecture.md, known debt D): set-and-forget screens live here,
// so the sidebar keeps only what managers use every day.
const ITEMS = [
  { to: '/whatsapp', icon: 'chat', title: 'WhatsApp API', text: 'Connect your WhatsApp Business number, see message delivery, and choose who gets which instructions.', roles: ['manager', 'owner'] },
  { to: '/hygiene', icon: 'shield', title: 'Data hygiene', text: 'Find duplicate or stale customer profiles, merge them, and erase data on request.', roles: ['manager'] },
  { to: '/tables', icon: 'tables', title: 'Tables & QR codes', text: 'Add tables, print QR codes, and replace a QR that has been lost or copied.', roles: ['manager', 'owner'] },
  { to: '/staff', icon: 'staff', title: 'Staff', text: 'Add people, set their role, reset passwords, and see who is on shift.', roles: ['manager', 'owner'] },
]

export default function Settings() {
  const { hasRole } = useAuth()
  return (
    <>
      <h1>Settings</h1>
      <p className="page-sub muted-text">Things you set up once and change now and then.</p>
      <ul className="settings-grid">
        {ITEMS.filter((i) => hasRole(...i.roles)).map((i) => (
          <li key={i.to}>
            <Link to={i.to} className="card settings-card">
              <span className="settings-icon" aria-hidden="true"><Icon name={i.icon} size={20} /></span>
              <span className="settings-text"><strong>{i.title}</strong><span className="small muted-text">{i.text}</span></span>
              <Icon name="arrow" size={18} className="settings-arrow" />
            </Link>
          </li>
        ))}
      </ul>
    </>
  )
}
