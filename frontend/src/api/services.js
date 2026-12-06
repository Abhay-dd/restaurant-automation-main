import client from './client'

const data = (p) => p.then((r) => r.data)

export const authApi = {
  login: (body) => data(client.post('/auth/login', body)),
  logout: () => client.post('/auth/logout'),
  me: () => data(client.get('/auth/me')),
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
}
