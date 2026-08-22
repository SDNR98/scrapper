document.addEventListener("DOMContentLoaded", () => {
    // DOM Elements
    const authStatusBadge = document.getElementById("authStatusBadge");
    const authStatusText = document.getElementById("authStatusText");
    const authModalBtn = document.getElementById("authModalBtn");
    const authModal = document.getElementById("authModal");
    const closeAuthModalBtn = document.getElementById("closeAuthModalBtn");

    const cauthCookieInput = document.getElementById("cauthCookieInput");
    const saveCookieBtn = document.getElementById("saveCookieBtn");
    const launchInteractiveBtn = document.getElementById("launchInteractiveBtn");

    const scrapeForm = document.getElementById("scrapeForm");
    const courseUrlInput = document.getElementById("courseUrlInput");
    const startScrapeBtn = document.getElementById("startScrapeBtn");

    const terminalLogFeed = document.getElementById("terminalLogFeed");
    const clearLogsBtn = document.getElementById("clearLogsBtn");

    const courseSelect = document.getElementById("courseSelect");
    const deleteCourseBtn = document.getElementById("deleteCourseBtn");
    const syllabusTree = document.getElementById("syllabusTree");
    const notebooklmExportBanner = document.getElementById("notebooklmExportBanner");
    const downloadZipBtn = document.getElementById("downloadZipBtn");

    const itemViewerTitle = document.getElementById("itemViewerTitle");
    const itemViewerMeta = document.getElementById("itemViewerMeta");
    const itemViewerContent = document.getElementById("itemViewerContent");
    const viewerSearch = document.getElementById("viewerSearch");

    const geminiApiKeyInput = document.getElementById("geminiApiKeyInput");
    const generateNotesBtn = document.getElementById("generateNotesBtn");

    // Current State
    let currentCourseData = null;
    let selectedItemContent = "";

    // Delete Course Handler
    deleteCourseBtn.addEventListener("click", async () => {
        const slug = courseSelect.value;
        if (!slug) return;

        const courseTitle = currentCourseData ? currentCourseData.title : slug;
        const confirmDelete = confirm(`Are you sure you want to delete '${courseTitle}' and its saved notes?`);
        if (!confirmDelete) return;

        try {
            const res = await fetch(`/api/course/${slug}`, { method: "DELETE" });
            const data = await res.json();
            if (data.success) {
                appendLogLine(`[SYSTEM] Course '${courseTitle}' deleted successfully.`);
                currentCourseData = null;
                syllabusTree.innerHTML = '<div class="placeholder-text">Select or scrape a course to view syllabus items.</div>';
                itemViewerTitle.textContent = "No Item Selected";
                itemViewerMeta.textContent = "Select an item from the syllabus on the left";
                itemViewerContent.textContent = "Click on any video transcript or reading item to preview content.";
                notebooklmExportBanner.classList.add("hidden");
                deleteCourseBtn.classList.add("hidden");
                
                // Clear AI note panes
                document.getElementById("studyGuidePane").innerHTML = '<div class="placeholder-text">Select a course and click "Generate All Notes" to create a Master Study Guide.</div>';
                document.getElementById("glossaryPane").innerHTML = '<div class="placeholder-text">Click "Generate All Notes" to create a Key Concepts Glossary.</div>';
                document.getElementById("flashcardsPane").innerHTML = '<div class="placeholder-text">Click "Generate All Notes" to create Q&A Flashcards.</div>';
                document.getElementById("audioScriptPane").innerHTML = '<div class="placeholder-text">Click "Generate All Notes" to create a 2-Host Audio Overview Script.</div>';

                await loadCourseList();
            } else {
                alert(`Error deleting course: ${data.detail}`);
            }
        } catch (err) {
            alert(`Error deleting course: ${err.message}`);
        }
    });

    // 1. WebSocket Log Receiver
    function initWebSocket() {
        const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
        const wsUrl = `${protocol}//${window.location.host}/ws/logs`;
        const ws = new WebSocket(wsUrl);

        ws.onmessage = (event) => {
            try {
                const data = JSON.parse(event.data);
                if (data.type === "log") {
                    appendLogLine(data.message);
                }
            } catch (err) {
                appendLogLine(event.data);
            }
        };

        ws.onclose = () => {
            setTimeout(initWebSocket, 3000);
        };
    }

    function appendLogLine(msg) {
        const line = document.createElement("div");
        line.className = "log-line";
        if (msg.includes("Error") || msg.includes("Redirected")) {
            line.classList.add("error");
        } else if (msg.includes("Successfully") || msg.includes("Navigating") || msg.includes("Processing")) {
            line.classList.add("info");
        }
        line.textContent = msg;
        terminalLogFeed.appendChild(line);
        terminalLogFeed.scrollTop = terminalLogFeed.scrollHeight;
    }

    clearLogsBtn.addEventListener("click", () => {
        terminalLogFeed.innerHTML = "";
    });

    // 2. Auth Management
    async function checkAuthStatus() {
        try {
            const res = await fetch("/api/auth/status");
            const data = await res.json();
            if (data.authenticated) {
                authStatusBadge.className = "status-badge status-authenticated";
                authStatusText.textContent = "Authenticated (CAUTH Ready)";
            } else {
                authStatusBadge.className = "status-badge status-unauthenticated";
                authStatusText.textContent = "Not Authenticated";
            }
        } catch (e) {
            console.error(e);
        }
    }

    authModalBtn.addEventListener("click", () => authModal.classList.remove("hidden"));
    closeAuthModalBtn.addEventListener("click", () => authModal.classList.add("hidden"));

    saveCookieBtn.addEventListener("click", async () => {
        const val = cauthCookieInput.value.strip ? cauthCookieInput.value.strip() : cauthCookieInput.value.trim();
        if (!val) return alert("Please enter a valid CAUTH cookie value.");
        
        try {
            const res = await fetch("/api/auth/cookie", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ cauth: val })
            });
            const data = await res.json();
            if (data.success) {
                alert("CAUTH cookie saved successfully!");
                authModal.classList.add("hidden");
                checkAuthStatus();
            } else {
                alert(`Error: ${data.detail}`);
            }
        } catch (err) {
            alert(`Error saving cookie: ${err.message}`);
        }
    });

    launchInteractiveBtn.addEventListener("click", async () => {
        authModal.classList.add("hidden");
        appendLogLine("[AUTH] Opening interactive login browser window...");
        try {
            const res = await fetch("/api/auth/interactive", { method: "POST" });
            const data = await res.json();
            if (data.success) {
                appendLogLine("[AUTH] Interactive login successful!");
                checkAuthStatus();
            }
        } catch (err) {
            appendLogLine(`[AUTH Error] ${err.message}`);
        }
    });

    // 3. Course Scraping
    scrapeForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const url = courseUrlInput.value.trim();
        if (!url) return;

        startScrapeBtn.disabled = true;
        startScrapeBtn.innerHTML = `Scanning...`;
        appendLogLine(`[SCRAPER] Starting scraping process for ${url}...`);

        try {
            const res = await fetch("/api/scrape", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ course_url: url })
            });
            const data = await res.json();

            if (data.success) {
                appendLogLine(`[SCRAPER Success] Course '${data.data.title}' scraped successfully!`);
                await loadCourseList();
                courseSelect.value = data.data.slug;
                displayCourseDetail(data.data);
            } else {
                appendLogLine(`[SCRAPER Error] ${data.detail}`);
            }
        } catch (err) {
            appendLogLine(`[SCRAPER Error] ${err.message}`);
        } finally {
            startScrapeBtn.disabled = false;
            startScrapeBtn.innerHTML = `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polygon points="5 3 19 12 5 21 5 3"/></svg> Scrape Course`;
        }
    });

    // 4. Course Selector & Syllabus Renderer
    async function loadCourseList() {
        try {
            const res = await fetch("/api/courses");
            const data = await res.json();
            courseSelect.innerHTML = '<option value="">Select a scraped course...</option>';
            data.courses.forEach(c => {
                const opt = document.createElement("option");
                opt.value = c.slug;
                opt.textContent = `${c.title} (${c.module_count} modules)`;
                courseSelect.appendChild(opt);
            });
        } catch (err) {
            console.error(err);
        }
    }

    courseSelect.addEventListener("change", async () => {
        const slug = courseSelect.value;
        if (!slug) {
            syllabusTree.innerHTML = '<div class="placeholder-text">Select or scrape a course to view syllabus items.</div>';
            notebooklmExportBanner.classList.add("hidden");
            deleteCourseBtn.classList.add("hidden");
            return;
        }

        try {
            const res = await fetch(`/api/course/${slug}`);
            const data = await res.json();
            displayCourseDetail(data);
        } catch (err) {
            console.error(err);
        }
    });

    function displayCourseDetail(courseData) {
        currentCourseData = courseData;
        notebooklmExportBanner.classList.remove("hidden");
        deleteCourseBtn.classList.remove("hidden");
        syllabusTree.innerHTML = "";

        courseData.modules.forEach((mod, modIdx) => {
            const modGroup = document.createElement("div");
            modGroup.className = "module-group";

            const modHeader = document.createElement("div");
            modHeader.className = "module-header";
            modHeader.textContent = `Module ${modIdx + 1}: ${mod.title}`;
            modGroup.appendChild(modHeader);

            mod.items.forEach((item) => {
                const itemLink = document.createElement("div");
                itemLink.className = "item-link";
                const icon = item.type === "video" ? "🎥" : item.type === "reading" ? "📄" : "📝";
                itemLink.innerHTML = `<span>${icon}</span> <span>${item.title}</span>`;

                itemLink.addEventListener("click", () => {
                    document.querySelectorAll(".item-link").forEach(el => el.classList.remove("active"));
                    itemLink.classList.add("active");
                    previewItem(item, courseData.title, mod.title);
                });

                modGroup.appendChild(itemLink);
            });

            syllabusTree.appendChild(modGroup);
        });
    }

    function previewItem(item, courseTitle, moduleTitle) {
        itemViewerTitle.textContent = item.title;
        itemViewerMeta.textContent = `${courseTitle} > ${moduleTitle} (${item.type.toUpperCase()})`;
        selectedItemContent = item.content || "(No content available)";
        itemViewerContent.textContent = selectedItemContent;
    }

    // Search inside transcript viewer
    viewerSearch.addEventListener("input", () => {
        const query = viewerSearch.value.toLowerCase();
        if (!query) {
            itemViewerContent.textContent = selectedItemContent;
            return;
        }
        const lines = selectedItemContent.split("\n");
        const filtered = lines.filter(l => l.toLowerCase().includes(query)).join("\n");
        itemViewerContent.textContent = filtered || "(No matching text found)";
    });

    // 5. Download NotebookLM Package
    downloadZipBtn.addEventListener("click", () => {
        if (!currentCourseData) return;
        window.location.href = `/api/download/notebooklm/${currentCourseData.slug}`;
    });

    // 6. Gemini Note Generation
    generateNotesBtn.addEventListener("click", async () => {
        if (!currentCourseData) return alert("Please select or scrape a course first.");

        const apiKey = geminiApiKeyInput.value.trim();
        generateNotesBtn.disabled = true;
        generateNotesBtn.innerHTML = "Synthesizing Notes...";

        try {
            const res = await fetch("/api/generate-notes", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    course_slug: currentCourseData.slug,
                    api_key: apiKey || null
                })
            });
            const data = await res.json();

            if (data.success) {
                document.getElementById("studyGuidePane").textContent = data.notes.study_guide;
                document.getElementById("glossaryPane").textContent = data.notes.glossary;
                document.getElementById("flashcardsPane").textContent = data.notes.flashcards;
                document.getElementById("audioScriptPane").textContent = data.notes.audio_script;
                alert("All notes successfully generated with Gemini!");
            } else {
                alert(`Generation failed: ${data.detail}`);
            }
        } catch (err) {
            alert(`Error generating notes: ${err.message}`);
        } finally {
            generateNotesBtn.disabled = false;
            generateNotesBtn.innerHTML = `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 2v4M12 18v4M4.93 4.93l2.83 2.83M16.24 16.24l2.83 2.83M2 12h4M18 12h4"/></svg> Generate All Notes`;
        }
    });

    // Tab Navigation
    document.querySelectorAll(".tab-btn").forEach(btn => {
        btn.addEventListener("click", () => {
            document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
            document.querySelectorAll(".tab-content").forEach(c => c.classList.remove("active"));
            btn.classList.add("active");
            document.getElementById(btn.dataset.tab).classList.add("active");
        });
    });

    document.querySelectorAll(".subtab-btn").forEach(btn => {
        btn.addEventListener("click", () => {
            document.querySelectorAll(".subtab-btn").forEach(b => b.classList.remove("active"));
            document.querySelectorAll(".subtab-pane").forEach(p => p.classList.remove("active"));
            btn.classList.add("active");
            document.getElementById(btn.dataset.subtab).classList.add("active");
        });
    });

    // Initial Setup
    initWebSocket();
    checkAuthStatus();
    loadCourseList();
});
