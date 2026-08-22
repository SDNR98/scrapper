import os
import json
import asyncio
from pathlib import Path
from typing import List, Dict, Any, Optional

# Load .env file automatically
env_file = Path(__file__).parent.parent / ".env"
if env_file.exists():
    with open(env_file, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ[k.strip()] = v.strip()

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect, BackgroundTasks, Response
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from backend.auth_manager import AuthManager
from backend.scraper import CourseraScraper
from backend.formatter import CourseFormatter
from backend.note_generator import GeminiNoteGenerator

APP_DIR = Path(__file__).parent.parent
EXPORTS_DIR = APP_DIR / "exports"
FRONTEND_DIR = APP_DIR / "frontend"

EXPORTS_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Coursera Scraper & NotebookLM Note Generator", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# WebSocket Connection Manager for live logs
class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast_log(self, message: str):
        for connection in self.active_connections:
            try:
                await connection.send_json({"type": "log", "message": message})
            except Exception:
                pass

manager = ConnectionManager()

# Global state store for in-memory active courses
active_courses: Dict[str, Any] = {}

class CookieAuthRequest(BaseModel):
    cauth: str

class ScrapeRequest(BaseModel):
    course_url: str

class NoteGenRequest(BaseModel):
    course_slug: str
    api_key: Optional[str] = None


@app.websocket("/ws/logs")
async def websocket_endpoint(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)


@app.get("/api/auth/status")
def get_auth_status():
    return {"authenticated": AuthManager.is_authenticated()}


@app.post("/api/auth/cookie")
def set_auth_cookie(req: CookieAuthRequest):
    if not req.cauth.strip():
        raise HTTPException(status_code=400, detail="CAUTH cookie value cannot be empty.")
    
    path = AuthManager.save_cauth_cookie(req.cauth)
    return {"success": True, "message": "CAUTH cookie saved successfully.", "path": path}


@app.post("/api/auth/interactive")
async def start_interactive_auth():
    async def log_fn(msg):
        await manager.broadcast_log(msg)
        
    success = await AuthManager.launch_interactive_login(log_callback=log_fn)
    if success:
        return {"success": True, "message": "Successfully logged in to Coursera and saved session."}
    else:
        raise HTTPException(status_code=400, detail="Interactive login timed out or failed.")


@app.post("/api/scrape")
async def start_scrape(req: ScrapeRequest):
    if not req.course_url.strip():
        raise HTTPException(status_code=400, detail="Course URL cannot be empty.")

    async def log_fn(msg: str):
        await manager.broadcast_log(msg)

    scraper = CourseraScraper(course_url=req.course_url, log_callback=log_fn)
    try:
        course_data = await scraper.run()
        slug = course_data["slug"]
        
        # Save JSON locally
        course_file = EXPORTS_DIR / f"{slug}.json"
        with open(course_file, "w", encoding="utf-8") as f:
            json.dump(course_data, f, indent=2)

        active_courses[slug] = course_data
        
        await manager.broadcast_log(f"Successfully saved scraped data for '{course_data['title']}' to exports/{slug}.json")
        return {"success": True, "data": course_data}
    except Exception as e:
        await manager.broadcast_log(f"Error scraping course: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/courses")
def list_courses():
    courses = []
    for filepath in EXPORTS_DIR.glob("*.json"):
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
                courses.append({
                    "slug": data.get("slug"),
                    "title": data.get("title"),
                    "module_count": len(data.get("modules", [])),
                    "file_size": filepath.stat().st_size
                })
        except Exception:
            pass
    return {"courses": courses}


@app.get("/api/course/{course_slug}")
def get_course_detail(course_slug: str):
    course_file = EXPORTS_DIR / f"{course_slug}.json"
    if not course_file.exists():
        raise HTTPException(status_code=404, detail="Course data not found.")
    with open(course_file, "r", encoding="utf-8") as f:
        return json.load(f)


@app.delete("/api/course/{course_slug}")
def delete_course(course_slug: str):
    course_file = EXPORTS_DIR / f"{course_slug}.json"
    notes_file = EXPORTS_DIR / f"{course_slug}_notes.json"
    
    deleted_any = False
    if course_file.exists():
        course_file.unlink()
        deleted_any = True

    if notes_file.exists():
        notes_file.unlink()

    if course_slug in active_courses:
        del active_courses[course_slug]

    if not deleted_any:
        raise HTTPException(status_code=404, detail="Course data not found.")

    return {"success": True, "message": f"Course '{course_slug}' deleted successfully."}


@app.get("/api/download/notebooklm/{course_slug}")
def download_notebooklm_zip(course_slug: str):
    course_file = EXPORTS_DIR / f"{course_slug}.json"
    if not course_file.exists():
        raise HTTPException(status_code=404, detail="Course data not found.")
    
    with open(course_file, "r", encoding="utf-8") as f:
        course_data = json.load(f)

    zip_bytes = CourseFormatter.create_notebooklm_zip(course_data)
    filename = f"{course_slug}_NotebookLM_Package.zip"
    
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


@app.post("/api/generate-notes")
def generate_notes(req: NoteGenRequest):
    course_file = EXPORTS_DIR / f"{req.course_slug}.json"
    if not course_file.exists():
        raise HTTPException(status_code=404, detail="Course data not found.")

    with open(course_file, "r", encoding="utf-8") as f:
        course_data = json.load(f)

    try:
        generator = GeminiNoteGenerator(api_key=req.api_key)
        notes = generator.generate_all_notes(course_data)
        
        # Save generated notes alongside course JSON
        notes_file = EXPORTS_DIR / f"{req.course_slug}_notes.json"
        with open(notes_file, "w", encoding="utf-8") as f:
            json.dump(notes, f, indent=2)

        return {"success": True, "notes": notes}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Gemini generation error: {str(e)}")


# Serve static frontend files
app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
