"""Keeps the model's answers, so a corrected answer sheet can be scored again at once.

The files hold document content. They belong in local/private/ and are never printed.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from kwart.extraction import Context, Document, ModelRun, ModelSettings, ask
from kwart.extraction.llm import FINAL_ERRORS, fingerprint, parse_answer


class AnswerCache:
    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def ask(self, path: Path, doc: Document, ctx: Context, model: ModelSettings, reuse: bool) -> tuple[dict | None, ModelRun, bool]:
        """(answer, run, whether it came from the cache). A real call always refreshes the cache."""
        key = fingerprint(doc, ctx, model)   # changes with the document, the prompt, the model and its settings
        file = self.folder / f"{path.name}.json"
        if reuse and (saved := self._load(file, key)):
            return *saved, True
        answer, run = ask(doc, ctx, model)
        if answer is not None or run.error in FINAL_ERRORS:   # a busy or absent server is worth another try
            self.folder.mkdir(parents=True, exist_ok=True)
            file.write_text(json.dumps({"key": key, "answer": answer, "run": asdict(run)}, ensure_ascii=False), "utf-8")
        return answer, run, False

    @staticmethod
    def _load(file: Path, key: str) -> tuple[dict | None, ModelRun] | None:
        try:
            saved = json.loads(file.read_text("utf-8"))
            if saved["key"] != key:
                return None
            run = ModelRun(**saved["run"])
            answer = None if saved["answer"] is None else parse_answer(json.dumps(saved["answer"]))
        except (OSError, ValueError, KeyError, TypeError):
            return None
        return (answer, run) if answer is not None or run.error in FINAL_ERRORS else None
