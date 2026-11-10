"""Freeze code-side LLM responses so every arm judges the same programs.

Responses are keyed by ``(task_type, ordinal)``: the n-th GENERATE_MUTANTS
call of a problem always receives the n-th recorded response, whatever the
prompt now says.  Prompts legitimately differ between arms (for example the
test model built by the arm is embedded in the solution prompt), so keying by
prompt hash would always miss.  The prompt hash is still stored and every
replay reports whether it changed.

The pipeline issues LLM calls sequentially (parallel blocks only judge), so
the ordinal is stable.  Failed calls are recorded too: replaying an arm must
fail at the same ordinal, otherwise the sequence after it would diverge.
"""

from __future__ import annotations

import copy
import hashlib
import json
import threading
from datetime import UTC, datetime
from pathlib import Path

from testgen.experiment.config import ExperimentConfigError
from testgen.llm_contract import LLMRequest, LLMTransportError

STORE_VERSION = 1


class FrozenMissError(LLMTransportError):
    """Replay-only mode found no recorded response for this ordinal."""


class FrozenReplayedError(LLMTransportError):
    """The recorded call failed; the replay fails the same way."""


class FrozenResponseStore:
    def __init__(self, root: Path, problem_id: str, mode: str, code_model: str, *, arm_id: str = "") -> None:
        if mode not in {"record", "replay", "replay_or_record"}:
            raise ValueError(f"unsupported frozen mode {mode!r}")
        self.mode = mode
        self.directory = Path(root) / problem_id
        self.path = self.directory / "code-responses.jsonl"
        self.manifest_path = self.directory / "manifest.json"
        self.code_model = code_model
        self._lock = threading.Lock()
        self._counters: dict[str, int] = {}
        self._entries: dict[tuple[str, int], dict] = {}
        self.stats = {"replayed": 0, "recorded": 0, "live_misses": 0, "prompt_changed": 0, "replayed_errors": 0}
        if self.path.exists():
            if mode == "record":
                raise ExperimentConfigError(
                    f"{self.path} already exists; record mode never overwrites a "
                    "frozen set (delete it explicitly or use replay_or_record)"
                )
            self._load()
        elif mode == "replay":
            raise ExperimentConfigError(
                f"replay mode needs a recorded set at {self.path}; run the "
                "reference arm with frozen_mode=record or replay_or_record first"
            )
        # A record made while replaying an existing set means this arm needed
        # a call the reference run never made: the code side diverged.
        self._had_recorded_set = bool(self._entries)
        if self.manifest_path.exists():
            manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
            recorded_model = manifest.get("code_model")
            if recorded_model and recorded_model != code_model:
                raise ExperimentConfigError(
                    f"frozen set {self.directory} was recorded with code model "
                    f"{recorded_model!r}, arm uses {code_model!r}"
                )
        else:
            self.directory.mkdir(parents=True, exist_ok=True)
            self.manifest_path.write_text(
                json.dumps(
                    {
                        "store_version": STORE_VERSION,
                        "problem_id": problem_id,
                        "code_model": code_model,
                        "created_at": datetime.now(UTC).isoformat(),
                        "created_by_arm": arm_id,
                        "key": "(task_type, ordinal)",
                    },
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )

    def _load(self) -> None:
        with self.path.open("r", encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, 1):
                if not line.strip():
                    continue
                try:
                    entry = json.loads(line)
                    key = (entry["task_type"], int(entry["ordinal"]))
                except (json.JSONDecodeError, KeyError, ValueError, TypeError) as error:
                    raise ExperimentConfigError(f"{self.path}:{line_number}: corrupt frozen entry: {error}") from None
                self._entries[key] = entry

    def _append(self, entry: dict) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(entry, ensure_ascii=False) + "\n")
        self._entries[(entry["task_type"], entry["ordinal"])] = entry

    def ask(self, request: LLMRequest, client) -> tuple[dict, str, dict]:
        """Return ``(result, source, details)``; source is frozen_replay or frozen_record."""
        task = request.task_type.value
        prompt_sha = hashlib.sha256(request.prompt.encode("utf-8")).hexdigest()
        with self._lock:
            ordinal = self._counters.get(task, 0)
            self._counters[task] = ordinal + 1
            entry = self._entries.get((task, ordinal))
        details = {"ordinal": ordinal}
        if entry is not None:
            changed = entry.get("prompt_sha256") != prompt_sha
            details["prompt_changed"] = changed
            with self._lock:
                self.stats["replayed"] += 1
                self.stats["prompt_changed"] += int(changed)
            if "error" in entry:
                with self._lock:
                    self.stats["replayed_errors"] += 1
                raise FrozenReplayedError(f"frozen {task}#{ordinal} failed when recorded: {entry['error']}")
            return copy.deepcopy(entry["response"]), "frozen_replay", details
        if self.mode == "replay":
            raise FrozenMissError(f"no frozen response for {task}#{ordinal} in {self.path}")
        live_miss = self._had_recorded_set
        record = {
            "task_type": task,
            "ordinal": ordinal,
            "label": request.label,
            "prompt_sha256": prompt_sha,
            "code_model": self.code_model,
            "recorded_at": datetime.now(UTC).isoformat(),
        }
        try:
            result = client.ask(request)
        except Exception as error:  # recorded, then re-raised unchanged
            with self._lock:
                self._append({**record, "error": f"{type(error).__name__}: {error}"})
                self.stats["recorded"] += 1
                self.stats["live_misses"] += int(live_miss)
            raise
        with self._lock:
            self._append({**record, "response": result})
            self.stats["recorded"] += 1
            self.stats["live_misses"] += int(live_miss)
        details["live_miss"] = live_miss
        return result, "frozen_record", details

    def summary(self) -> dict:
        return {
            "directory": str(self.directory),
            "mode": self.mode,
            "code_model": self.code_model,
            **self.stats,
            "calls_by_task": dict(self._counters),
        }
