#!/bin/bash
set -e

echo "🚀 Starting API container entrypoint..."

# File to track last known requirements.txt hash
HASH_FILE="/tmp/.requirements_hash"
REQUIREMENTS_FILE="/app/requirements.txt"

# Function to calculate hash of requirements.txt
calculate_hash() {
    if [ -f "$REQUIREMENTS_FILE" ]; then
        md5sum "$REQUIREMENTS_FILE" | cut -d' ' -f1
    else
        echo "no_file"
    fi
}

# Get current hash
CURRENT_HASH=$(calculate_hash)

# Check if we need to install dependencies
INSTALL_NEEDED=false

if [ ! -f "$HASH_FILE" ]; then
    echo "📦 First run detected - installing dependencies..."
    INSTALL_NEEDED=true
else
    STORED_HASH=$(cat "$HASH_FILE")
    if [ "$CURRENT_HASH" != "$STORED_HASH" ]; then
        echo "🔄 requirements.txt changed - reinstalling dependencies..."
        INSTALL_NEEDED=true
    else
        echo "✅ Dependencies up to date (hash: $CURRENT_HASH)"
    fi
fi

# Install dependencies if needed
if [ "$INSTALL_NEEDED" = true ]; then
    echo "📥 Installing Python dependencies..."
    pip install --no-cache-dir -r "$REQUIREMENTS_FILE"

    # Save the new hash
    echo "$CURRENT_HASH" > "$HASH_FILE"
    echo "✅ Dependencies installed successfully"
fi

# Execute the main command
echo "🎯 Starting application: $@"
exec "$@"
