#!/usr/bin/env python3
"""
Media Integration Test Runner

Simple script to run media integration tests with proper setup.
"""

import sys
import subprocess
from pathlib import Path


def main():
    """Run media integration tests."""
    
    # Get the project root directory
    project_root = Path(__file__).parent.parent
    api_root = project_root
    
    print("🧪 Running Media Integration Tests")
    print(f"📁 Project root: {project_root}")
    print(f"📁 API root: {api_root}")
    
    # Change to API directory
    import os
    os.chdir(api_root)
    
    # Test command arguments
    test_args = [
        sys.executable, "-m", "pytest",
        "tests/test_media_integration.py",
        "-v",                    # Verbose output
        "--tb=short",           # Short traceback format
        "--strict-markers",     # Strict marker checking
        "--disable-warnings",   # Disable pytest warnings for cleaner output
        "-x",                   # Stop on first failure
    ]
    
    # Add coverage if requested
    if "--coverage" in sys.argv:
        test_args.extend([
            "--cov=infrastructure.services",
            "--cov=infrastructure.database", 
            "--cov=application.use_cases",
            "--cov-report=term-missing",
            "--cov-report=html:tests/coverage_html"
        ])
        print("📊 Coverage reporting enabled")
    
    # Add specific test pattern if provided
    if len(sys.argv) > 1 and not sys.argv[1].startswith("--"):
        test_pattern = sys.argv[1]
        test_args.extend(["-k", test_pattern])
        print(f"🔍 Running tests matching: {test_pattern}")
    
    print(f"🚀 Command: {' '.join(test_args)}")
    print("-" * 60)
    
    try:
        # Run the tests
        result = subprocess.run(test_args, check=False)
        
        if result.returncode == 0:
            print("-" * 60)
            print("✅ All tests passed!")
            if "--coverage" in sys.argv:
                print("📊 Coverage report generated in tests/coverage_html/")
        else:
            print("-" * 60)
            print("❌ Some tests failed!")
            
        return result.returncode
        
    except FileNotFoundError:
        print("❌ Error: pytest not found. Please install test requirements:")
        print("   pip install -r tests/requirements-test.txt")
        return 1
    
    except KeyboardInterrupt:
        print("\n🛑 Tests interrupted by user")
        return 130


def show_help():
    """Show usage information."""
    print("""
Media Integration Test Runner

Usage:
  python tests/run_tests.py [test_pattern] [options]

Arguments:
  test_pattern    Run only tests matching this pattern (optional)

Options:
  --coverage      Enable coverage reporting
  --help         Show this help message

Examples:
  python tests/run_tests.py                          # Run all tests
  python tests/run_tests.py TestS3                   # Run only S3-related tests
  python tests/run_tests.py --coverage               # Run with coverage
  python tests/run_tests.py token_renderer           # Run token renderer tests

Prerequisites:
  pip install -r tests/requirements-test.txt

Test Categories:
  - TestMediaStorageAdapters: S3 and local storage adapter tests
  - TestProductionMediaService: Media service business logic tests  
  - TestMediaTokenRenderer: Token parsing and rendering tests
  - TestMediaUploadUseCase: End-to-end upload workflow tests
""")


if __name__ == "__main__":
    if "--help" in sys.argv or "-h" in sys.argv:
        show_help()
        sys.exit(0)
    
    exit_code = main()
    sys.exit(exit_code)