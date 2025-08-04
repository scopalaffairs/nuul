// CSS importieren für Vite Hot-Reloading
import "./styles.css";

// Hauptlogik der Agentic Interface
class AgenticInterface {
  constructor() {
    this.sessionId = this.generateSessionId();
    this.conversationArea = document.getElementById("conversationArea");
    this.messageInput = document.getElementById("messageInput");
    this.sendBtn = document.getElementById("sendBtn");

    this.initializeInterface();
    this.setupEventListeners();
    this.loadExistingConversation();
  }

  generateSessionId() {
    return (
      "session_" + Date.now() + "_" + Math.random().toString(36).substr(2, 9)
    );
  }

  initializeInterface() {
    document.getElementById("sessionId").textContent =
      this.sessionId.substr(-8);
    this.messageInput.focus();
  }

  setupEventListeners() {
    this.sendBtn.addEventListener("click", () => this.sendMessage());

    this.messageInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        this.sendMessage();
      }
    });

    this.messageInput.addEventListener("input", () => {
      this.autoResize();
    });
  }

  autoResize() {
    this.messageInput.style.height = "auto";
    this.messageInput.style.height =
      Math.min(this.messageInput.scrollHeight, 120) + "px";
  }

  async sendMessage() {
    const text = this.messageInput.value.trim();
    if (!text) return;

    // Add user message
    this.addMessage(text, "user");
    this.messageInput.value = "";
    this.autoResize();

    // Show loading
    const loadingElement = this.showLoading();
    this.sendBtn.disabled = true;

    try {
      // First, classify the message
      const classificationResult = await this.classifyMessage(text);

      // Save to conversation log
      await this.saveConversation(text, "user");

      // Show classification result
      this.removeLoading(loadingElement);
      console.log("Classification Result:", classificationResult); // Debug
      this.addClassificationResult(classificationResult);
    } catch (error) {
      this.removeLoading(loadingElement);
      this.addMessage(
        "Fehler beim Verarbeiten der Nachricht: " + error.message,
        "system"
      );
    } finally {
      this.sendBtn.disabled = false;
      this.messageInput.focus();
    }
  }

  async loadExistingConversation() {
    try {
      const response = await fetch(
        `http://localhost:8000/api/conversations/${this.sessionId}`
      );
      if (response.ok) {
        const data = await response.json();
        this.conversationId = data.id;

        // Lade Messages in UI
        data.messages.forEach((message) => {
          this.addMessage(message.content, message.role);
          if (message.classification) {
            this.addClassificationResult(message.classification);
          }
        });

        console.log(
          `✅ Loaded ${data.message_count} messages from existing conversation`
        );
      }
    } catch (error) {
      console.log("ℹ️ No existing conversation found, will create new one");
    }
  }

  //   async classifyMessage(text) {
  //     const response = await fetch("http://localhost:5678/webhook/classify", {
  //       method: "POST",
  //       headers: {
  //         "Content-Type": "application/json",
  //       },
  //       body: JSON.stringify({ text }),
  //     });

  //     if (!response.ok) {
  //       throw new Error("Klassifikation fehlgeschlagen");
  //     }

  //     const result = await response.json();

  //     // Webhook gibt Array zurück, wir nehmen das erste Element
  //     return Array.isArray(result) ? result[0] : result;
  //   }

  //   async saveConversation(text, messageType) {
  //     const response = await fetch("http://localhost:5678/webhook/classify", {
  //       method: "POST",
  //       headers: {
  //         "Content-Type": "application/json",
  //       },
  //       body: JSON.stringify({
  //         session_id: this.sessionId,
  //         message_text: text,
  //         message_type: messageType,
  //         metadata: {
  //           timestamp: new Date().toISOString(),
  //           user_agent: navigator.userAgent,
  //         },
  //       }),
  //     });

  //     return response.ok;
  //   }

  addMessage(text, type, metadata = null) {
    const messageDiv = document.createElement("div");
    messageDiv.className = `message ${type}`;
    messageDiv.textContent = text;

    if (metadata) {
      const metaDiv = document.createElement("div");
      metaDiv.className = "metadata";
      metaDiv.textContent = metadata;
      messageDiv.appendChild(metaDiv);
    }

    this.conversationArea.appendChild(messageDiv);
    this.scrollToBottom();
  }

  addClassificationResult(result) {
    const resultDiv = document.createElement("div");
    resultDiv.className = "message assistant";

    let resultText = `✨ Klassifiziert als: ${result.intent}`;
    if (result.subtype) resultText += ` → ${result.subtype}`;
    if (result.confidence) resultText += ` (${result.confidence}% Sicherheit)`;

    resultDiv.innerHTML = `
      <strong>${resultText}</strong><br>
      ${result.summary ? `📝 ${result.summary}<br>` : ""}
      ${
        result.tags && result.tags.length > 0
          ? `🏷️ ${result.tags.join(", ")}<br>`
          : ""
      }
      ${
        result.knowledge_domain
          ? `🎯 Bereich: ${result.knowledge_domain}<br>`
          : ""
      }
      ${result.notes ? `💡 ${result.notes}` : ""}
    `;

    this.conversationArea.appendChild(resultDiv);
    this.scrollToBottom();
  }

  showLoading() {
    const loadingDiv = document.createElement("div");
    loadingDiv.className = "loading";
    loadingDiv.innerHTML = `
      Verarbeite... 
      <div class="loading-dot"></div>
      <div class="loading-dot"></div>
      <div class="loading-dot"></div>
    `;
    this.conversationArea.appendChild(loadingDiv);
    this.scrollToBottom();
    return loadingDiv;
  }

  removeLoading(loadingElement) {
    if (loadingElement && loadingElement.parentNode) {
      loadingElement.parentNode.removeChild(loadingElement);
    }
  }

  scrollToBottom() {
    this.conversationArea.scrollTop = this.conversationArea.scrollHeight;
  }

  async sendMessage() {
    const text = this.messageInput.value.trim();
    if (!text) return;

    // Add user message to UI
    this.addMessage(text, "user");
    this.messageInput.value = "";
    this.autoResize();

    // Show loading
    const loadingElement = this.showLoading();
    this.sendBtn.disabled = true;

    try {
      // Send message to FastAPI
      const response = await fetch("http://localhost:8000/api/messages", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          session_id: this.sessionId,
          content: text,
          role: "user",
          message_type: "text",
        }),
      });

      if (!response.ok) {
        throw new Error(`HTTP ${response.status}: ${response.statusText}`);
      }

      const result = await response.json();
      console.log("✅ Message stored:", result);

      // Set conversation_id wenn noch nicht vorhanden
      if (!this.conversationId) {
        this.conversationId = result.conversation_id;
      }

      // Warte auf Classification (wird async verarbeitet)
      await this.waitForClassification(result.message_id);
    } catch (error) {
      this.removeLoading(loadingElement);
      this.addMessage(`❌ Fehler: ${error.message}`, "system");
      console.error("Send message error:", error);
    } finally {
      this.sendBtn.disabled = false;
      this.messageInput.focus();
    }
  }

  async waitForClassification(messageId, maxAttempts = 10) {
    for (let i = 0; i < maxAttempts; i++) {
      await new Promise((resolve) => setTimeout(resolve, 500));

      try {
        // Lade aktuelle Conversation
        const response = await fetch(
          `http://localhost:8000/api/conversations/${this.conversationId}`
        );
        if (response.ok) {
          const data = await response.json();
          const message = data.messages.find((m) => m.id === messageId);

          if (message && message.classification) {
            this.removeLoading();
            this.addClassificationResult(message.classification);
            console.log("✅ Classification received:", message.classification);
            return;
          }
        }
      } catch (error) {
        console.log(`⏳ Waiting for classification... attempt ${i + 1}`);
      }
    }

    // Fallback
    this.removeLoading();
    this.addMessage(
      "⚠️ Classification wird im Hintergrund verarbeitet...",
      "system"
    );
  }

  removeLoading() {
    const loadingElements = document.querySelectorAll(".loading");
    loadingElements.forEach((el) => el.remove());
  }

  addClassificationResult(classification) {
    const resultDiv = document.createElement("div");
    resultDiv.className = "message assistant";

    let resultText = `✨ Klassifiziert als: ${classification.intent}`;
    if (classification.confidence)
      resultText += ` (${classification.confidence}% Sicherheit)`;

    resultDiv.innerHTML = `
      <strong>${resultText}</strong><br>
      ${classification.summary ? `📝 ${classification.summary}<br>` : ""}
      ${
        classification.tags && classification.tags.length > 0
          ? `🏷️ ${classification.tags.join(", ")}<br>`
          : ""
      }
    `;

    this.conversationArea.appendChild(resultDiv);
    this.scrollToBottom();
  }

  async debugApiStatus() {
    try {
      const response = await fetch("http://localhost:8000/health");
      const data = await response.json();
      console.log("🔍 API Status:", data);
    } catch (error) {
      console.error("❌ API not reachable:", error);
    }
  }
}

// Initialize the interface when page loads
document.addEventListener("DOMContentLoaded", () => {
  new AgenticInterface();
  console.log("🚀 Agentic Interface geladen - Hot-Reloading aktiv!");
});
