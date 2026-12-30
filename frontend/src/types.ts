export type DocumentStatus = 'Indexed' | 'Processing' | 'Failed'

export type NavigationItem =
  | 'Home'
  | 'Team'
  | 'Design System'
  | 'Documentation'
  | 'Components'
  | 'Tokens'
  | 'Marketing'
  | 'Q3_Assets'
  | 'Urgent'
  | 'Reviewed'
  | 'Settings'

export type SettingsSection =
  | 'General'
  | 'Profile'
  | 'Appearance'
  | 'Notifications'
  | 'Account'
  | 'Application'

export interface DocumentRecord {
  id: string
  name: string
  extension: string
  status: DocumentStatus
  addedAt: number | null
  pageCount: number | null
  chunkCount: number
  category: string
  tags: string[]
  progress: number
  source: 'sample' | 'upload'
}

export interface UserProfile {
  displayName: string
  initials: string
  email: string
  role: string
}

export interface UserPreferences {
  theme: 'dark' | 'light'
  language: string
  timeZone: string
  documentNotifications: boolean
  assistantNotifications: boolean
}

export interface ChatMessage {
  id: string
  role: 'assistant' | 'user'
  content: string
  bullets?: string[]
  citations?: ChatCitation[]
  insufficientEvidence?: boolean
  time: string
}

export interface ChatCitation {
  sourceId: string
  filename: string
  documentId: string
  chunkNumber: number
}

export interface ChatConversation {
  id: string
  title: string
  updatedAt: number
  messages: ChatMessage[]
}
