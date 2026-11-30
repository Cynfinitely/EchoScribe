@echo off
REM EchoScribe - Quick Start Script for Windows
REM This script helps you get started with EchoScribe quickly

echo.
echo 🎬 EchoScribe - Quick Start Setup
echo ==================================
echo.

py -3.12 --version || (echo Install Python 3.12 first. & exit /b 1)

REM Check FFmpeg
echo Checking FFmpeg...
ffmpeg -version >nul 2>&1
if %errorlevel% neq 0 (
    echo ❌ FFmpeg is not installed.
    echo.
    echo Please install FFmpeg:
    echo   Download from https://ffmpeg.org/download.html
    echo   Or use: winget install ffmpeg
    exit /b 1
)
echo ✅ FFmpeg is installed
echo.

REM Create virtual environment
echo Creating virtual environment...
if not exist "venv" (
    py -3.12 -m venv venv || exit /b 1
    echo ✅ Virtual environment created
) else (
    echo ✅ Virtual environment already exists
)
echo.

REM Activate virtual environment
echo Activating virtual environment...
call venv\Scripts\activate.bat || exit /b 1
python -c "import sys; sys.exit(sys.version_info[:2] != (3, 12))" || (echo Recreate venv with Python 3.12. & exit /b 1)

REM Install dependencies
echo Installing Python dependencies...
python -m pip install --upgrade pip
python -m pip install -r backend\requirements.txt || exit /b 1
echo ✅ Dependencies installed
echo.

REM Create .env file if it doesn't exist
if not exist ".env" (
    echo Creating .env file from example...
    copy .env.example .env
    echo ✅ .env file created
)
echo.

echo ==================================
echo ✅ Setup Complete!
echo ==================================
echo.
echo To start the application:
echo.
echo   start.bat
echo.
echo Then open:
echo   App:      http://localhost:8000
echo   API docs: http://localhost:8000/docs
echo.
echo 📝 Note: The first transcription will download the Whisper model (~74MB for 'base')
echo.
pause
