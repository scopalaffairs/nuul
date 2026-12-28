#!/bin/bash
# Test runner script for Agentic API

set -e

echo "🧪 Running Agentic API Tests"
echo "=============================="
echo ""

# Check if pytest is installed
if ! python -m pytest --version > /dev/null 2>&1; then
    echo "❌ pytest not installed. Installing..."
    pip install pytest pytest-asyncio httpx
fi

# Parse arguments
TEST_TYPE="${1:-all}"

case "$TEST_TYPE" in
    unit)
        echo "Running unit tests only..."
        python -m pytest tests/test_routes_unit.py -v -m unit
        ;;
    integration)
        echo "Running integration tests only..."
        python -m pytest tests/test_routes_integration.py -v -m integration
        ;;
    fast)
        echo "Running fast tests (unit tests)..."
        python -m pytest tests/test_routes_unit.py -v
        ;;
    all)
        echo "Running all tests..."
        python -m pytest tests/ -v
        ;;
    *)
        echo "Usage: $0 {unit|integration|fast|all}"
        echo ""
        echo "Options:"
        echo "  unit        - Run unit tests only (fast, no database)"
        echo "  integration - Run integration tests (requires database)"
        echo "  fast        - Same as 'unit'"
        echo "  all         - Run all tests (default)"
        exit 1
        ;;
esac

echo ""
echo "✅ Tests complete!"
