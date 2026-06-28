import { DomUtils } from "../utils/dom-utils.js";
import Logger from "../utils/logger.js";
import StateManager from "../services/state-manager.js";
import Services from "../services/api-service.js";
import { API_BASE } from "../config/api-base.js";

export class SidebarPanel {
  constructor(containerId) {
    this.containerId = containerId;
    this.container = DomUtils.getElementById(containerId);

    if (!this.container) {
      throw new Error(`Sidebar panel container '${containerId}' not found`);
    }

    this.elements = {};
    this.isInitialized = false;

    this.init();
  }

  init() {
    this.createElements();
    this.setupEventListeners();
    this.setupStateSubscriptions();
    this.loadTopThemes(); // T8: Load top themes
    this.isInitialized = true;

    Logger.info("Sidebar panel initialized");
  }

  createElements() {
    // this.container.innerHTML = `
    //   <!-- T8: Top Themes Widget -->
    //   <div class="top-themes-widget glass-panel">
    //     <div class="top-themes-header">
    //       <span class="top-themes-title">🔥 Top Themes</span>
    //       <button class="refresh-themes" id="refreshThemes" title="Themes aktualisieren">↻</button>
    //     </div>
    //     <div id="topThemesList" class="top-themes-list">
    //       <div class="theme-loading">Lade Themes...</div>
    //     </div>
    //   </div>

    //   <!-- Session Status -->
    //   <div class="control-panel glass-panel">
    //     <h3 class="panel-title">
    //       <span class="panel-icon">⚡</span>
    //       Session Status
    //     </h3>
    //     <div class="status-grid">
    //       <div class="status-item">
    //         <span class="status-value" id="messageCount">0</span>
    //         <div class="status-label">Nachrichten</div>
    //       </div>
    //       <div class="status-item">
    //         <span class="status-value" id="insightCount">0</span>
    //         <div class="status-label">Erkenntnisse</div>
    //       </div>
    //       <div class="status-item">
    //         <span class="status-value" id="connectionCount">0</span>
    //         <div class="status-label">Verbindungen</div>
    //       </div>
    //       <div class="status-item">
    //         <span class="status-value" id="memoryCount">0</span>
    //         <div class="status-label">Erinnerungen</div>
    //       </div>
    //     </div>
    //   </div>

    //   <!-- Tools -->
    //   <div class="control-panel glass-panel">
    //     <h3 class="panel-title">
    //       <span class="panel-icon">🧠</span>
    //       Werkzeuge
    //     </h3>
    //     <div class="tools-navigation">
    //       <!-- Main Tools -->
    //       <div class="tool-category">
    //         <button class="tool-category-btn" data-category="insights">
    //           <span>✨</span> Insights
    //           <span class="expand-icon">▼</span>
    //         </button>
    //         <div class="tool-submenu" id="insights-submenu" style="display: none;">
    //           <button class="subtool-button" id="extractInsights">
    //             <span>🔍</span> Erkenntnisse extrahieren
    //           </button>
    //           <button class="subtool-button" id="findSimilarContent">
    //             <span>🔗</span> Ähnliche Inhalte
    //           </button>
    //           <button class="subtool-button" id="analyzePatterns">
    //             <span>📊</span> Muster analysieren
    //           </button>
    //         </div>
    //       </div>

    //       <!-- Analytics Tools -->
    //       <div class="tool-category">
    //         <button class="tool-category-btn" data-category="analytics">
    //           <span>📊</span> Analytics
    //           <span class="expand-icon">▼</span>
    //         </button>
    //         <div class="tool-submenu" id="analytics-submenu" style="display: none;">
    //           <button class="subtool-button" id="openKnowledgeGraph">
    //             <span>🕸️</span> Knowledge Graph
    //           </button>
    //           <button class="subtool-button" id="showClusters">
    //             <span>🧩</span> Cluster anzeigen
    //           </button>
    //           <button class="subtool-button" id="openDashboard">
    //             <span>📊</span> Dashboard (alt)
    //           </button>
    //           <button class="subtool-button" id="viewStats">
    //             <span>📈</span> Statistiken
    //           </button>
    //         </div>
    //       </div>

    //       <!-- Knowledge Management -->
    //       <div class="tool-category">
    //         <button class="tool-category-btn" data-category="knowledge">
    //           <span>📚</span> Wissen
    //           <span class="expand-icon">▼</span>
    //         </button>
    //         <div class="tool-submenu" id="knowledge-submenu" style="display: none;">
    //           <button class="subtool-button" id="exportKnowledge">
    //             <span>📄</span> Export Markdown
    //           </button>
    //           <button class="subtool-button" id="exportJSON">
    //             <span>💾</span> Export JSON
    //           </button>
    //           <button class="subtool-button" id="createSummary">
    //             <span>📝</span> Zusammenfassung
    //           </button>
    //         </div>
    //       </div>

    //       <!-- Session Management -->
    //       <div class="tool-category">
    //         <button class="tool-category-btn" data-category="session">
    //           <span>⚙️</span> Session
    //           <span class="expand-icon">▼</span>
    //         </button>
    //         <div class="tool-submenu" id="session-submenu" style="display: none;">
    //           <button class="subtool-button" id="clearSession">
    //             <span>🗑️</span> Session zurücksetzen
    //           </button>
    //           <button class="subtool-button" id="loadSession">
    //             <span>📁</span> Session laden
    //           </button>
    //           <button class="subtool-button" id="saveSession">
    //             <span>💾</span> Session speichern
    //           </button>
    //         </div>
    //       </div>
    //     </div>
    //   </div>

    //   <!-- Context Awareness -->
    //   <div class="control-panel context-awareness">
    //     <h3 class="panel-title">
    //       <span class="panel-icon">🕸️</span>
    //       Kontext
    //     </h3>
    //     <div class="action-buttons">
    //       <button class="action-button hover-lift" id="showConnections">
    //         <span>🔗</span>
    //         Verbindungen anzeigen
    //       </button>
    //       <button class="action-button hover-lift" id="exploreMemory">
    //         <span>🧭</span>
    //         Gedächtnis erkunden
    //       </button>
    //       <button class="action-button hover-lift" id="openWellness">
    //         <span>🧘</span>
    //         Wellness Tracker
    //       </button>
    //     </div>
    //   </div>
    // `;

    this.container.innerHTML = ``;

    // Cache element references
    this.elements = {
      messageCount: DomUtils.getElementById("messageCount"),
      insightCount: DomUtils.getElementById("insightCount"),
      connectionCount: DomUtils.getElementById("connectionCount"),
      memoryCount: DomUtils.getElementById("memoryCount"),
      // Tool buttons
      extractInsights: DomUtils.getElementById("extractInsights"),
      findSimilarContent: DomUtils.getElementById("findSimilarContent"),
      analyzePatterns: DomUtils.getElementById("analyzePatterns"),
      openKnowledgeGraph: DomUtils.getElementById("openKnowledgeGraph"),
      openDashboard: DomUtils.getElementById("openDashboard"),
      showClusters: DomUtils.getElementById("showClusters"),
      viewStats: DomUtils.getElementById("viewStats"),
      exportKnowledge: DomUtils.getElementById("exportKnowledge"),
      exportJSON: DomUtils.getElementById("exportJSON"),
      createSummary: DomUtils.getElementById("createSummary"),
      clearSession: DomUtils.getElementById("clearSession"),
      loadSession: DomUtils.getElementById("loadSession"),
      saveSession: DomUtils.getElementById("saveSession"),
      showConnections: DomUtils.getElementById("showConnections"),
      exploreMemory: DomUtils.getElementById("exploreMemory"),
      openWellness: DomUtils.getElementById("openWellness"),
    };
  }

  setupEventListeners() {
    // T8: Refresh themes button
    const refreshBtn = document.getElementById("refreshThemes");
    if (refreshBtn) {
      refreshBtn.addEventListener("click", () => {
        this.loadTopThemes();
      });
    }

    // Category toggle buttons
    document.querySelectorAll(".tool-category-btn").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        const category = e.currentTarget.dataset.category;
        this.toggleToolCategory(category);
      });
    });

    // Insights tools
    this.elements.extractInsights?.addEventListener("click", () => {
      this.extractInsights();
    });

    this.elements.findSimilarContent?.addEventListener("click", () => {
      this.findSimilarContent();
    });

    this.elements.analyzePatterns?.addEventListener("click", () => {
      this.analyzePatterns();
    });

    // Analytics tools
    this.elements.openKnowledgeGraph?.addEventListener("click", () => {
      this.openKnowledgeGraph();
    });

    this.elements.openDashboard?.addEventListener("click", () => {
      this.openDashboard();
    });

    this.elements.showClusters?.addEventListener("click", () => {
      this.showClusters();
    });

    this.elements.viewStats?.addEventListener("click", () => {
      this.viewStats();
    });

    // Knowledge tools
    this.elements.exportKnowledge?.addEventListener("click", () => {
      this.exportKnowledge();
    });

    this.elements.exportJSON?.addEventListener("click", () => {
      this.exportKnowledge("json");
    });

    this.elements.createSummary?.addEventListener("click", () => {
      this.createSummary();
    });

    // Session tools
    this.elements.clearSession?.addEventListener("click", () => {
      this.clearSession();
    });

    this.elements.loadSession?.addEventListener("click", () => {
      this.loadSession();
    });

    this.elements.saveSession?.addEventListener("click", () => {
      this.saveSession();
    });

    // Context buttons
    this.elements.showConnections?.addEventListener("click", () => {
      this.showConnections();
    });

    this.elements.exploreMemory?.addEventListener("click", () => {
      this.exploreMemory();
    });

    this.elements.openWellness?.addEventListener("click", () => {
      this.openWellness();
    });
  }

  toggleToolCategory(category) {
    const submenu = document.getElementById(`${category}-submenu`);
    const btn = document.querySelector(`[data-category="${category}"]`);
    const expandIcon = btn.querySelector(".expand-icon");

    if (submenu.style.display === "none") {
      // Close all other submenus first
      document.querySelectorAll(".tool-submenu").forEach((menu) => {
        menu.style.display = "none";
      });
      document.querySelectorAll(".expand-icon").forEach((icon) => {
        icon.textContent = "▼";
      });

      // Open this submenu
      submenu.style.display = "block";
      expandIcon.textContent = "▲";
    } else {
      submenu.style.display = "none";
      expandIcon.textContent = "▼";
    }
  }

  setupStateSubscriptions() {
    // Subscribe to session stats updates
    StateManager.subscribe("session", (sessionState) => {
      this.updateStatusDisplay(sessionState);
    });
  }

  updateStatusDisplay(sessionState) {
    this.elements.messageCount.textContent = sessionState.messageCount || 0;
    this.elements.insightCount.textContent = sessionState.insightCount || 0;
    this.elements.connectionCount.textContent =
      sessionState.connectionCount || 0;
    this.elements.memoryCount.textContent = sessionState.memoryCount || 0;
  }

  async extractInsights() {
    try {
      this.addSystemMessage(
        "🧠 Extrahiere Erkenntnisse aus unserem Gespräch..."
      );

      const sessionId = StateManager.getState("session.id");
      const response = await Services.messages.getInsights(sessionId, 20);

      if (response.insights && response.insights.length > 0) {
        const newInsightCount = response.insights.length;
        const currentInsightCount = StateManager.getState(
          "session.insightCount"
        );

        StateManager.setState(
          "session.insightCount",
          currentInsightCount + newInsightCount
        );

        this.addSystemMessage(
          `✨ ${newInsightCount} neue Erkenntnisse extrahiert! Verbindungen zwischen deinen Gedanken wurden entdeckt.`,
          "success"
        );

        // Show sample insights
        const sampleInsights = response.insights.slice(0, 2);
        sampleInsights.forEach((insight) => {
          if (insight.type === "cross_domain_connection") {
            this.addSystemMessage(
              `🔗 Verbindung entdeckt: ${insight.concepts?.join(" ↔ ")} - ${
                insight.connection_type
              }`,
              "system"
            );
          }
        });

        Logger.success(`Extracted ${newInsightCount} insights`);
      } else {
        this.addSystemMessage(
          "💭 Noch keine Erkenntnisse gefunden. Führe mehr Gespräche für tiefere Einsichten!",
          "system"
        );
      }
    } catch (error) {
      Logger.error("Insight extraction failed:", error);
      this.addSystemMessage(
        "❌ Konnte Erkenntnisse nicht extrahieren",
        "error"
      );
    }
  }

  openKnowledgeGraph() {
    Logger.info("Opening D3.js Knowledge Graph");

    try {
      if (window.knowledgeGraphExplorer) {
        window.knowledgeGraphExplorer.show();
        this.addSystemMessage(
          "🕸️ Knowledge Graph geöffnet! Erkunde dein Wissen visuell.",
          "success"
        );
      } else {
        this.addSystemMessage("⏳ Knowledge Graph wird geladen...", "system");
        setTimeout(() => {
          if (window.knowledgeGraphExplorer) {
            window.knowledgeGraphExplorer.show();
            this.addSystemMessage("✅ Knowledge Graph bereit!", "success");
          } else {
            this.addSystemMessage(
              "❌ Knowledge Graph noch nicht verfügbar",
              "error"
            );
          }
        }, 1000);
      }
    } catch (error) {
      Logger.error("Failed to open knowledge graph:", error);
      this.addSystemMessage(
        "❌ Fehler beim Öffnen des Knowledge Graph",
        "error"
      );
    }
  }

  openDashboard() {
    Logger.info("Opening analytics dashboard");

    try {
      // Open the old dashboard module
      import("../dashboard.js")
        .then(({ DashboardModule }) => {
          const dashboard = new DashboardModule();
          dashboard.show();
          this.addSystemMessage("📊 Dashboard geöffnet!", "success");
        })
        .catch((error) => {
          Logger.error("Failed to load dashboard:", error);
          this.addSystemMessage(
            "❌ Dashboard konnte nicht geladen werden",
            "error"
          );
        });
    } catch (error) {
      Logger.error("Failed to open dashboard:", error);
      this.addSystemMessage("❌ Fehler beim Öffnen des Dashboards", "error");
    }
  }

  async findSimilarContent() {
    try {
      this.addSystemMessage("🔍 Suche ähnliche Inhalte...", "system");

      const messages = StateManager.getState("conversation.messages") || [];
      const userMessages = messages.filter((msg) => msg.role === "user");

      if (userMessages.length === 0) {
        this.addSystemMessage(
          "💭 Keine Inhalte zum Vergleichen verfügbar.",
          "system"
        );
        return;
      }

      // Use the last user message to find similar content
      const lastMessage = userMessages[userMessages.length - 1];
      const response = await Services.api.get(
        `/api/analytics/messages/search?query=${encodeURIComponent(
          lastMessage.content
        )}&limit=5`
      );

      if (response.results && response.results.length > 0) {
        this.addSystemMessage(
          `🔗 ${response.results.length} ähnliche Inhalte gefunden!`,
          "success"
        );

        response.results.slice(0, 3).forEach((result) => {
          this.addSystemMessage(
            `💬 ${Math.round(
              (result.score || 0.5) * 100
            )}% Ähnlichkeit: "${result.content.substring(0, 100)}..."`,
            "system"
          );
        });
      } else {
        this.addSystemMessage("🤔 Keine ähnlichen Inhalte gefunden.", "system");
      }
    } catch (error) {
      Logger.error("Similar content search failed:", error);
      this.addSystemMessage("❌ Fehler beim Suchen ähnlicher Inhalte", "error");
    }
  }

  async analyzePatterns() {
    try {
      this.addSystemMessage(
        "📊 Analysiere Muster in Ihren Gesprächen...",
        "system"
      );

      const response = await Services.analytics.getClusters();

      if (response.clusters && response.clusters.length > 0) {
        const patternCount = response.clusters.length;
        const topPatterns = response.clusters.slice(0, 3);

        this.addSystemMessage(
          `📈 ${patternCount} Diskussionsmuster identifiziert!`,
          "success"
        );

        topPatterns.forEach((cluster) => {
          const tags = cluster.tags
            ? cluster.tags.slice(0, 3).join(", ")
            : "Verschiedene Themen";
          this.addSystemMessage(
            `🏷️ Muster: ${tags} (${cluster.tag_count || 0} Einträge)`,
            "system"
          );
        });
      } else {
        this.addSystemMessage(
          "🤔 Noch keine klaren Muster erkennbar. Mehr Gespräche helfen bei der Analyse.",
          "system"
        );
      }
    } catch (error) {
      Logger.error("Pattern analysis failed:", error);
      this.addSystemMessage("❌ Fehler bei der Musteranalyse", "error");
    }
  }

  async showClusters() {
    try {
      this.addSystemMessage(
        "🧩 Öffne Knowledge Graph mit Clustern...",
        "system"
      );

      // Open the Knowledge Graph Explorer which shows clusters
      if (window.knowledgeGraphExplorer) {
        await window.knowledgeGraphExplorer.show();
        this.addSystemMessage(
          "🕸️ Knowledge Graph geöffnet! Cluster werden visualisiert.",
          "success"
        );
      } else {
        // Fallback: Just show cluster info in chat
        const response = await Services.analytics.getClusters();

        if (response.clusters && response.clusters.length > 0) {
          this.addSystemMessage(
            `🧩 ${response.clusters.length} thematische Cluster gefunden:`,
            "success"
          );

          response.clusters.slice(0, 5).forEach((cluster, index) => {
            const tags = cluster.tags
              ? cluster.tags.slice(0, 2).join(", ")
              : "Unbenannt";
            this.addSystemMessage(
              `${index + 1}. ${tags} (${cluster.tag_count || 0} Elemente)`,
              "system"
            );
          });

          this.addSystemMessage(
            "💡 Tipp: Knowledge Graph für bessere Visualisierung wird geladen...",
            "system"
          );
        } else {
          this.addSystemMessage(
            "🤔 Keine Cluster verfügbar. Clustering kann über Analytics gestartet werden.",
            "system"
          );
        }
      }
    } catch (error) {
      Logger.error("Cluster visualization failed:", error);
      this.addSystemMessage(
        "❌ Fehler beim Visualisieren der Cluster",
        "error"
      );
    }
  }

  async viewStats() {
    try {
      this.addSystemMessage("📈 Lade Systemstatistiken...", "system");

      const response = await Services.analytics.getStats();

      if (response) {
        this.addSystemMessage("📊 System-Übersicht:", "success");
        this.addSystemMessage(
          `💬 Nachrichten: ${response.messages || 0}`,
          "system"
        );
        this.addSystemMessage(
          `📋 Conversations: ${response.conversations || 0}`,
          "system"
        );
        this.addSystemMessage(
          `🏷️ Tags: ${response.unique_tags || 0}`,
          "system"
        );
        this.addSystemMessage(
          `🎯 Klassifiziert: ${response.classifications || 0}`,
          "system"
        );
      }
    } catch (error) {
      Logger.error("Stats loading failed:", error);
      this.addSystemMessage("❌ Fehler beim Laden der Statistiken", "error");
    }
  }

  async exportKnowledge(format = "markdown") {
    try {
      const formatType = format === "json" ? "json" : "markdown";
      const fileExt = formatType === "json" ? "json" : "md";
      const mimeType =
        formatType === "json" ? "application/json" : "text/markdown";

      this.addSystemMessage(
        `📄 Erstelle ${formatType.toUpperCase()}-Dokument...`,
        "system"
      );

      const sessionId = StateManager.getState("session.id");
      const response = await fetch(
        `${API_BASE}/api/messages/extract-knowledge?session_id=${sessionId}&format_type=${formatType}`,
        { method: "POST" }
      );

      if (response.ok) {
        const data = await response.json();

        DomUtils.downloadFile(
          data.document,
          `knowledge_${sessionId.slice(-8)}.${fileExt}`,
          mimeType
        );

        this.addSystemMessage(
          `✅ ${formatType.toUpperCase()}-Dokument erstellt! ${
            data.message_count
          } Nachrichten und ${
            data.insight_count
          } Erkenntnisse wurden extrahiert.`,
          "success"
        );

        Logger.success(`Knowledge document exported as ${formatType}`);
      } else {
        throw new Error(`HTTP ${response.status}: ${response.statusText}`);
      }
    } catch (error) {
      Logger.error("Knowledge export failed:", error);
      this.addSystemMessage(
        "❌ Konnte Wissens-Dokument nicht erstellen",
        "error"
      );
    }
  }

  async createSummary() {
    try {
      this.addSystemMessage(
        "📝 Erstelle Zusammenfassung der Session...",
        "system"
      );

      const sessionId = StateManager.getState("session.id");
      const messages = StateManager.getState("conversation.messages") || [];

      if (messages.length === 0) {
        this.addSystemMessage(
          "💭 Keine Inhalte für eine Zusammenfassung vorhanden.",
          "system"
        );
        return;
      }

      // Create a quick summary from available messages
      const userMessages = messages.filter((msg) => msg.role === "user");
      const summaryText =
        `📋 Session Zusammenfassung (${sessionId.substring(0, 8)}):\n\n` +
        `💬 Nachrichten: ${messages.length}\n` +
        `👤 Benutzer-Nachrichten: ${userMessages.length}\n` +
        `⏱️ Zeitraum: ${
          messages.length > 0 ? messages[0].timestamp : "N/A"
        } - ${
          messages.length > 0 ? messages[messages.length - 1].timestamp : "N/A"
        }\n\n` +
        `🎯 Hauptthemen: ${userMessages
          .slice(0, 3)
          .map((msg) => `"${msg.content.substring(0, 50)}..."`)
          .join(", ")}`;

      DomUtils.downloadFile(
        summaryText,
        `summary_${sessionId.slice(-8)}.txt`,
        "text/plain"
      );

      this.addSystemMessage(
        "✅ Zusammenfassung wurde erstellt und heruntergeladen!",
        "success"
      );
    } catch (error) {
      Logger.error("Summary creation failed:", error);
      this.addSystemMessage(
        "❌ Fehler beim Erstellen der Zusammenfassung",
        "error"
      );
    }
  }

  async loadSession() {
    try {
      this.addSystemMessage("📁 Session-Loader wird geöffnet...", "system");

      // Create a simple file input for session loading
      const input = document.createElement("input");
      input.type = "file";
      input.accept = ".json,.md,.txt";
      input.style.display = "none";

      input.onchange = async (e) => {
        const file = e.target.files[0];
        if (file) {
          try {
            const text = await file.text();
            let data;

            if (file.name.endsWith(".json")) {
              data = JSON.parse(text);
              if (data.messages) {
                StateManager.setState("conversation.messages", data.messages);
                this.addSystemMessage(
                  `✅ Session geladen: ${data.messages.length} Nachrichten`,
                  "success"
                );
              }
            } else {
              this.addSystemMessage(
                "ℹ️ Textdatei-Import ist noch in Entwicklung.",
                "system"
              );
            }
          } catch (error) {
            this.addSystemMessage("❌ Fehler beim Laden der Session", "error");
          }
        }
        document.body.removeChild(input);
      };

      document.body.appendChild(input);
      input.click();
    } catch (error) {
      Logger.error("Session loading failed:", error);
      this.addSystemMessage(
        "❌ Fehler beim Öffnen des Session-Loaders",
        "error"
      );
    }
  }

  async saveSession() {
    try {
      this.addSystemMessage("💾 Speicher aktuelle Session...", "system");

      const sessionId = StateManager.getState("session.id");
      const messages = StateManager.getState("conversation.messages") || [];
      const sessionData = {
        sessionId,
        timestamp: new Date().toISOString(),
        messageCount: messages.length,
        messages: messages,
      };

      DomUtils.downloadFile(
        JSON.stringify(sessionData, null, 2),
        `session_${sessionId.slice(-8)}.json`,
        "application/json"
      );

      this.addSystemMessage("✅ Session wurde gespeichert!", "success");
    } catch (error) {
      Logger.error("Session saving failed:", error);
      this.addSystemMessage("❌ Fehler beim Speichern der Session", "error");
    }
  }

  clearSession() {
    const confirmed = confirm(
      "Möchtest du wirklich die aktuelle Session zurücksetzen?"
    );
    if (confirmed) {
      // Reset state
      StateManager.reset();

      // Generate new session ID
      const newSessionId = DomUtils.generateSessionId();
      StateManager.initializeSession(newSessionId);

      // Clear conversation
      StateManager.clearMessages();

      this.addSystemMessage(
        "Session wurde zurückgesetzt. Bereit für neue Erkenntnisse.",
        "system"
      );

      // Fix layout issue by forcing layout recalculation
      this.ensureLayoutIntegrity();

      Logger.info("Session cleared and reset");
    }
  }

  // Ensure layout integrity after session reset
  ensureLayoutIntegrity() {
    setTimeout(() => {
      const portalContainer = document.querySelector(".portal-container");
      const contentGrid = document.querySelector(".content-grid");

      if (portalContainer) {
        // Force layout recalculation
        portalContainer.style.width = "";
        portalContainer.style.maxWidth = "1400px";
        portalContainer.style.margin = "0 auto";

        // Trigger a layout reflow
        portalContainer.offsetHeight; // Reading this forces layout
      }

      if (contentGrid) {
        // Ensure grid template is properly set
        contentGrid.style.display = "grid";
        contentGrid.style.gridTemplateColumns = "1fr 380px";

        // Trigger a layout reflow
        contentGrid.offsetHeight;
      }

      // Update session ID display
      const sessionIdElement = document.getElementById("sessionId");
      if (sessionIdElement) {
        sessionIdElement.textContent =
          StateManager.getState("session.id").slice(-8);
      }

      Logger.info("Layout integrity ensured");
    }, 50);
  }

  async showConnections() {
    try {
      this.addSystemMessage(
        "🔗 Analysiere Verbindungen zwischen deinen Gedanken...",
        "system"
      );

      const response = await Services.analytics.search("*", 5, "hybrid");

      if (response.results && response.results.length > 0) {
        const connectionCount = response.results.length;
        StateManager.setState("session.connectionCount", connectionCount);

        this.addSystemMessage(
          `🕸️ ${connectionCount} thematische Verbindungen in deinem Wissensnetzwerk gefunden.`,
          "success"
        );

        Logger.success(`Found ${connectionCount} connections`);
      } else {
        this.addSystemMessage(
          "🤔 Noch keine Verbindungen gefunden. Mehr Inhalte helfen beim Aufbau des Netzwerks.",
          "system"
        );
      }
    } catch (error) {
      Logger.error("Connection analysis failed:", error);
      this.addSystemMessage("❌ Konnte Verbindungen nicht laden", "error");
    }
  }

  async exploreMemory() {
    try {
      this.addSystemMessage("Non-lineare Verbindungen...", "system");

      const sessionId = StateManager.getState("session.id");
      const response = await Services.messages.getConversation(sessionId);

      const memoryItems = response.messages?.length || 0;
      StateManager.setState("session.memoryCount", memoryItems);

      this.addSystemMessage(
        `💡 ${memoryItems} Erinnerungen in deinem Wissensspeicher gefunden und mit dem aktuellen Kontext verknüpft.`,
        "success"
      );

      Logger.success(`Explored memory: ${memoryItems} items`);
    } catch (error) {
      Logger.error("Memory exploration failed:", error);
      this.addSystemMessage("❌ Konnte Gedächtnis nicht erkunden", "error");
    }
  }

  openWellness() {
    Logger.info("Opening wellness dashboard");

    try {
      // Check if wellness dashboard is available globally
      if (window.wellnessDashboard) {
        this.addSystemMessage(
          "🧘 Wellness Dashboard wird geöffnet...",
          "system"
        );
        window.wellnessDashboard.show();
        Logger.success("Wellness dashboard opened");
      } else {
        // Fallback: try to import and initialize wellness dashboard
        import("../wellness-dashboard.js")
          .then(({ WellnessDashboard }) => {
            this.addSystemMessage(
              "🧘 Wellness Dashboard wird initialisiert...",
              "system"
            );
            const wellnessDashboard = new WellnessDashboard();
            wellnessDashboard.show();
            Logger.success("Wellness dashboard loaded and opened");
          })
          .catch((error) => {
            Logger.error("Failed to load wellness dashboard:", error);
            this.addSystemMessage(
              "❌ Wellness Dashboard konnte nicht geladen werden",
              "error"
            );
          });
      }
    } catch (error) {
      Logger.error("Failed to open wellness dashboard:", error);
      this.addSystemMessage(
        "❌ Wellness Dashboard konnte nicht geöffnet werden",
        "error"
      );
    }
  }

  addSystemMessage(content, type = "system") {
    const message = {
      id: Date.now(),
      content,
      role: type,
      timestamp: new Date().toISOString(),
    };

    StateManager.addMessage(message);
  }

  // Public API
  updateStats(stats) {
    StateManager.updateSessionStats(stats);
  }

  getStats() {
    return StateManager.getState("session");
  }

  // T8: Load top themes from API
  async loadTopThemes() {
    const themesList = document.getElementById("topThemesList");
    if (!themesList) return;

    try {
      themesList.innerHTML = '<div class="theme-loading">Lade Themes...</div>';

      const response = await fetch(
        `${API_BASE}/api/analytics/top-themes?limit=3`
      );
      const data = await response.json();

      if (data.success && data.themes && data.themes.length > 0) {
        themesList.innerHTML = data.themes
          .map(
            (theme) => `
          <div class="theme-tile" data-theme="${theme.theme}">
            <div class="theme-name">${theme.theme}</div>
            <div class="theme-stats">
              <span class="theme-stat">
                <span>📝</span> ${theme.message_count} messages
              </span>
              <span class="theme-stat">
                <span>🔗</span> ${theme.avg_connectivity.toFixed(1)} connections
              </span>
            </div>
          </div>
        `
          )
          .join("");

        // Add click handlers to theme tiles
        document.querySelectorAll(".theme-tile").forEach((tile) => {
          tile.addEventListener("click", () => {
            const theme = tile.dataset.theme;
            Logger.info(`Searching for theme: ${theme}`);

            // Trigger search in search panel
            const searchInput = document.getElementById("globalSearchInput");
            if (searchInput) {
              searchInput.value = theme;
              searchInput.dispatchEvent(new Event("input"));
              // Trigger search
              const searchBtn = document.getElementById("globalSearchButton");
              if (searchBtn) {
                searchBtn.click();
              }
            }
          });
        });

        Logger.success(`Loaded ${data.themes.length} top themes`);
      } else {
        themesList.innerHTML =
          '<div class="theme-empty">Keine Themes gefunden</div>';
      }
    } catch (error) {
      Logger.error("Failed to load top themes:", error);
      themesList.innerHTML = '<div class="theme-error">Fehler beim Laden</div>';
    }
  }

  // Cleanup
  destroy() {
    this.isInitialized = false;
    Logger.info("Sidebar panel destroyed");
  }
}
