export const AppConfig = {
  // API Configuration
  api: {
    baseUrl: 'http://localhost:8000',
    timeout: 30000, // Increased to 30 seconds for large conversations
    retryAttempts: 3,
    endpoints: {
      health: '/health',
      messages: '/api/messages',
      chat: '/api/messages/chat',
      conversations: '/api/conversations',
      insights: '/api/messages/insights',
      extractKnowledge: '/api/messages/extract-knowledge',
      analytics: {
        stats: '/api/analytics/stats',
        search: '/api/analytics/search',
        clusters: '/api/analytics/clusters',
        clusterUpdate: '/api/analytics/cluster-update',
        sessionMetrics: '/api/analytics/stats',
        sessionTimeline: '/api/analytics/stats',
        sessionTopics: '/api/analytics/clusters',
        conversationInsights: '/api/messages/insights'
      },
      bulkImport: '/api/bulk-import/upload',
      media: '/api/media'
    }
  },

  // UI Configuration
  ui: {
    messageInputMaxHeight: 120,
    autoRefreshInterval: 60000,
    searchDebounceDelay: 300,
    typingIndicatorDelay: 3000,
    maxMessagesDisplayed: 100,
    insights: {
      maxDisplayed: 10,
      cacheTimeout: 600000 // 10 minutes
    }
  },

  // Feature Flags
  features: {
    realTimeUpdates: true,
    knowledgeGraph: true,
    voiceInput: false,
    offlineMode: false,
    analytics: true,
    bulkImport: true
  },

  // Default Settings
  defaults: {
    language: 'de',
    theme: 'midnight',
    sessionTimeout: 3600000, // 1 hour
    messageRetention: 30 // days
  },

  // Error Messages
  messages: {
    errors: {
      networkError: 'Netzwerkfehler. Bitte versuche es erneut.',
      serverError: 'Server-Fehler. Das System wird automatisch wiederhergestellt.',
      timeoutError: 'Anfrage-Timeout. Bitte versuche es erneut.',
      validationError: 'Ungültige Eingabe. Bitte überprüfe deine Daten.',
      unknownError: 'Ein unbekannter Fehler ist aufgetreten.'
    },
    success: {
      messagesSaved: 'Nachrichten erfolgreich gespeichert.',
      insightsExtracted: 'Erkenntnisse erfolgreich extrahiert.',
      knowledgeExported: 'Wissen erfolgreich exportiert.'
    },
    loading: {
      ai: 'denkt nach...',
      insights: 'Extrahiere Erkenntnisse...',
      data: 'Lade Daten...',
      search: 'Durchsuche Inhalte...'
    }
  }
};

export default AppConfig;