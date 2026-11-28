@echo off
setlocal enabledelayedexpansion

echo ========================================================
echo        Push Text-to-SQL Chatbot to GitHub
echo ========================================================
echo.

:: Detect git executable
set GIT_CMD=git
where git >nul 2>nul
if %ERRORLEVEL% neq 0 (
    if exist "C:\Users\outsm\.gemini\antigravity\bin\git\cmd\git.exe" (
        set GIT_CMD="C:\Users\outsm\.gemini\antigravity\bin\git\cmd\git.exe"
    ) else (
        echo [ERROR] Git was not found in PATH or at the specified local path.
        pause
        exit /b 1
    )
)

:: Prompt for GitHub Repository URL
set /p REPO_URL="Enter your GitHub Repository URL (e.g. https://github.com/username/Text-to-SQL-Chatbot.git): "

if "%REPO_URL%"=="" (
    echo [ERROR] Repository URL cannot be empty.
    pause
    exit /b 1
)

:: Initialize git repository if not already initialized
if not exist ".git" (
    echo.
    echo Initializing local Git repository...
    %GIT_CMD% init
    %GIT_CMD% branch -M main
)

echo.
echo Staging files...
%GIT_CMD% add .

echo Checking for changes to commit...
%GIT_CMD% commit -m "Update Text-to-SQL Chatbot: upgrade to gemini-3.8-flash, fix LangChain deprecations and UI enhancements" 2>nul

echo.
echo Setting up remote origin...
%GIT_CMD% remote remove origin 2>nul
%GIT_CMD% remote add origin %REPO_URL%
%GIT_CMD% branch -M main

echo.
echo Pushing code to %REPO_URL%...
%GIT_CMD% push -u origin main

if %ERRORLEVEL% equ 0 (
    echo.
    echo [SUCCESS] Your repository has been uploaded to GitHub!
) else (
    echo.
    echo [NOTE] If push failed, make sure your GitHub credentials / Personal Access Token are configured.
)

pause
