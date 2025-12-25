/**
 * Memory Settings View - UI for managing personal AI memory
 *
 * Accessed via /settings/memory route
 * Allows user to configure:
 * - Persona (communication style: Du vs Sie, personality traits)
 * - Preferences (response length, code style, etc.)
 * - Projects (active projects to focus on)
 * - Lexicon (personal terminology and definitions)
 */

export class MemorySettingsView {
  constructor(apiBaseUrl = 'http://localhost:8000') {
    this.apiBaseUrl = apiBaseUrl;
    this.persona = {};
    this.preferences = {};
    this.projects = [];
    this.lexicon = [];
    this.isLoading = false;

    console.log('🧠 MemorySettingsView initialized');
  }

  /**
   * Render the memory settings view
   * @param {Object} params - Route parameters
   */
  async render(params) {
    console.log('🧠 Loading memory settings view');

    // Show loading state
    this.showLoading();

    // Load existing memory data
    await this.loadMemoryData();

    // Render content
    this.renderContent();

    // Setup event listeners
    this.setupEventListeners();
  }

  /**
   * Load memory data from API
   */
  async loadMemoryData() {
    this.isLoading = true;

    try {
      // TODO: When memory API is created, load from endpoints
      // For now, use placeholder data
      // const personaResponse = await fetch(`${this.apiBaseUrl}/api/memory/persona`);
      // const preferencesResponse = await fetch(`${this.apiBaseUrl}/api/memory/preferences`);
      // const projectsResponse = await fetch(`${this.apiBaseUrl}/api/memory/projects`);
      // const lexiconResponse = await fetch(`${this.apiBaseUrl}/api/memory/lexicon`);

      // Placeholder data
      this.persona = {
        formality: 'informal', // Du vs Sie
        traits: []
      };
      this.preferences = {
        responseLength: 'detailed',
        codeStyle: 'verbose'
      };
      this.projects = [];
      this.lexicon = [];

      console.log('✅ Memory data loaded (placeholder)');
    } catch (error) {
      console.error('❌ Failed to load memory data:', error);
    } finally {
      this.isLoading = false;
    }
  }

  /**
   * Show loading state
   */
  showLoading() {
    const container = document.getElementById('view-memory');
    if (!container) return;

    container.innerHTML = `
      <div class="memory-settings loading">
        <div class="spinner"></div>
        <p>Loading memory settings...</p>
      </div>
    `;
  }

  /**
   * Render the memory settings content
   */
  renderContent() {
    const container = document.getElementById('view-memory');
    if (!container) return;

    container.innerHTML = `
      <div class="memory-settings">
        <!-- Header -->
        <header class="memory-header">
          <a href="/" class="back-link">← Back</a>
          <h1>🧠 Memory Settings</h1>
          <p class="memory-description">
            Configure how the AI knows and interacts with you
          </p>
        </header>

        <!-- Main Content -->
        <div class="memory-content">
          <!-- Persona Section -->
          <section class="memory-section" id="persona-section">
            <h2>Personality & Communication Style</h2>

            <div class="form-group">
              <label class="form-label">Communication Formality</label>
              <div class="radio-group">
                <label class="radio-label">
                  <input type="radio" name="formality" value="informal"
                         ${this.persona.formality === 'informal' ? 'checked' : ''}>
                  <span>Du (informal)</span>
                  <small>Personal, friendly, casual tone</small>
                </label>
                <label class="radio-label">
                  <input type="radio" name="formality" value="formal"
                         ${this.persona.formality === 'formal' ? 'checked' : ''}>
                  <span>Sie (formal)</span>
                  <small>Professional, respectful, distant tone</small>
                </label>
              </div>
            </div>

            <div class="form-group">
              <label class="form-label">Personality Traits</label>
              <textarea id="persona-traits" class="form-textarea"
                        placeholder="e.g., Direct communicator, values conciseness, prefers technical accuracy over simplification..."
                        rows="4">${this.persona.traits?.join('\n') || ''}</textarea>
              <small class="form-help">Describe your personality and communication preferences</small>
            </div>
          </section>

          <!-- Preferences Section -->
          <section class="memory-section" id="preferences-section">
            <h2>Preferences</h2>

            <div class="form-group">
              <label class="form-label">Response Length</label>
              <select id="pref-response-length" class="form-select">
                <option value="concise" ${this.preferences.responseLength === 'concise' ? 'selected' : ''}>
                  Concise - Brief, to-the-point answers
                </option>
                <option value="balanced" ${this.preferences.responseLength === 'balanced' ? 'selected' : ''}>
                  Balanced - Moderate detail
                </option>
                <option value="detailed" ${this.preferences.responseLength === 'detailed' ? 'selected' : ''}>
                  Detailed - Comprehensive explanations
                </option>
              </select>
            </div>

            <div class="form-group">
              <label class="form-label">Code Style</label>
              <select id="pref-code-style" class="form-select">
                <option value="terse" ${this.preferences.codeStyle === 'terse' ? 'selected' : ''}>
                  Terse - Minimal comments, concise
                </option>
                <option value="verbose" ${this.preferences.codeStyle === 'verbose' ? 'selected' : ''}>
                  Verbose - Detailed comments, explanatory
                </option>
              </select>
            </div>
          </section>

          <!-- Projects Section -->
          <section class="memory-section" id="projects-section">
            <h2>Active Projects</h2>
            <p class="section-description">Projects you're currently working on</p>

            <div id="projects-list" class="items-list">
              ${this.projects.length > 0
                ? this.projects.map((project, index) => this.renderProjectItem(project, index)).join('')
                : '<p class="empty-state">No projects added yet</p>'
              }
            </div>

            <button id="add-project-btn" class="btn-secondary">+ Add Project</button>
          </section>

          <!-- Lexicon Section -->
          <section class="memory-section" id="lexicon-section">
            <h2>Personal Lexicon</h2>
            <p class="section-description">Your terminology, abbreviations, and definitions</p>

            <div id="lexicon-list" class="items-list">
              ${this.lexicon.length > 0
                ? this.lexicon.map((term, index) => this.renderLexiconItem(term, index)).join('')
                : '<p class="empty-state">No terms added yet</p>'
              }
            </div>

            <button id="add-term-btn" class="btn-secondary">+ Add Term</button>
          </section>

          <!-- Auto-Extract Section -->
          <section class="memory-section memory-section-highlight">
            <h2>✨ Auto-Extract from Conversations</h2>
            <p class="section-description">
              Use AI to automatically extract persona traits, preferences, projects, and terminology
              from your existing conversations.
            </p>
            <button id="auto-extract-btn" class="btn-primary">Run Auto-Extract</button>
            <small class="form-help">This may take a few minutes for large conversation histories</small>
          </section>

          <!-- Save Button -->
          <div class="memory-actions">
            <button id="save-memory-btn" class="btn-primary-large">Save Memory Settings</button>
          </div>
        </div>
      </div>
    `;
  }

  /**
   * Render a project item
   */
  renderProjectItem(project, index) {
    return `
      <div class="item-card" data-index="${index}">
        <div class="item-content">
          <strong>${this.escapeHTML(project.name || 'Untitled Project')}</strong>
          ${project.description ? `<p>${this.escapeHTML(project.description)}</p>` : ''}
        </div>
        <button class="btn-icon-danger remove-project-btn" data-index="${index}">×</button>
      </div>
    `;
  }

  /**
   * Render a lexicon item
   */
  renderLexiconItem(term, index) {
    return `
      <div class="item-card" data-index="${index}">
        <div class="item-content">
          <strong>${this.escapeHTML(term.term || 'Untitled')}</strong>
          ${term.definition ? `<p>${this.escapeHTML(term.definition)}</p>` : ''}
        </div>
        <button class="btn-icon-danger remove-term-btn" data-index="${index}">×</button>
      </div>
    `;
  }

  /**
   * Setup event listeners for the view
   */
  setupEventListeners() {
    // Add Project button
    const addProjectBtn = document.getElementById('add-project-btn');
    if (addProjectBtn) {
      addProjectBtn.addEventListener('click', () => this.addProject());
    }

    // Add Term button
    const addTermBtn = document.getElementById('add-term-btn');
    if (addTermBtn) {
      addTermBtn.addEventListener('click', () => this.addTerm());
    }

    // Auto-extract button
    const autoExtractBtn = document.getElementById('auto-extract-btn');
    if (autoExtractBtn) {
      autoExtractBtn.addEventListener('click', () => this.autoExtract());
    }

    // Save button
    const saveBtn = document.getElementById('save-memory-btn');
    if (saveBtn) {
      saveBtn.addEventListener('click', () => this.saveMemory());
    }
  }

  /**
   * Add a new project
   */
  addProject() {
    const name = prompt('Project name:');
    if (!name) return;

    const description = prompt('Project description (optional):');

    this.projects.push({ name, description });
    this.renderContent();
    this.setupEventListeners();
  }

  /**
   * Add a new term to lexicon
   */
  addTerm() {
    const term = prompt('Term or abbreviation:');
    if (!term) return;

    const definition = prompt('Definition:');

    this.lexicon.push({ term, definition });
    this.renderContent();
    this.setupEventListeners();
  }

  /**
   * Auto-extract memory from conversations
   */
  async autoExtract() {
    if (!confirm('Run auto-extraction on all conversations? This may take a few minutes.')) {
      return;
    }

    console.log('✨ Running auto-extraction...');
    alert('Auto-extraction will be implemented when Memory API is ready.');

    // TODO: Call auto-extract endpoint
    // const response = await fetch(`${this.apiBaseUrl}/api/memory/extract`, {
    //   method: 'POST',
    //   headers: { 'Content-Type': 'application/json' }
    // });
  }

  /**
   * Save memory settings
   */
  async saveMemory() {
    console.log('💾 Saving memory settings...');

    // Collect form data
    const formality = document.querySelector('input[name="formality"]:checked')?.value || 'informal';
    const traits = document.getElementById('persona-traits')?.value.split('\n').filter(t => t.trim()) || [];
    const responseLength = document.getElementById('pref-response-length')?.value;
    const codeStyle = document.getElementById('pref-code-style')?.value;

    const memoryData = {
      persona: { formality, traits },
      preferences: { responseLength, codeStyle },
      projects: this.projects,
      lexicon: this.lexicon
    };

    console.log('Memory data to save:', memoryData);

    alert('Memory settings will be saved when Memory API is ready.\n\nFor now, settings are stored in browser session only.');

    // TODO: Save to API endpoints
    // await fetch(`${this.apiBaseUrl}/api/memory/persona`, {
    //   method: 'POST',
    //   headers: { 'Content-Type': 'application/json' },
    //   body: JSON.stringify(memoryData.persona)
    // });
  }

  /**
   * Escape HTML
   */
  escapeHTML(text) {
    if (!text) return '';
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
  }
}

export default MemorySettingsView;
