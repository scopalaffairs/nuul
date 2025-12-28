#!/bin/sh
set -e

echo "🚀 Starting UI container entrypoint..."

# File to track last known package.json hash
HASH_FILE="/tmp/.package_hash"
PACKAGE_FILE="/app/package.json"
PACKAGE_LOCK="/app/package-lock.json"

# Function to calculate combined hash of package files
calculate_hash() {
    if [ -f "$PACKAGE_FILE" ]; then
        # Use both package.json and package-lock.json for hash
        HASH=$(cat "$PACKAGE_FILE" "$PACKAGE_LOCK" 2>/dev/null | md5sum | cut -d' ' -f1)
        echo "$HASH"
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
        echo "🔄 package.json or package-lock.json changed - reinstalling dependencies..."
        INSTALL_NEEDED=true
    else
        echo "✅ Dependencies up to date (hash: $CURRENT_HASH)"
    fi
fi

# Install dependencies if needed
if [ "$INSTALL_NEEDED" = true ]; then
    echo "📥 Installing Node dependencies..."
    npm install

    # Save the new hash
    echo "$CURRENT_HASH" > "$HASH_FILE"
    echo "✅ Dependencies installed successfully"
fi

# Execute the main command
echo "🎯 Starting application: $@"
exec "$@"
