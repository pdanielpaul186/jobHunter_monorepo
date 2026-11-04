#!/bin/bash
# Double-click helper for macOS: opens Terminal and runs restart.sh
exec "$(dirname "$0")/restart.sh" "$@"