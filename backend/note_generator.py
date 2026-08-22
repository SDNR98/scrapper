import os
import json
import time
from typing import Dict, Any, Optional
from google import genai
from google.genai import types


class GeminiNoteGenerator:
    """Uses Google Gemini API (gemini-3.6-flash / gemini-3.5-flash / gemini-flash-latest) to generate NotebookLM-style study guides, flashcards, and notes."""

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY")
        if not self.api_key:
            raise ValueError("Google Gemini API Key is required. Please set GEMINI_API_KEY or provide an API Key.")
        self.client = genai.Client(api_key=self.api_key)

    def _truncate_text(self, text: str, max_chars: int = 100000) -> str:
        """Truncates text to safe limits for model processing."""
        if len(text) > max_chars:
            return text[:max_chars] + "\n\n[... content truncated for model context limit ...]"
        return text

    def _generate_with_fallback(self, prompt: str) -> str:
        """Tries active production Gemini models in sequence with automatic retry handling for temporary 503 spikes."""
        candidate_models = [
            "gemini-3.6-flash",
            "gemini-3.5-flash",
            "gemini-flash-latest",
            "gemini-2.5-flash",
            "gemini-pro-latest"
        ]
        last_exception = None

        for model_name in candidate_models:
            # Try model up to 2 times for temporary 503 high demand spikes
            for attempt in range(2):
                try:
                    response = self.client.models.generate_content(
                        model=model_name,
                        contents=prompt,
                    )
                    if response and response.text:
                        return response.text
                except Exception as e:
                    last_exception = e
                    if "503" in str(e) and attempt == 0:
                        time.sleep(1.5)
                        continue
                    print(f"[GeminiNoteGenerator] Model '{model_name}' fallback triggered: {e}")
                    break

        raise RuntimeError(f"All Gemini models failed. Last error: {str(last_exception)}")

    def generate_study_guide(self, course_title: str, full_text: str) -> str:
        """Generates a comprehensive NotebookLM-style Master Study Guide."""
        prompt = (
            f"You are an expert educator creating a comprehensive Master Study Guide for the course: '{course_title}'.\n"
            f"Based on the following extracted course transcripts and reading materials, create a well-structured, in-depth Study Guide.\n\n"
            f"Include:\n"
            f"1. Executive Summary & Course Goals\n"
            f"2. Core Concepts & Technical Breakdown (organized by topic/module)\n"
            f"3. Key Formulas, Code Snippets, or Frameworks (if applicable)\n"
            f"4. Practical Applications & Real-World Examples\n"
            f"5. Summary Bullet Points for Quick Revision\n\n"
            f"Source Material:\n"
            f"{self._truncate_text(full_text)}\n"
        )
        return self._generate_with_fallback(prompt)

    def generate_glossary(self, course_title: str, full_text: str) -> str:
        """Generates a Key Terms Glossary."""
        prompt = (
            f"Create an alphabetical Key Concepts & Glossary for the course: '{course_title}'.\n"
            f"Extract all major technical terms, acronyms, methodologies, and definitions.\n\n"
            f"Format:\n"
            f"- **[Term]**: Concise, clear definition with context from the course.\n\n"
            f"Source Material:\n"
            f"{self._truncate_text(full_text)}\n"
        )
        return self._generate_with_fallback(prompt)

    def generate_flashcards(self, course_title: str, full_text: str) -> str:
        """Generates Practice Flashcards & Q&A Quiz."""
        prompt = (
            f"Create 15-20 high-yield Practice Flashcards & Quiz Questions for the course: '{course_title}'.\n\n"
            f"Format each card as:\n"
            f"### Card [Number]: [Topic]\n"
            f"**Question:** [Clear question]\n"
            f"**Answer:** [Detailed explanation & key takeaway]\n\n"
            f"Source Material:\n"
            f"{self._truncate_text(full_text)}\n"
        )
        return self._generate_with_fallback(prompt)

    def generate_audio_script(self, course_title: str, full_text: str) -> str:
        """Generates a NotebookLM-style 2-host audio podcast overview script."""
        prompt = (
            f"Create a 2-Host Audio Overview Script for the course: '{course_title}', styled after Google NotebookLM Audio Overviews.\n"
            f"Hosts: Host 1 (Alex - enthusiastic host) and Host 2 (Taylor - expert analyst).\n"
            f"Make the discussion engaging, natural, conversational, and packed with insights from the course text.\n\n"
            f"Source Material:\n"
            f"{self._truncate_text(full_text)}\n"
        )
        return self._generate_with_fallback(prompt)

    def generate_all_notes(self, course_data: dict) -> Dict[str, str]:
        """Generates all study artifacts for a course."""
        course_title = course_data.get("title", "Coursera Course")
        
        # Combine full course text
        full_text = f"# {course_title}\n\n"
        for mod in course_data.get("modules", []):
            full_text += f"## {mod.get('title')}\n"
            for item in mod.get("items", []):
                full_text += f"### {item.get('title')}\n{item.get('content')}\n\n"

        return {
            "study_guide": self.generate_study_guide(course_title, full_text),
            "glossary": self.generate_glossary(course_title, full_text),
            "flashcards": self.generate_flashcards(course_title, full_text),
            "audio_script": self.generate_audio_script(course_title, full_text)
        }
