import axios from 'axios'

// Session lives in an httpOnly cookie set by the server: nothing is stored in JS.
const client = axios.create({
  baseURL: `${import.meta.env.VITE_API_URL || ''}/api/v1`,
  withCredentials: true,
})

let onUnauthenticated = () => {}
export const setUnauthenticatedHandler = (fn) => {
  onUnauthenticated = fn
}

client.interceptors.response.use(
  (res) => res,
  (err) => {
    const status = err.response?.status
    const code = err.response?.data?.error?.code
    const isLoginCall = err.config?.url?.endsWith('/auth/login')
    if (!isLoginCall && (status === 401 || code === 'RESTAURANT_SUSPENDED')) onUnauthenticated(code)
    return Promise.reject(err)
  },
)

export const errorMessage = (err) => {
  if (!err.response) return 'Cannot reach the server. Is the backend running (uv run python -m app)?'
  const error = err.response.data?.error
  if (!error && err.response.status >= 500) {
    return 'The server hit an error or is not running on port 8000. If it is running, check its terminal; after an update, run: uv run alembic upgrade head'
  }
  // A route that does not exist: the running backend is older than this screen.
  if (err.response.status === 404 && (error?.code === 'ROUTE_NOT_FOUND' || error?.message === 'Not Found')) {
    return 'The backend is out of date for this screen. Stop it and start it again (uv run python -m app), then reload.'
  }
  if (error?.details?.length) return error.details.map((d) => `${d.field}: ${d.message}`).join(', ')
  return error?.message || err.message || 'Something went wrong'
}

export default client
