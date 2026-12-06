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
  const error = err.response?.data?.error
  if (error?.details?.length) return error.details.map((d) => `${d.field}: ${d.message}`).join(', ')
  return error?.message || err.message || 'Something went wrong'
}

export default client
