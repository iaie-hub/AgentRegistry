<script setup lang="ts">
import { ref, computed, onMounted, nextTick } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { fetchAgent, sendMessage } from '../api/registry'
import type { AgentRecord } from '../types/agent'

const route = useRoute()
const router = useRouter()

const agentId = computed(() => route.params.id as string)
const agent = ref<AgentRecord | null>(null)
const loadError = ref<string | null>(null)

// ---------------------------------------------------------------------------
// Topic options built from agent.topics
// ---------------------------------------------------------------------------

interface TopicOption {
  label: string
  value: string
}

const topicOptions = computed<TopicOption[]>(() => {
  if (!agent.value) return []
  const t = agent.value.topics
  const opts: TopicOption[] = []
  opts.push({ label: `unicast: ${t.unicast}`, value: t.unicast })
  for (const mc of t.multicast) {
    opts.push({ label: `multicast: ${mc}`, value: mc })
  }
  opts.push({ label: `broadcast: ${t.broadcast}`, value: t.broadcast })
  return opts
})

const selectedTopic = ref('')

// ---------------------------------------------------------------------------
// Chat messages
// ---------------------------------------------------------------------------

type MessageStatus = 'sending' | 'sent' | 'error'

interface ChatMessage {
  id: string
  role: 'user' | 'system'
  content: string
  topic?: string
  status: MessageStatus
  errorText?: string
  timestamp: Date
}

const messages = ref<ChatMessage[]>([])
const messagesEl = ref<HTMLElement | null>(null)

function scrollToBottom() {
  nextTick(() => {
    if (messagesEl.value) {
      messagesEl.value.scrollTop = messagesEl.value.scrollHeight
    }
  })
}

// ---------------------------------------------------------------------------
// Input
// ---------------------------------------------------------------------------

const inputText = ref('')
const sending = ref(false)

function handleKeydown(e: KeyboardEvent) {
  if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
    e.preventDefault()
    submitMessage()
  }
}

async function submitMessage() {
  const text = inputText.value.trim()
  if (!text || sending.value || !selectedTopic.value) return

  const msgId = crypto.randomUUID()
  const userMsg: ChatMessage = {
    id: msgId,
    role: 'user',
    content: text,
    topic: selectedTopic.value,
    status: 'sending',
    timestamp: new Date(),
  }
  messages.value.push(userMsg)
  inputText.value = ''
  sending.value = true
  scrollToBottom()

  try {
    const res = await sendMessage({
      topics: [selectedTopic.value],
      content: text,
    })
    const result = res.results[0]
    userMsg.status = result.success ? 'sent' : 'error'
    if (!result.success) {
      userMsg.errorText = result.error ?? 'Delivery failed'
    }
  } catch (e: unknown) {
    userMsg.status = 'error'
    userMsg.errorText = e instanceof Error ? e.message : 'Network error'
  } finally {
    sending.value = false
    scrollToBottom()
  }
}

function clearMessages() {
  messages.value = []
}

// ---------------------------------------------------------------------------
// Lifecycle
// ---------------------------------------------------------------------------

onMounted(async () => {
  try {
    agent.value = await fetchAgent(agentId.value)
    // Default to unicast topic
    if (topicOptions.value.length > 0) {
      selectedTopic.value = topicOptions.value[0].value
    }
    // Welcome system message
    messages.value.push({
      id: crypto.randomUUID(),
      role: 'system',
      content: `Connected to agent "${agent.value.card.name}". Select a topic and send a message to test.`,
      status: 'sent',
      timestamp: new Date(),
    })
  } catch (e: unknown) {
    loadError.value = e instanceof Error ? e.message : 'Failed to load agent'
  }
})
</script>

<template>
  <div class="flex flex-col h-[calc(100vh-8rem)] max-w-5xl mx-auto">

    <!-- Load error -->
    <div v-if="loadError" class="rounded-lg border border-red-200 bg-red-50 p-6 text-center">
      <p class="text-red-700 font-medium">Failed to load agent</p>
      <p class="text-red-600 text-sm mt-1">{{ loadError }}</p>
      <button
        class="mt-4 px-4 py-2 text-sm font-medium text-red-700 bg-red-100 rounded-md hover:bg-red-200 transition-colors duration-200 cursor-pointer"
        @click="router.back()"
      >
        Go Back
      </button>
    </div>

    <template v-else>
      <!-- Top bar -->
      <div class="flex items-center justify-between mb-4 shrink-0">
        <router-link
          :to="{ name: 'agent-detail', params: { id: agentId } }"
          class="inline-flex items-center gap-1.5 text-sm text-slate-600 hover:text-slate-900 transition-colors duration-200 cursor-pointer"
        >
          <svg class="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M19 12H5" />
            <path d="M12 19l-7-7 7-7" />
          </svg>
          Back to Detail
        </router-link>

        <div class="flex items-center gap-3">
          <span class="text-sm font-medium text-slate-700">
            {{ agent?.card.name ?? '…' }}
            <span class="text-slate-400 font-normal">· Test</span>
          </span>
          <button
            v-if="messages.length > 1"
            class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium text-slate-600 bg-slate-100 hover:bg-slate-200 transition-colors duration-200 cursor-pointer"
            @click="clearMessages"
          >
            <svg class="w-3.5 h-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <polyline points="3 6 5 6 21 6" />
              <path d="M19 6l-1 14H6L5 6" />
              <path d="M10 11v6M14 11v6" />
              <path d="M9 6V4h6v2" />
            </svg>
            Clear
          </button>
        </div>
      </div>

      <!-- Chat area -->
      <div
        ref="messagesEl"
        class="flex-1 overflow-y-auto rounded-lg border border-slate-200 bg-slate-50 p-4 space-y-4 min-h-0"
      >
        <div
          v-for="msg in messages"
          :key="msg.id"
          :class="msg.role === 'user' ? 'flex justify-end' : 'flex justify-start'"
        >
          <!-- System notice -->
          <div
            v-if="msg.role === 'system'"
            class="text-xs text-slate-400 italic text-center w-full py-1"
          >
            {{ msg.content }}
          </div>

          <!-- User bubble -->
          <div v-else class="max-w-[75%] flex flex-col items-end gap-1">
            <!-- Topic badge -->
            <span class="text-[10px] font-mono text-slate-400 px-1">{{ msg.topic }}</span>

            <div
              class="px-4 py-2.5 rounded-2xl rounded-tr-sm text-sm leading-relaxed"
              :class="msg.status === 'error'
                ? 'bg-red-50 text-red-700 border border-red-200'
                : 'bg-indigo-600 text-white'"
            >
              {{ msg.content }}
            </div>

            <!-- Status row -->
            <div class="flex items-center gap-1.5 text-[10px] text-slate-400">
              <!-- Sending spinner -->
              <svg v-if="msg.status === 'sending'" class="w-3 h-3 animate-spin" viewBox="0 0 24 24" fill="none">
                <circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4" />
                <path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" />
              </svg>
              <!-- Sent check -->
              <svg v-else-if="msg.status === 'sent'" class="w-3 h-3 text-indigo-400" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
                <polyline points="20 6 9 17 4 12" />
              </svg>
              <!-- Error icon -->
              <svg v-else class="w-3 h-3 text-red-400" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
                <circle cx="12" cy="12" r="10" />
                <line x1="12" y1="8" x2="12" y2="12" />
                <line x1="12" y1="16" x2="12.01" y2="16" />
              </svg>

              <span v-if="msg.status === 'sending'">Sending…</span>
              <span v-else-if="msg.status === 'sent'">Sent · {{ msg.timestamp.toLocaleTimeString() }}</span>
              <span v-else class="text-red-400">{{ msg.errorText }}</span>
            </div>

            <!-- Reply placeholder -->
            <div
              v-if="msg.status === 'sent'"
              class="self-start max-w-full mt-1 px-4 py-2.5 rounded-2xl rounded-tl-sm bg-white border border-slate-200 text-sm text-slate-400 italic flex items-center gap-2"
            >
              <svg class="w-3.5 h-3.5 shrink-0 text-slate-300" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <path d="M21 15a2 2 0 01-2 2H7l-4 4V5a2 2 0 012-2h14a2 2 0 012 2z" />
              </svg>
              Reply via WebSocket — coming soon
            </div>
          </div>
        </div>

        <!-- Empty state -->
        <div v-if="messages.length === 0" class="flex flex-col items-center justify-center h-full text-slate-400 gap-2">
          <svg class="w-10 h-10 text-slate-300" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <path d="M21 15a2 2 0 01-2 2H7l-4 4V5a2 2 0 012-2h14a2 2 0 012 2z" />
          </svg>
          <p class="text-sm">No messages yet. Send one below.</p>
        </div>
      </div>

      <!-- Input area -->
      <div class="mt-3 rounded-lg border border-slate-200 bg-white p-3 space-y-2 shrink-0">
        <!-- Topic selector -->
        <div class="flex items-center gap-2">
          <label class="text-xs font-medium text-slate-500 shrink-0">Topic</label>
          <select
            v-model="selectedTopic"
            class="flex-1 text-xs font-mono text-slate-700 bg-slate-50 border border-slate-200 rounded-md px-2 py-1.5 focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:border-transparent cursor-pointer"
          >
            <option v-for="opt in topicOptions" :key="opt.value" :value="opt.value">
              {{ opt.label }}
            </option>
          </select>
        </div>

        <!-- Text input + send button -->
        <div class="flex items-end gap-2">
          <textarea
            v-model="inputText"
            rows="3"
            placeholder="Type a message… (⌘ Enter to send)"
            class="flex-1 resize-none text-sm text-slate-800 placeholder-slate-400 bg-slate-50 border border-slate-200 rounded-lg px-3 py-2 focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:border-transparent"
            :disabled="sending"
            @keydown="handleKeydown"
          />
          <button
            class="inline-flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium transition-colors duration-200 cursor-pointer shrink-0 self-end"
            :class="inputText.trim() && selectedTopic && !sending
              ? 'bg-indigo-600 text-white hover:bg-indigo-700'
              : 'bg-slate-100 text-slate-400 cursor-not-allowed'"
            :disabled="!inputText.trim() || !selectedTopic || sending"
            @click="submitMessage"
          >
            <svg v-if="sending" class="w-4 h-4 animate-spin" viewBox="0 0 24 24" fill="none">
              <circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4" />
              <path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" />
            </svg>
            <svg v-else class="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <line x1="22" y1="2" x2="11" y2="13" />
              <polygon points="22 2 15 22 11 13 2 9 22 2" />
            </svg>
            Send
          </button>
        </div>
      </div>
    </template>

  </div>
</template>
