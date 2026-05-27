<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { useAuth } from '@/composables/useAuth'
import { checkInitStatus } from '@/api/auth'

const router = useRouter()
const route = useRoute()
const { login, register, initAdmin, isAuthenticated } = useAuth()

// --- UI state ---
const showPassword = ref(false)

// --- View state ---
type ViewMode = 'loading' | 'init' | 'login' | 'register'
const viewMode = ref<ViewMode>('loading')
const isSubmitting = ref(false)
const errorMessage = ref('')
const successMessage = ref('')

// --- HTTPS warning ---
const isInsecureProduction = computed(() => {
  const isDev = import.meta.env.DEV || window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1'
  return !isDev && window.location.protocol !== 'https:'
})

// --- Init form state ---
const initForm = reactive({
  password: '',
  confirm_password: '',
})

// --- Login form state ---
const loginForm = reactive({
  username: '',
  password: '',
})

// --- Registration form state ---
const registerForm = reactive({
  username: '',
  password: '',
  confirm_password: '',
})

// --- Client-side validation for registration ---
const registerErrors = computed(() => {
  const errors: { username?: string; password?: string; confirm_password?: string } = {}

  if (registerForm.username.length > 0 && registerForm.username.length > 64) {
    errors.username = 'Username cannot exceed 64 characters'
  }

  if (registerForm.password.length > 0) {
    if (registerForm.password.length < 8) {
      errors.password = 'Password must be between 8 and 32 characters'
    } else if (registerForm.password.length > 32) {
      errors.password = 'Password must be between 8 and 32 characters'
    }
  }

  if (registerForm.confirm_password.length > 0 && registerForm.password !== registerForm.confirm_password) {
    errors.confirm_password = 'Passwords do not match'
  }

  return errors
})

const isRegisterFormValid = computed(() => {
  return (
    registerForm.username.length >= 1 &&
    registerForm.username.length <= 64 &&
    registerForm.password.length >= 8 &&
    registerForm.password.length <= 32 &&
    registerForm.password === registerForm.confirm_password
  )
})

// --- Init status check ---
onMounted(async () => {
  if (isAuthenticated.value) {
    const returnUrl = (route.query.returnUrl as string) || '/agents'
    router.replace(returnUrl)
    return
  }

  try {
    const status = await checkInitStatus()
    viewMode.value = status.initialized ? 'login' : 'init'
  } catch {
    errorMessage.value = 'System unavailable, please try again later'
    viewMode.value = 'login'
  }
})

// --- Init form submit ---
async function handleInit() {
  errorMessage.value = ''

  if (initForm.password.length < 8) {
    errorMessage.value = 'Password must be at least 8 characters'
    return
  }
  if (initForm.password.length > 32) {
    errorMessage.value = 'Password cannot exceed 32 characters'
    return
  }
  if (initForm.password !== initForm.confirm_password) {
    errorMessage.value = 'Passwords do not match'
    return
  }

  isSubmitting.value = true
  try {
    await initAdmin(initForm.password, initForm.confirm_password)
    successMessage.value = 'Admin password set successfully. Please log in.'
    viewMode.value = 'login'
    loginForm.username = 'admin'
    loginForm.password = ''
  } catch (err: unknown) {
    const error = err as Error & { code?: string }
    if (error.code === 'INIT_ALREADY_DONE') {
      errorMessage.value = 'System is already initialized'
      viewMode.value = 'login'
    } else {
      errorMessage.value = error.message || 'Initialization failed, please try again'
    }
  } finally {
    isSubmitting.value = false
  }
}

// --- Login form submit ---
async function handleLogin() {
  errorMessage.value = ''

  if (!loginForm.username.trim() || !loginForm.password) {
    errorMessage.value = 'Username and password cannot be empty'
    return
  }

  isSubmitting.value = true
  try {
    await login(loginForm.username, loginForm.password)
    const returnUrl = (route.query.returnUrl as string) || '/agents'
    router.replace(returnUrl)
  } catch (err: unknown) {
    const error = err as Error & { code?: string }
    switch (error.code) {
      case 'INVALID_CREDENTIALS':
        errorMessage.value = 'Invalid username or password'
        break
      case 'ACCOUNT_PENDING':
        errorMessage.value = 'Your account is pending admin approval, please wait'
        break
      case 'ACCOUNT_REJECTED':
        errorMessage.value = 'Your registration was rejected, please contact an admin'
        break
      case 'ACCOUNT_SUSPENDED':
        errorMessage.value = 'Your account is suspended, please contact an admin'
        break
      case 'ACCOUNT_LOCKED':
        errorMessage.value = 'Account temporarily locked, please try again in 15 mins'
        break
      default:
        errorMessage.value = error.message || 'Login failed, please try again'
    }
  } finally {
    isSubmitting.value = false
  }
}

// --- Registration form submit ---
async function handleRegister() {
  errorMessage.value = ''
  successMessage.value = ''

  // Client-side validation
  if (!registerForm.username.trim()) {
    errorMessage.value = 'Username cannot be empty'
    return
  }
  if (registerForm.username.length > 64) {
    errorMessage.value = 'Username cannot exceed 64 characters'
    return
  }
  if (registerForm.password.length < 8 || registerForm.password.length > 32) {
    errorMessage.value = 'Password must be between 8 and 32 characters'
    return
  }
  if (registerForm.password !== registerForm.confirm_password) {
    errorMessage.value = 'Passwords do not match'
    return
  }

  isSubmitting.value = true
  try {
    await register(registerForm.username, registerForm.password, registerForm.confirm_password)
    successMessage.value = 'Registration successful, please wait for admin approval'
    // Switch back to login after 3 seconds
    setTimeout(() => {
      successMessage.value = ''
      viewMode.value = 'login'
      registerForm.username = ''
      registerForm.password = ''
      registerForm.confirm_password = ''
    }, 3000)
  } catch (err: unknown) {
    const error = err as Error & { code?: string }
    switch (error.code) {
      case 'USERNAME_TAKEN':
        errorMessage.value = 'Username is already taken'
        break
      case 'PASSWORD_POLICY_VIOLATION':
        errorMessage.value = 'Password must be between 8 and 32 characters'
        break
      case 'PASSWORD_MISMATCH':
        errorMessage.value = 'Passwords do not match'
        break
      default:
        errorMessage.value = error.message || 'Registration failed, please try again'
    }
  } finally {
    isSubmitting.value = false
  }
}

// --- View mode switching ---
function switchToRegister() {
  errorMessage.value = ''
  successMessage.value = ''
  viewMode.value = 'register'
  showPassword.value = false
  showConfirmPassword.value = false
}

function switchToLogin() {
  errorMessage.value = ''
  successMessage.value = ''
  viewMode.value = 'login'
  showPassword.value = false
  showConfirmPassword.value = false
}

function retryInit() {
  errorMessage.value = ''
  viewMode.value = 'loading'
  checkInitStatus()
    .then((status) => {
      viewMode.value = status.initialized ? 'login' : 'init'
    })
    .catch(() => {
      errorMessage.value = 'System unavailable, please try again later'
      viewMode.value = 'login'
    })
}
</script>

<template>
  <div class="flex min-h-screen items-center justify-center bg-slate-50 px-4">
    <div class="w-full max-w-sm">
      <!-- Logo / Title -->
      <div class="mb-8 text-center">
        <h1 class="text-2xl font-bold text-slate-900">AgentRegistry</h1>
        <p class="mt-1 text-sm text-slate-500">
          <template v-if="viewMode === 'init'">Set initial admin password</template>
          <template v-else-if="viewMode === 'register'">Register a new account</template>
          <template v-else>Log in to continue</template>
        </p>
      </div>

      <!-- HTTPS Warning -->
      <div
        v-if="isInsecureProduction"
        class="mb-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-700"
      >
        <svg xmlns="http://www.w3.org/2000/svg" class="mb-0.5 mr-1 inline-block h-4 w-4" viewBox="0 0 20 20" fill="currentColor">
          <path fill-rule="evenodd" d="M8.257 3.099c.765-1.36 2.722-1.36 3.486 0l5.58 9.92c.75 1.334-.213 2.98-1.742 2.98H4.42c-1.53 0-2.493-1.646-1.743-2.98l5.58-9.92zM11 13a1 1 0 11-2 0 1 1 0 012 0zm-1-8a1 1 0 00-1 1v3a1 1 0 002 0V6a1 1 0 00-1-1z" clip-rule="evenodd" />
        </svg>
        Insecure connection, password may be intercepted
      </div>

      <!-- Loading state -->
      <div v-if="viewMode === 'loading'" class="flex flex-col items-center justify-center py-12">
        <svg class="h-8 w-8 animate-spin text-slate-400" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24">
          <circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle>
          <path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>
        </svg>
        <p class="mt-3 text-sm text-slate-500">Checking system status...</p>
      </div>

      <!-- Init form -->
      <form v-else-if="viewMode === 'init'" @submit.prevent="handleInit" class="space-y-4">
        <div>
          <label for="init-password" class="block text-sm font-medium text-slate-700">Admin Password</label>
          <div class="relative mt-1">
            <input
              id="init-password"
              v-model="initForm.password"
              :type="showPassword ? 'text' : 'password'"
              autocomplete="new-password"
              required
              class="block w-full rounded-lg border border-slate-200 bg-white px-3 py-2 pr-10 text-sm text-slate-900 placeholder-slate-400 focus:border-slate-400 focus:outline-none focus:ring-1 focus:ring-slate-400"
              placeholder="Min 8 characters"
            />
            <button
              type="button"
              class="absolute inset-y-0 right-0 flex items-center pr-3 text-slate-400 hover:text-slate-600 focus:outline-none"
              @click="showPassword = !showPassword"
              tabindex="-1"
            >
              <svg v-if="!showPassword" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke-width="1.5" stroke="currentColor" class="h-5 w-5">
                <path stroke-linecap="round" stroke-linejoin="round" d="M2.036 12.322a1.012 1.012 0 0 1 0-.639C3.423 7.51 7.36 4.5 12 4.5c4.638 0 8.573 3.007 9.963 7.178.07.207.07.431 0 .639C20.577 16.49 16.64 19.5 12 19.5c-4.638 0-8.573-3.007-9.963-7.178Z" />
                <path stroke-linecap="round" stroke-linejoin="round" d="M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z" />
              </svg>
              <svg v-else xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke-width="1.5" stroke="currentColor" class="h-5 w-5">
                <path stroke-linecap="round" stroke-linejoin="round" d="M3.98 8.223A10.477 10.477 0 0 0 1.934 12C3.226 16.338 7.244 19.5 12 19.5c.993 0 1.953-.138 2.863-.395M6.228 6.228A10.45 10.45 0 0 1 12 4.5c4.756 0 8.773 3.162 10.065 7.498a10.523 10.523 0 0 1-4.293 5.774M6.228 6.228 3 3m3.228 3.228 3.65 3.65m7.894 7.894L21 21m-3.228-3.228-3.65-3.65m0 0a3 3 0 1 0-4.243-4.243m4.242 4.242L9.88 9.88" />
              </svg>
            </button>
          </div>
        </div>
        <div>
          <label for="init-confirm" class="block text-sm font-medium text-slate-700">Confirm Password</label>
          <div class="relative mt-1">
            <input
              id="init-confirm"
              v-model="initForm.confirm_password"
              :type="showPassword ? 'text' : 'password'"
              autocomplete="new-password"
              required
              class="block w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 placeholder-slate-400 focus:border-slate-400 focus:outline-none focus:ring-1 focus:ring-slate-400"
              placeholder="Enter password again"
            />
          </div>
        </div>

        <!-- Error message -->
        <div v-if="errorMessage" class="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
          {{ errorMessage }}
        </div>

        <button
          type="submit"
          :disabled="isSubmitting"
          class="w-full rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-medium text-white transition-colors hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {{ isSubmitting ? 'Setting...' : 'Set Admin Password' }}
        </button>
      </form>

      <!-- Login form -->
      <form v-else-if="viewMode === 'login'" @submit.prevent="handleLogin" class="space-y-4">
        <!-- Success message -->
        <div v-if="successMessage" class="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-700">
          {{ successMessage }}
        </div>

        <div>
          <label for="login-username" class="block text-sm font-medium text-slate-700">Username</label>
          <input
            id="login-username"
            v-model="loginForm.username"
            type="text"
            autocomplete="username"
            required
            class="mt-1 block w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 placeholder-slate-400 focus:border-slate-400 focus:outline-none focus:ring-1 focus:ring-slate-400"
            placeholder="Enter username"
          />
        </div>
        <div>
          <label for="login-password" class="block text-sm font-medium text-slate-700">Password</label>
          <div class="relative mt-1">
            <input
              id="login-password"
              v-model="loginForm.password"
              :type="showPassword ? 'text' : 'password'"
              autocomplete="current-password"
              required
              class="block w-full rounded-lg border border-slate-200 bg-white px-3 py-2 pr-10 text-sm text-slate-900 placeholder-slate-400 focus:border-slate-400 focus:outline-none focus:ring-1 focus:ring-slate-400"
              placeholder="Enter password"
            />
            <button
              type="button"
              class="absolute inset-y-0 right-0 flex items-center pr-3 text-slate-400 hover:text-slate-600 focus:outline-none"
              @click="showPassword = !showPassword"
              tabindex="-1"
            >
              <svg v-if="!showPassword" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke-width="1.5" stroke="currentColor" class="h-5 w-5">
                <path stroke-linecap="round" stroke-linejoin="round" d="M2.036 12.322a1.012 1.012 0 0 1 0-.639C3.423 7.51 7.36 4.5 12 4.5c4.638 0 8.573 3.007 9.963 7.178.07.207.07.431 0 .639C20.577 16.49 16.64 19.5 12 19.5c-4.638 0-8.573-3.007-9.963-7.178Z" />
                <path stroke-linecap="round" stroke-linejoin="round" d="M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z" />
              </svg>
              <svg v-else xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke-width="1.5" stroke="currentColor" class="h-5 w-5">
                <path stroke-linecap="round" stroke-linejoin="round" d="M3.98 8.223A10.477 10.477 0 0 0 1.934 12C3.226 16.338 7.244 19.5 12 19.5c.993 0 1.953-.138 2.863-.395M6.228 6.228A10.45 10.45 0 0 1 12 4.5c4.756 0 8.773 3.162 10.065 7.498a10.523 10.523 0 0 1-4.293 5.774M6.228 6.228 3 3m3.228 3.228 3.65 3.65m7.894 7.894L21 21m-3.228-3.228-3.65-3.65m0 0a3 3 0 1 0-4.243-4.243m4.242 4.242L9.88 9.88" />
              </svg>
            </button>
          </div>
        </div>

        <!-- Error message -->
        <div v-if="errorMessage" class="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
          {{ errorMessage }}
        </div>

        <button
          type="submit"
          :disabled="isSubmitting"
          class="w-full rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-medium text-white transition-colors hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {{ isSubmitting ? 'Logging in...' : 'Log In' }}
        </button>

        <!-- Register link -->
        <p class="text-center text-sm text-slate-500">
          Don't have an account?
          <a
            href="#"
            class="font-medium text-slate-700 hover:text-slate-900 transition-colors"
            @click.prevent="switchToRegister"
          >Register</a>
        </p>
      </form>

      <!-- Registration form -->
      <form v-else-if="viewMode === 'register'" @submit.prevent="handleRegister" class="space-y-4">
        <!-- Success message -->
        <div v-if="successMessage" class="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-700">
          {{ successMessage }}
        </div>

        <template v-if="!successMessage">
          <div>
            <label for="reg-username" class="block text-sm font-medium text-slate-700">Username</label>
            <input
              id="reg-username"
              v-model="registerForm.username"
              type="text"
              autocomplete="username"
              required
              maxlength="64"
              class="mt-1 block w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 placeholder-slate-400 focus:border-slate-400 focus:outline-none focus:ring-1 focus:ring-slate-400"
              placeholder="1-64 characters"
            />
            <p v-if="registerErrors.username" class="mt-1 text-xs text-red-600">{{ registerErrors.username }}</p>
          </div>
          <div>
            <label for="reg-password" class="block text-sm font-medium text-slate-700">Password</label>
            <div class="relative mt-1">
              <input
                id="reg-password"
                v-model="registerForm.password"
                :type="showPassword ? 'text' : 'password'"
                autocomplete="new-password"
                required
                class="block w-full rounded-lg border border-slate-200 bg-white px-3 py-2 pr-10 text-sm text-slate-900 placeholder-slate-400 focus:border-slate-400 focus:outline-none focus:ring-1 focus:ring-slate-400"
                placeholder="8-32 characters"
              />
              <button
                type="button"
                class="absolute inset-y-0 right-0 flex items-center pr-3 text-slate-400 hover:text-slate-600 focus:outline-none"
                @click="showPassword = !showPassword"
                tabindex="-1"
              >
                <svg v-if="!showPassword" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke-width="1.5" stroke="currentColor" class="h-5 w-5">
                  <path stroke-linecap="round" stroke-linejoin="round" d="M2.036 12.322a1.012 1.012 0 0 1 0-.639C3.423 7.51 7.36 4.5 12 4.5c4.638 0 8.573 3.007 9.963 7.178.07.207.07.431 0 .639C20.577 16.49 16.64 19.5 12 19.5c-4.638 0-8.573-3.007-9.963-7.178Z" />
                  <path stroke-linecap="round" stroke-linejoin="round" d="M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z" />
                </svg>
                <svg v-else xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke-width="1.5" stroke="currentColor" class="h-5 w-5">
                  <path stroke-linecap="round" stroke-linejoin="round" d="M3.98 8.223A10.477 10.477 0 0 0 1.934 12C3.226 16.338 7.244 19.5 12 19.5c.993 0 1.953-.138 2.863-.395M6.228 6.228A10.45 10.45 0 0 1 12 4.5c4.756 0 8.773 3.162 10.065 7.498a10.523 10.523 0 0 1-4.293 5.774M6.228 6.228 3 3m3.228 3.228 3.65 3.65m7.894 7.894L21 21m-3.228-3.228-3.65-3.65m0 0a3 3 0 1 0-4.243-4.243m4.242 4.242L9.88 9.88" />
                </svg>
              </button>
            </div>
            <p v-if="registerErrors.password" class="mt-1 text-xs text-red-600">{{ registerErrors.password }}</p>
          </div>
          <div>
            <label for="reg-confirm" class="block text-sm font-medium text-slate-700">Confirm Password</label>
            <div class="relative mt-1">
              <input
                id="reg-confirm"
                v-model="registerForm.confirm_password"
                :type="showPassword ? 'text' : 'password'"
                autocomplete="new-password"
                required
                class="block w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 placeholder-slate-400 focus:border-slate-400 focus:outline-none focus:ring-1 focus:ring-slate-400"
                placeholder="Enter password again"
              />
            </div>
            <p v-if="registerErrors.confirm_password" class="mt-1 text-xs text-red-600">{{ registerErrors.confirm_password }}</p>
          </div>

          <!-- Error message -->
          <div v-if="errorMessage" class="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
            {{ errorMessage }}
          </div>

          <button
            type="submit"
            :disabled="isSubmitting || !isRegisterFormValid"
            class="w-full rounded-lg bg-slate-900 px-4 py-2.5 text-sm font-medium text-white transition-colors hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {{ isSubmitting ? 'Registering...' : 'Register' }}
          </button>
        </template>

        <!-- Back to login link -->
        <p class="text-center text-sm text-slate-500">
          Already have an account?
          <a
            href="#"
            class="font-medium text-slate-700 hover:text-slate-900 transition-colors"
            @click.prevent="switchToLogin"
          >Back to login</a>
        </p>
      </form>

      <!-- Retry button for system unavailable -->
      <div v-if="viewMode === 'login' && errorMessage === 'System unavailable, please try again later'" class="mt-4 text-center">
        <button
          @click="retryInit"
          class="text-sm font-medium text-slate-600 hover:text-slate-900 transition-colors"
        >
          Retry connection
        </button>
      </div>
    </div>
  </div>
</template>
