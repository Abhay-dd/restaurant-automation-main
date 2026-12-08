import client from './client'

const data = (p) => p.then((r) => r.data)

export const authApi = {
  login: (body) => data(client.post('/auth/login', body)),
  logout: () => client.post('/auth/logout'),
  me: () => data(client.get('/auth/me')),
  outlets: () => data(client.get('/auth/outlets')),
  switchOutlet: (restaurant_id) => data(client.post('/auth/switch', { restaurant_id })),
  updateMe: (body) => data(client.patch('/auth/me', body)),
  changePassword: (current_password, new_password) =>
    client.post('/auth/change-password', { current_password, new_password }),
}

export const staffApi = {
  list: (params) => data(client.get('/staff', { params })),
  create: (body) => data(client.post('/staff', body)),
  update: (userId, body) => data(client.patch(`/staff/${userId}`, body)),
  setDuty: (userId, on_duty) => data(client.patch(`/staff/${userId}/duty`, { on_duty })),
  setOwnDuty: (on_duty) => data(client.patch('/staff/me/duty', { on_duty })),
  resetPassword: (userId, password) => client.post(`/staff/${userId}/reset-password`, { password }),
  shifts: (params) => data(client.get('/staff/shifts', { params })),
}

export const adminApi = {
  groups: () => data(client.get('/admin/groups')),
  createGroup: (name) => data(client.post('/admin/groups', { name })),
  updateGroup: (id, body) => data(client.patch(`/admin/groups/${id}`, body)),
  restaurants: () => data(client.get('/admin/restaurants')),
  restaurant: (id) => data(client.get(`/admin/restaurants/${id}`)),
  createRestaurant: (body) => data(client.post('/admin/restaurants', body)),
  updateRestaurant: (id, body) => data(client.patch(`/admin/restaurants/${id}`, body)),
  resetOwnerPassword: (id, password) => client.post(`/admin/restaurants/${id}/owner/reset-password`, { password }),
  audit: (params) => data(client.get('/admin/audit', { params })),
  alerts: () => data(client.get('/admin/alerts')),
  // Guarded purge: a bills export (download) within 24 h, then typed confirmation.
  restaurantExportUrl: (id) => `/api/v1/admin/restaurants/${id}/export.zip`,
  chainExportUrl: (id) => `/api/v1/admin/chains/${id}/export.zip`,
  purgeRestaurant: (id, confirm) => data(client.post(`/admin/restaurants/${id}/purge`, { confirm })),
  purgeChain: (id, confirm) => data(client.post(`/admin/chains/${id}/purge`, { confirm })),
  chains: () => data(client.get('/admin/chains')),
  chain: (id) => data(client.get(`/admin/chains/${id}`)),
  createChain: (body) => data(client.post('/admin/chains', body)),
  resetMasterPassword: (id) => data(client.post(`/admin/chains/${id}/master/password`)),
  updateChain: (id, body) => data(client.patch(`/admin/chains/${id}`, body)),
  addOutlet: (id, body) => data(client.post(`/admin/chains/${id}/outlets`, body)),
  provisionPending: (id, pid) => data(client.post(`/admin/chains/${id}/pending/${pid}/provision`)),
  dropPending: (id, pid) => data(client.delete(`/admin/chains/${id}/pending/${pid}`)),
  relink: (id, restaurant_id) => data(client.post(`/admin/chains/${id}/relink`, { restaurant_id })),
  merge: (id, source_chain_id) => data(client.post(`/admin/chains/${id}/merge`, { source_chain_id })),
  governance: (id) => data(client.get(`/admin/chains/${id}/governance`)),
  ownership: (id) => data(client.get(`/admin/chains/${id}/ownership`)),
  addSubOwner: (id, body) => data(client.post(`/admin/chains/${id}/sub-owners`, body)),
  updateSubOwner: (id, sid, body) => data(client.patch(`/admin/chains/${id}/sub-owners/${sid}`, body)),
  removeSubOwner: (id, sid) => data(client.delete(`/admin/chains/${id}/sub-owners/${sid}`)),
  assignOutlets: (id, assignments) => data(client.put(`/admin/chains/${id}/scopes`, { assignments })),
  independents: () => data(client.get('/admin/independents')),
  createIndependent: (body) => data(client.post('/admin/independents', body)),
  updateIndependent: (id, body) => data(client.patch(`/admin/independents/${id}`, body)),
}

export const menuApi = {
  categories: (params) => data(client.get('/menu/categories', { params })),
  createCategory: (body) => data(client.post('/menu/categories', body)),
  updateCategory: (id, body) => data(client.patch(`/menu/categories/${id}`, body)),
  dishes: (params) => data(client.get('/menu/dishes', { params })),
  createDish: (body) => data(client.post('/menu/dishes', body)),
  updateDish: (id, body) => data(client.patch(`/menu/dishes/${id}`, body)),
  setAvailability: (id, available) => data(client.patch(`/menu/dishes/${id}/availability`, { available })),
  setPortionAvailability: (id, portion, available) => data(client.patch(`/menu/dishes/${id}/availability`, { available, portion })),
  loadSample: () => data(client.post('/menu/sample')),
  // The photo file itself is the request body (no form encoding needed).
  uploadImage: (file) => data(client.post('/menu/images', file, { headers: { 'Content-Type': file.type || 'application/octet-stream' } })),
  reorderCategories: (ids) => data(client.put('/menu/categories/order', { ids })),
  reorderDishes: (category_id, ids) => data(client.put('/menu/dishes/order', { category_id, ids })),
}

export const tablesApi = {
  list: () => data(client.get('/tables')),
  create: (body) => data(client.post('/tables', body)),
  bulk: (count) => data(client.post('/tables/bulk', { count })),
  update: (id, body) => data(client.patch(`/tables/${id}`, body)),
  regenerate: (id) => data(client.post(`/tables/${id}/regenerate-token`)),
  qrBlob: (id, format) => client.get(`/tables/${id}/qr`, { params: { format }, responseType: 'blob' }),
}

// Guest pages: no login. Errors are handled by the page (a 401 here never redirects to login).
export const publicApi = {
  table: (slug, token) => data(client.get(`/public/${slug}/t/${token}`)),
  menu: (slug) => data(client.get(`/public/${slug}/menu`)),
  placeOrder: (slug, token, body) => data(client.post(`/public/${slug}/t/${token}/orders`, body)),
  order: (tracking) => data(client.get(`/public/orders/${tracking}`)),
  cancelOrder: (tracking) => data(client.patch(`/public/orders/${tracking}/cancel`)),
  bill: (token) => data(client.get(`/public/bills/${token}`)),
}

// Orders: waiter places, kitchen moves pending -> cooking -> ready, waiter serves, cashier bills the table.
export const ordersApi = {
  create: (body) => data(client.post('/orders', body)),
  active: (params) => data(client.get('/orders/active', { params })),
  readyFeed: (since) => data(client.get('/orders/ready-feed', { params: since ? { since } : {} })),
  openTables: () => data(client.get('/orders/open-tables')),
  table: (tableId) => data(client.get(`/orders/table/${tableId}`)),
  setStatus: (id, status, reason) => data(client.patch(`/orders/${id}/status`, { status, reason })),
}

// WhatsApp routing: bill feed -> cashier interface; directives: manager sends, staff read their own inbox.
export const whatsappApi = {
  config: () => data(client.get('/whatsapp/config')),
  saveKey: (api_key) => data(client.put('/whatsapp/config', { api_key })),
  checkKey: () => data(client.post('/whatsapp/config/check')),
  removeKey: () => client.delete('/whatsapp/config'),
  rules: () => data(client.get('/whatsapp/rules')),
  createRule: (body) => data(client.post('/whatsapp/rules', body)),
  deleteRule: (id) => client.delete(`/whatsapp/rules/${id}`),
  receiptUrl: (billId) => `/api/v1/bills/${billId}/receipt.pdf`,
  billFeed: (params) => data(client.get('/bills/whatsapp-feed', { params })),
  preview: (body) => data(client.post('/directives/preview', body)),
  sendDirective: (body) => data(client.post('/directives', body)),
  directives: () => data(client.get('/directives')),
  inbox: () => data(client.get('/directives/inbox')),
  ack: (id) => data(client.post(`/directives/${id}/ack`)),
}

// Reviews, loyalty tiers, data hygiene (one settings object per restaurant).
export const engagementApi = {
  settings: () => data(client.get('/crm/engagement')),
  save: (body) => data(client.put('/crm/engagement', body)),
  loyalty: () => data(client.get('/crm/loyalty')),
  hygiene: () => data(client.get('/crm/hygiene')),
  sweep: () => data(client.post('/crm/hygiene/sweep')),
  purge: (body) => data(client.post('/crm/hygiene/purge', body)),
}
export const SETTINGS_READONLY = ['hygiene_last_sweep_at', 'hygiene_next_sweep_at', 'review_preview', 'whatsapp_configured']

export const marketingApi = {
  cohorts: (params) => data(client.get('/crm/cohorts', { params })),
  setThreshold: (frequent_min) => client.put('/crm/settings', { frequent_min }),
  campaigns: () => data(client.get('/campaigns')),
  campaign: (id) => data(client.get(`/campaigns/${id}`)),
  createCampaign: (body) => data(client.post('/campaigns', body)),
  send: (id) => data(client.post(`/campaigns/${id}/send`)),
}

export const inventoryApi = {
  ingredients: (params) => data(client.get('/ingredients', { params })),
  createIngredient: (body) => data(client.post('/ingredients', body)),
  updateIngredient: (id, body) => data(client.patch(`/ingredients/${id}`, body)),
  stock: (kind, body) => data(client.post(`/stock/${kind}`, body)),
  movements: (params) => data(client.get('/stock/movements', { params })),
  recipes: () => data(client.get('/recipes')),
  putRecipe: (dishId, lines) => data(client.put(`/recipes/${dishId}`, { lines })),
  loadSample: () => data(client.post('/recipes/sample')),
}

export const billsApi = {
  create: (body) => data(client.post('/bills', body)),
  list: (params) => data(client.get('/bills', { params })),
  summary: (params) => data(client.get('/bills/summary', { params })),
  void: (id, reason) => data(client.post(`/bills/${id}/void`, { reason })),
  sendWhatsApp: (id) => data(client.post(`/bills/${id}/send-whatsapp`)),
  whatsappStatus: () => data(client.get('/bills/whatsapp-status')), // { connected, reason }: drives "Print bill"
}

export const financeApi = {
  expenses: (params) => data(client.get('/expenses', { params })),
  createExpense: (body) => data(client.post('/expenses', body)),
  updateExpense: (id, body) => data(client.patch(`/expenses/${id}`, body)),
  deleteExpense: (id) => client.delete(`/expenses/${id}`),
  customers: (params) => data(client.get('/customers', { params })),
  setConsent: (id, opt_in, wording_shown) => client.patch(`/customers/${id}/consent`, { opt_in, wording_shown }),
  summary: (params) => data(client.get('/dashboard/summary', { params })),
  hub: () => data(client.get('/dashboard/hub')),
  owner: (params) => data(client.get('/dashboard/owner', { params })),
}

// A fresh key per payment attempt: a retry of the SAME attempt reuses it, so nothing is billed twice.
export const newKey = () => (crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`).replace(/-/g, '')

export const todayIST = () => new Date(Date.now() + 5.5 * 3600 * 1000).toISOString().slice(0, 10)
export const inr = (v) => `₹${Number(v).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`

// Where each role starts working (login, and "/" for floor roles).
export const homeFor = (role) => ({ waiter: '/floor', kitchen: '/kitchen', cashier: '/pos' })[role] || '/'

export const PORTION_LABEL = { full: 'Full', half: 'Half', quarter: 'Quarter' }
// Portions a staff dish (from /menu/dishes) is sold in, with rupee prices.
export const dishPortions = (d) => Object.fromEntries(
  [['full', d.price], ['half', d.price_half], ['quarter', d.price_quarter]].filter(([, v]) => v),
)

// One date style everywhere (consistency): "8 Dec, 12:49 pm" and "8 Dec 2026".
export const fmtWhen = (t) => (t ? new Date(t).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' }) : '—')
export const fmtDay = (t) => (t ? new Date(t).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : '—')
