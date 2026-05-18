export type AgentStatus = 'online' | 'idle' | 'busy' | 'offline'
export type TransportType = 'mq' | 'http'

export interface AgentSkill {
  id: string
  name: string
  description: string
  tags: string[]
  examples: string[]
  inputModes: string[]
  outputModes: string[]
}

export interface AgentCapabilities {
  streaming: boolean
  pushNotifications: boolean
  longRunningOperations: boolean
  stateTransitionHistory: boolean
}

export interface AgentCard {
  name: string
  description: string
  version: string
  url: string
  capabilities: AgentCapabilities
  skills: AgentSkill[]
  defaultInputModes: string[]
  defaultOutputModes: string[]
  icon?: string
  agent_id: string
  mac: string
  transport: TransportType
  endpoint?: string
  status: AgentStatus
}

export interface TopicAssignment {
  unicast: string
  multicast: string[]
  broadcast: string
}

export interface AgentPermissions {
  allow_create_discussion: boolean
  allow_create_cowork: boolean
}

export interface AgentLoad {
  cpu: number
  memory: number
  active_task_count: number
}

export interface AgentRecord {
  registration_id: string
  card: AgentCard
  topics: TopicAssignment
  group_ids: string[]
  last_seen: string
  registered_at: string
  ttl: number
  permissions: AgentPermissions
  load?: AgentLoad
}
