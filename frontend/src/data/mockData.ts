import type {
  ChatConversation,
  UserPreferences,
  UserProfile,
} from '../types'

const now = Date.now()

export const initialProfile: UserProfile = {
  displayName: 'Mike Taylor',
  initials: 'MT',
  email: 'mike.taylor@example.com',
  role: 'Workspace owner',
}

export const initialPreferences: UserPreferences = {
  theme: 'dark',
  language: 'English',
  timeZone: 'UTC',
  documentNotifications: true,
  assistantNotifications: false,
}

export const defaultPreferences: UserPreferences = {
  theme: 'dark',
  language: 'English',
  timeZone: 'UTC',
  documentNotifications: true,
  assistantNotifications: false,
}

export const initialConversations: ChatConversation[] = [
  {
    id: 'new-conversation',
    title: 'New conversation',
    updatedAt: now,
    messages: [],
  },
]
