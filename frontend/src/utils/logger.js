class Logger {
  constructor() {
    this.levels = {
      ERROR: 0,
      WARN: 1,
      INFO: 2,
      DEBUG: 3
    };
    
    this.currentLevel = process.env.NODE_ENV === 'production' ? this.levels.WARN : this.levels.DEBUG;
    this.prefix = '🧠 Agentic';
  }

  error(message, ...args) {
    if (this.currentLevel >= this.levels.ERROR) {
      console.error(`❌ ${this.prefix}:`, message, ...args);
    }
  }

  warn(message, ...args) {
    if (this.currentLevel >= this.levels.WARN) {
      console.warn(`⚠️ ${this.prefix}:`, message, ...args);
    }
  }

  info(message, ...args) {
    if (this.currentLevel >= this.levels.INFO) {
      console.log(`ℹ️ ${this.prefix}:`, message, ...args);
    }
  }

  debug(message, ...args) {
    if (this.currentLevel >= this.levels.DEBUG) {
      console.log(`🔧 ${this.prefix}:`, message, ...args);
    }
  }

  success(message, ...args) {
    if (this.currentLevel >= this.levels.INFO) {
      console.log(`✅ ${this.prefix}:`, message, ...args);
    }
  }

  system(message, ...args) {
    if (this.currentLevel >= this.levels.INFO) {
      console.log(`🚀 ${this.prefix}:`, message, ...args);
    }
  }
}

export default new Logger();