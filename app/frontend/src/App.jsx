import { useEffect, useState } from 'react'

const STATUSES = { new: 'Новая', in_progress: 'В работе', done: 'Готова' }
const NODE_ROLES = { leader: 'лидер', sync_standby: 'синхронная реплика', replica: 'реплика', keycloak: 'реплика' }

async function api(path, method = 'GET', body) {
  const response = await fetch(`/api${path}`, {
    method,
    headers: body && { 'Content-Type': 'application/json' },
    body: body && JSON.stringify(body),
  })
  if (response.status === 204) return null
  const data = await response.json().catch(() => ({}))
  if (!response.ok) {
    const text = typeof data.detail === 'string' ? data.detail : 'Проверьте заполнение полей'
    throw Object.assign(new Error(response.status === 502 ? 'Сервер недоступен' : text), { status: response.status })
  }
  return data
}

function Nodes({ nodes }) {
  return (
    <ul className="nodes" aria-label="Узлы стенда">
      {nodes.map((node) => {
        const alive = ['running', 'streaming'].includes(node.state)
        return (
          <li key={node.name} className={alive ? 'alive' : 'down'}>
            <b>{node.name}</b> {alive ? NODE_ROLES[node.role] ?? node.role : 'не отвечает'}
          </li>
        )
      })}
    </ul>
  )
}

function NewTicket({ onCreate }) {
  async function submit(event) {
    event.preventDefault()
    const form = event.target
    if (await onCreate(Object.fromEntries(new FormData(form)))) form.reset()
  }
  return (
    <form className="new-ticket" onSubmit={submit}>
      <h2>Новая заявка</h2>
      <label>
        Устройство
        <input name="device" required minLength={2} maxLength={100} placeholder="Ноутбук Lenovo" />
      </label>
      <label>
        Что случилось
        <textarea name="problem" required minLength={2} maxLength={500} rows={4} placeholder="Не включается" />
      </label>
      <button>Создать заявку</button>
    </form>
  )
}

function Ticket({ ticket, canWork, canDelete, onStatus, onDelete }) {
  return (
    <li className="ticket">
      <span className="number">{ticket.id}</span>
      <div>
        <h3>{ticket.device}</h3>
        <p>{ticket.problem}</p>
        <small>
          {ticket.client}, {new Date(ticket.created_at).toLocaleString('ru-RU')}
          {ticket.master && `, мастер: ${ticket.master}`}
        </small>
      </div>
      <div className="actions">
        {canWork ? (
          <select
            aria-label={`Статус заявки ${ticket.id}`}
            className={ticket.status}
            value={ticket.status}
            onChange={(event) => onStatus(ticket.id, event.target.value)}
          >
            {Object.entries(STATUSES).map(([value, text]) => <option key={value} value={value}>{text}</option>)}
          </select>
        ) : (
          <span className={`status ${ticket.status}`}>{STATUSES[ticket.status]}</span>
        )}
        {canDelete && <button className="link" onClick={() => onDelete(ticket.id)}>Удалить</button>}
      </div>
    </li>
  )
}

export default function App() {
  const [user, setUser] = useState()
  const [tickets, setTickets] = useState([])
  const [nodes, setNodes] = useState([])
  const [error, setError] = useState('')

  async function refresh() {
    try {
      const me = await api('/me')
      setUser(me)
      setNodes(await api('/nodes'))
      setTickets(await api('/tickets'))
      setError('')
    } catch (problem) {
      if (problem.status === 401) setUser(null)
      else setError(problem.message)
    }
  }

  // Возвращает true, если действие выполнено
  async function act(path, method, body) {
    try {
      await api(path, method, body)
    } catch (problem) {
      setError(problem.message)
      return false
    }
    await refresh()
    return true
  }

  useEffect(() => {
    refresh()
    const timer = setInterval(refresh, 5000)
    return () => clearInterval(timer)
  }, [])

  if (user === undefined) return <main className="center">{error || 'Загрузка…'}</main>
  if (user === null) {
    return (
      <main className="center">
        <h1>Заявки на ремонт</h1>
        <p>Создавайте заявки и следите за их статусом.</p>
        <a className="button" href="/api/login">Войти через Keycloak</a>
      </main>
    )
  }

  const has = (...roles) => roles.some((role) => user.roles.includes(role))
  return (
    <>
      <header>
        <h1>Заявки на ремонт</h1>
        <Nodes nodes={nodes} />
        <div className="user">
          <span>{user.username}</span>
          {user.login_enabled && (
            <button className="link" onClick={() => act('/logout', 'POST')}>Выйти</button>
          )}
        </div>
      </header>
      {error && <p className="error" role="alert">{error}</p>}
      <main className="page">
        {has('client', 'admin') && <NewTicket onCreate={(ticket) => act('/tickets', 'POST', ticket)} />}
        <section>
          <h2>{has('master', 'admin') ? 'Все заявки' : 'Мои заявки'}</h2>
          {tickets.length === 0 && <p>Заявок пока нет.</p>}
          <ul className="tickets">
            {tickets.map((ticket) => (
              <Ticket
                key={ticket.id}
                ticket={ticket}
                canWork={has('master', 'admin')}
                canDelete={has('admin')}
                onStatus={(id, status) => act(`/tickets/${id}`, 'PATCH', { status })}
                onDelete={(id) => act(`/tickets/${id}`, 'DELETE')}
              />
            ))}
          </ul>
        </section>
      </main>
    </>
  )
}
