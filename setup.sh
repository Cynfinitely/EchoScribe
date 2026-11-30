#!/bin/bash

# EchoScribe - Quick Start Script
# This script helps you get started with EchoScribe quickly

set -e

echo "🎬 EchoScribe - Quick Start Setup"
echo "=================================="
echo ""

PYTHON="python3.12"
if ! command -v "$PYTHON" >/dev/null; then
    echo "Install Python 3.12 to run EchoScribe."
    exit 1
fi

# Check FFmpeg
echo "Checking FFmpeg..."
if ! command -v ffmpeg &> /dev/null; then
    echo "❌ FFmpeg is not installed."
    echo ""
    echo "Please install FFmpeg:"
    echo "  macOS:   brew install ffmpeg"
    echo "  Ubuntu:  sudo apt install ffmpeg"
    echo "  Windows: Download from https://ffmpeg.org/download.html"
    exit 1
fi
echo "✅ FFmpeg is installed"
echo ""

# Create virtual environment
echo "Creating virtual environment..."
if [ ! -d "venv" ]; then
    $PYTHON -m venv venv
    echo "✅ Virtual environment created"
else
    echo "✅ Virtual environment already exists"
fi
echo ""

# Activate virtual environment
echo "Activating virtual environment..."
source venv/bin/activate
python -c 'import sys; sys.exit(sys.version_info[:2] != (3, 12))' || { echo "Recreate venv with Python 3.12."; exit 1; }

# Install dependencies
echo "Installing Python dependencies..."
pip install --upgrade pip
pip install -r backend/requirements.txt
echo "✅ Dependencies installed"
echo ""

# Create .env file if it doesn't exist
if [ ! -f ".env" ]; then
    echo "Creating .env file from example..."
    cp .env.example .env
    echo "✅ .env file created"
fi
echo ""

echo "=================================="
echo "✅ Setup Complete!"
echo "=================================="
echo ""
echo "To start the application:"
echo ""
echo "  ./start.sh"
echo ""
echo "Then open:"
echo "  App:      http://localhost:8000"
echo "  API docs: http://localhost:8000/docs"
echo ""
echo "📝 Note: The first transcription will download the Whisper model (~74MB for 'base')"
echo ""
