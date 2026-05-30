import axios from 'axios'
import type {
  InitStatusResponse,
  AuthResponse,
  LoginRequest,
  RegisterRequest,
  ChangePasswordRequest,
  InitRequest,
  ErrorResponse,
} from '../types/auth'

const TOKEN_KEY = 'auth_token'

const api = axios.create({
  baseURL: '/api/v1',
})

// Inject Authorization header for authenticated requests
api.interceptors.request.use((config) => {
  const token = localStorage.getItem(TOKEN_KEY)
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// Transform error responses into typed errors
api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      localStorage.removeItem(TOKEN_KEY)
      if (window.location.pathname !== '/login') {
        window.location.href = '/login'
      }
    }

    if (error.response?.data && error.response.data.success === false) {
      const errData = error.response.data as ErrorResponse
      const apiError = new Error(errData.error) as Error & { code: string; status: number }
      apiError.code = errData.code
      apiError.status = error.response.status
      return Promise.reject(apiError)
    }
    return Promise.reject(error)
  }
)

export { api, TOKEN_KEY }

export async function checkInitStatus(): Promise<InitStatusResponse> {
  const { data } = await api.get<InitStatusResponse>('/auth/init-status')
  return data
}

export async function initializeAdmin(payload: InitRequest): Promise<AuthResponse> {
  const { data } = await api.post<AuthResponse>('/auth/init', payload)
  return data
}

export async function login(payload: LoginRequest): Promise<AuthResponse> {
  const { data } = await api.post<AuthResponse>('/auth/login', payload)
  return data
}

export async function register(payload: RegisterRequest): Promise<AuthResponse> {
  const { data } = await api.post<AuthResponse>('/auth/register', payload)
  return data
}

export async function logout(): Promise<{ success: boolean }> {
  const { data } = await api.post<{ success: boolean }>('/auth/logout')
  return data
}

export async function changePassword(payload: ChangePasswordRequest): Promise<{ success: boolean }> {
  const { data } = await api.post<{ success: boolean }>('/auth/change-password', payload)
  return data
}
