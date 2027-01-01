@echo off
rem matrix checkpointer: optional pattern scan, then commit + push.
rem Usage: checkpoint.bat [--scan] [message]
rem   --scan    run corpus_scan.py against the corpus before committing
rem   message   optional commit message (default: "checkpoint")
setlocal
cd /d "%~dp0"

set "MSG=checkpoint"
set "SCAN=0"

:parse
if "%~1"=="" goto done
if "%~1"=="--scan" (
    set "SCAN=1"
    shift
    goto parse
)
set "MSG=%~1"
shift
goto parse
:done

rem --- Optional pattern scan ---
if "%SCAN%"=="1" (
    echo [checkpoint] running corpus pattern scan...
    python -X utf8 "%~dp0..\Qatena\scratch\gutenberg\corpus_scan.py" --corpus-dir "%~dp0corpus" --staging-dir "%~dp0_corpus_staging"
    if errorlevel 1 (
        echo [checkpoint] FATAL: corpus scan failed -- aborting commit.
        exit /b 1
    )
    echo [checkpoint] scan complete.
)

rem --- Commit + push ---
git add -A
git diff --cached --quiet
if errorlevel 1 (
    git commit -m "%MSG%"
    if errorlevel 1 (
        echo [checkpoint] commit failed.
        exit /b 1
    )
    echo [checkpoint] committed: %MSG%
) else (
    echo [checkpoint] nothing to commit, working tree clean.
    exit /b 0
)

git push
if errorlevel 1 (
    echo [checkpoint] push failed.
    exit /b 1
)
echo [checkpoint] committed + pushed

endlocal