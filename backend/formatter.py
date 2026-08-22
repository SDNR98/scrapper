import re
import zipfile
from io import BytesIO
from pathlib import Path
from bs4 import BeautifulSoup


class CourseFormatter:
    """Formats scraped Coursera transcripts, readings, and modules into NotebookLM-ready source files."""

    @staticmethod
    def clean_vtt_transcript(vtt_text: str) -> str:
        """Cleans WebVTT formatted text into plain text paragraphs without timestamps or duplicate lines."""
        if not vtt_text:
            return ""

        # Split lines
        lines = vtt_text.splitlines()
        clean_lines = []
        seen = set()

        # Regular expressions for VTT header, timestamps, and formatting tags
        timestamp_pattern = re.compile(r"\d{2}:\d{2}[\.:]\d{3}\s*-->\s*\d{2}:\d{2}[\.:]\d{3}")
        tag_pattern = re.compile(r"<[^>]+>")
        cue_number_pattern = re.compile(r"^\d+$")

        for line in lines:
            line = line.strip()
            # Skip empty, headers, timestamps, cue numbers
            if not line or line.startswith("WEBVTT") or line.startswith("NOTE"):
                continue
            if timestamp_pattern.search(line) or cue_number_pattern.match(line):
                continue

            # Remove HTML/subtitle tags like <v Speaker> or <i>
            line_clean = tag_pattern.sub("", line).strip()
            if not line_clean:
                continue

            # Deduplicate contiguous identical lines
            if clean_lines and clean_lines[-1] == line_clean:
                continue

            clean_lines.append(line_clean)

        # Merge lines into readable paragraphs
        paragraphs = []
        current_para = []

        for line in clean_lines:
            current_para.append(line)
            # Break paragraph on sentence endings or every ~4 lines
            if line.endswith((".", "?", "!")) and len(" ".join(current_para)) > 250:
                paragraphs.append(" ".join(current_para))
                current_para = []

        if current_para:
            paragraphs.append(" ".join(current_para))

        return "\n\n".join(paragraphs)

    @staticmethod
    def html_to_markdown(html_content: str) -> str:
        """Converts article HTML content into clean Markdown for readings."""
        if not html_content:
            return ""

        soup = BeautifulSoup(html_content, "html.parser")

        # Remove script and style elements
        for element in soup(["script", "style", "nav", "footer", "button"]):
            element.decompose()

        # Convert headers
        for i in range(1, 7):
            for h in soup.find_all(f"h{i}"):
                h.string = f"\n{'#' * i} {h.get_text().strip()}\n"

        # Convert code blocks
        for pre in soup.find_all("pre"):
            code_text = pre.get_text().strip()
            pre.string = f"\n```\n{code_text}\n```\n"

        # Convert list items
        for li in soup.find_all("li"):
            li.string = f"- {li.get_text().strip()}\n"

        # Extract cleaned text
        text = soup.get_text()
        # Clean up excessive blank lines
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        return text

    @classmethod
    def format_item_notebooklm(cls, course_title: str, module_title: str, item_title: str, item_type: str, item_url: str, raw_content: str) -> str:
        """Formats a single course item into a structured NotebookLM source block."""
        if item_type.lower() == "video":
            content = cls.clean_vtt_transcript(raw_content)
        elif item_type.lower() == "reading":
            content = cls.html_to_markdown(raw_content)
        else:
            content = raw_content.strip()

        header = (
            f"=== {item_title.upper()} ({item_type.capitalize()}) ===\n"
            f"Course: {course_title}\n"
            f"Module: {module_title}\n"
            f"Source URL: {item_url}\n"
            f"--------------------------------------------------\n\n"
        )
        return header + content + "\n\n"

    @classmethod
    def create_notebooklm_zip(cls, course_data: dict) -> bytes:
        """Creates an in-memory ZIP package containing structured source files for NotebookLM."""
        zip_buffer = BytesIO()
        course_title = course_data.get("title", "Coursera_Course")
        safe_course_title = re.sub(r"[^\w\-]", "_", course_title)

        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            full_course_text = f"# {course_title} - Complete Transcripts & Course Text\n\n"

            for module_idx, module in enumerate(course_data.get("modules", []), start=1):
                module_title = module.get("title", f"Module {module_idx}")
                safe_module_title = re.sub(r"[^\w\-]", "_", module_title)
                module_text = f"# {course_title}\n## Module {module_idx}: {module_title}\n\n"

                for item in module.get("items", []):
                    formatted_block = cls.format_item_notebooklm(
                        course_title=course_title,
                        module_title=module_title,
                        item_title=item.get("title", "Untitled Item"),
                        item_type=item.get("type", "Content"),
                        item_url=item.get("url", ""),
                        raw_content=item.get("content", "")
                    )
                    module_text += formatted_block
                    full_course_text += formatted_block

                # Add module file to zip (e.g. Module_1_Introduction.txt)
                filename = f"{module_idx:02d}_{safe_module_title}.txt"
                zf.writestr(filename, module_text)

            # Add full combined course file (Full_Course_Transcripts.txt)
            zf.writestr(f"00_Full_Course_{safe_course_title}.txt", full_course_text)

        zip_buffer.seek(0)
        return zip_buffer.getvalue()
