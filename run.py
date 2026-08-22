import sys
import subprocess
import webbrowser
import uvicorn


def check_and_install_playwright():
    """Ensure Chromium browser for Playwright is installed."""
    try:
        print("[SETUP] Ensuring Playwright Chromium browser is installed...")
        subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"], check=True)
    except Exception as e:
        print(f"[WARNING] Could not automatically install Playwright browsers: {e}")


if __name__ == "__main__":
    check_and_install_playwright()

    host = "127.0.0.1"
    port = 8000
    url = f"http://{host}:{port}"

    print(f"\n=======================================================")
    print(f"🚀 Coursera Scraper & NotebookLM Studio is running!")
    print(f"🔗 Open Web Interface: {url}")
    print(f"=======================================================\n")

    # Open browser automatically
    webbrowser.open(url)

    # Start FastAPI server
    uvicorn.run("backend.app:app", host=host, port=port, reload=True)
