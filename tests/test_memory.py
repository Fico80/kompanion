"""Memory store: embeddings, note search, note rows on save/append, SQLite connections."""
import os
import sys
import tempfile
import threading
import unittest
import warnings
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../backend")))

import memory  # noqa: E402

memory._DB_PATH = os.path.join(tempfile.mkdtemp(), "test_memory.db")
memory.init_db()


def _note_count_for_path(path: str) -> int:
    with memory._conn() as c:
        return c.execute("SELECT COUNT(*) FROM notes WHERE path = ?", (path,)).fetchone()[0]


def _clear_notes_db():
    with memory._conn() as c:
        c.execute("DELETE FROM notes")
        c.commit()


def _note_rows_for_path_prefix(prefix: str) -> list[dict]:
    with memory._conn() as c:
        rows = c.execute(
            "SELECT id, content, path, embedding FROM notes WHERE path LIKE ?",
            (prefix + "%",),
        ).fetchall()
    return [dict(r) for r in rows]


def _count_all_notes() -> int:
    with memory._conn() as c:
        return c.execute("SELECT COUNT(*) FROM notes").fetchone()[0]


class TestEmbeddingEnvVar(unittest.TestCase):
    """_get_embedding must use only LLM_API_KEY; NVIDIA_NIM_API_KEY is no longer a fallback."""

    def _fake_embed_endpoint(self, *args, **kwargs):
        resp = MagicMock()
        resp.raise_for_status = MagicMock()
        resp.json.return_value = {"data": [{"embedding": [0.1, 0.2, 0.3]}]}
        return resp

    def test_llm_api_key_enables_embedding(self):
        """When only LLM_API_KEY is set, _get_embedding must succeed."""
        env = {"LLM_API_KEY": "test-key-llm", "NVIDIA_NIM_API_KEY": ""}
        with patch.dict(os.environ, env, clear=True), \
             patch.object(memory, "_EMBED_URL", "https://example.test/v1/embeddings"), \
             patch("requests.post", side_effect=self._fake_embed_endpoint) as mock_post:
            result = memory._get_embedding("hello world")
        self.assertIsNotNone(result, "_get_embedding must return a vector when LLM_API_KEY is set")
        self.assertEqual(result, [0.1, 0.2, 0.3])
        # The key used in the Authorization header must be the LLM_API_KEY value
        headers = mock_post.call_args.kwargs.get("headers") or mock_post.call_args[1].get("headers", {})
        self.assertIn("test-key-llm", headers.get("Authorization", ""))

    def test_nvidia_nim_key_alone_does_not_work(self):
        """NVIDIA_NIM_API_KEY alone must NOT trigger an embedding call — use LLM_API_KEY instead."""
        env = {"LLM_API_KEY": "", "NVIDIA_NIM_API_KEY": "nvidia-key"}
        with patch.dict(os.environ, env, clear=True), \
             patch.object(memory, "_EMBED_URL", "https://example.test/v1/embeddings"), \
             patch("requests.post") as mock_post:
            result = memory._get_embedding("hello world")
        self.assertIsNone(result, "NVIDIA_NIM_API_KEY alone must not be used — set LLM_API_KEY")
        mock_post.assert_not_called()

    def test_no_key_returns_none(self):
        """With both keys absent, _get_embedding must return None (no API call)."""
        env = {"LLM_API_KEY": "", "NVIDIA_NIM_API_KEY": ""}
        with patch.dict(os.environ, env, clear=True), \
             patch.object(memory, "_EMBED_URL", "https://example.test/v1/embeddings"), \
             patch("requests.post") as mock_post:
            result = memory._get_embedding("test")
        self.assertIsNone(result)
        mock_post.assert_not_called()


class TestSearchNotesSubstringExcludesDeleted(unittest.TestCase):
    """search_notes substring fallback must not return rows whose file no longer exists."""

    def setUp(self):
        with memory._conn() as c:
            c.execute("DELETE FROM notes")
            c.commit()

    def _insert_note(self, content: str, path: str):
        with memory._conn() as c:
            c.execute(
                "INSERT INTO notes (ts, content, path, embedding) VALUES (datetime('now'), ?, ?, NULL)",
                (content, path),
            )
            c.commit()

    def test_existing_file_returned_by_substring_search(self):
        tmp = tempfile.NamedTemporaryFile(suffix=".md", delete=False)
        tmp.write(b"hello world note")
        tmp.close()
        try:
            self._insert_note("hello world note", tmp.name)
            with patch.object(memory, "_get_embedding", return_value=None):
                results = memory.search_notes("hello world")
            paths = [r["path"] for r in results]
            self.assertIn(tmp.name, paths, "Existing file must appear in substring results")
        finally:
            os.unlink(tmp.name)

    def test_deleted_file_excluded_from_substring_search(self):
        """A note whose file has been deleted must NOT appear in substring results."""
        ghost_path = "/tmp/__ghost_note_that_does_not_exist__.md"
        # Ensure it really doesn't exist
        if os.path.exists(ghost_path):
            os.unlink(ghost_path)
        self._insert_note("ghost content unique xyz123", ghost_path)

        with patch.object(memory, "_get_embedding", return_value=None):
            results = memory.search_notes("ghost content unique xyz123")

        paths = [r["path"] for r in results]
        self.assertNotIn(ghost_path, paths,
                         "Deleted file must not appear in substring search results")

    def test_null_path_still_returned(self):
        """Notes with path=NULL (no file) must still be returned (they live only in DB)."""
        self._insert_note("null path note for testing", None)
        with patch.object(memory, "_get_embedding", return_value=None):
            results = memory.search_notes("null path note for testing")
        self.assertTrue(any(r["content"] == "null path note for testing" for r in results),
                        "Notes with NULL path must still appear in search results")


class TestSQLiteConnectionClosed(unittest.TestCase):
    """Every _conn() context manager exit must close the underlying connection."""

    def test_connection_is_closed_after_with_block(self):
        """The connection object must report closed after the with block exits."""
        conn_ref = []
        with memory._conn() as c:
            conn_ref.append(c)
        # sqlite3 connections expose a private attribute; closed connections have it set
        # The simplest cross-version check: attempting to execute after close raises ProgrammingError
        with self.assertRaises(Exception):
            conn_ref[0].execute("SELECT 1")

    def test_no_resource_warnings_on_db_operations(self):
        """No ResourceWarning must be emitted when using _conn() for a read operation."""
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            memory.get_stats()   # read-only, exercises _conn()
        resource_warnings = [w for w in caught if issubclass(w.category, ResourceWarning)]
        self.assertEqual(resource_warnings, [],
                         f"ResourceWarnings emitted: {[str(w.message) for w in resource_warnings]}")

    def test_connection_closed_on_exception(self):
        """Even if an exception is raised inside the with block, the connection must be closed."""
        conn_ref = []
        try:
            with memory._conn() as c:
                conn_ref.append(c)
                raise RuntimeError("simulated failure")
        except RuntimeError:
            pass
        with self.assertRaises(Exception):
            conn_ref[0].execute("SELECT 1")

    def test_concurrent_operations_each_get_own_connection(self):
        """Multiple threads must each open and close their own connection independently."""
        errors = []

        def worker():
            try:
                memory.get_stats()  # opens and closes a connection
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=worker) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(errors, [], f"Thread errors: {errors}")


class TestAppendNoteNoDuplicateRows(unittest.TestCase):
    """Every note file must have exactly ONE row in the notes table, regardless
    of how many times it has been appended to."""

    def setUp(self):
        _clear_notes_db()
        self.notes_dir = tempfile.mkdtemp()

    def _make_note_file(self, content: str = "Initial content") -> str:
        path = os.path.join(self.notes_dir, "test-note.md")
        Path(path).write_text(f"# Header\n\n{content}\n")
        return path

    def test_append_does_not_insert_new_row(self):
        """Calling append_note on an existing note must not add a DB row."""
        from capabilities.notes.executor import append_note

        path = self._make_note_file("First version of the note.")
        # Manually insert the initial DB record (simulating what save_note does)
        memory.record_note("First version of the note.", path)

        self.assertEqual(_note_count_for_path(path), 1, "Setup: expected 1 row before append")

        # Patch find so we can mock the search result
        with patch.object(memory, "_get_embedding", return_value=None), \
             patch.object(memory, "search_notes", return_value=[{"content": "First version of the note.", "path": path, "ts": "2025-01-01", "similarity": None}]):
            append_note("test-note", "Appended paragraph.", response_lang="en")

        self.assertEqual(
            _note_count_for_path(path), 1,
            "append_note must NOT insert a new DB row — the note already has a record",
        )

    def test_multiple_appends_still_one_row(self):
        """Three appends in a row must still leave exactly one DB row."""
        from capabilities.notes.executor import append_note

        path = self._make_note_file("Original.")
        memory.record_note("Original.", path)

        with patch.object(memory, "_get_embedding", return_value=None), \
             patch.object(memory, "search_notes", return_value=[{"content": "Original.", "path": path, "ts": "2025-01-01", "similarity": None}]):
            for i in range(3):
                append_note("test-note", f"Addition {i}.", response_lang="en")

        self.assertEqual(_note_count_for_path(path), 1,
                         "Three appends must still leave exactly one DB row")

    def test_save_note_then_append_one_row(self):
        """save_note() followed by append_note() must produce exactly one DB row."""
        from capabilities.notes import executor as notes_exec

        with patch.object(memory, "_get_embedding", return_value=None), \
             patch.object(notes_exec, "_format_note", side_effect=lambda t, _: t), \
             patch.object(notes_exec, "NOTES_DIR", Path(self.notes_dir)):

            notes_exec.save_note("My original note content.", response_lang="en")

        rows = _note_rows_for_path_prefix(self.notes_dir)
        self.assertEqual(len(rows), 1, "save_note must insert exactly one row")
        path = rows[0]["path"]

        with patch.object(memory, "_get_embedding", return_value=None), \
             patch.object(memory, "search_notes", return_value=[{"content": "My original note content.", "path": path, "ts": "2025-01-01", "similarity": None}]):
            from capabilities.notes.executor import append_note
            append_note("original note", "Additional content.", response_lang="en")

        all_rows = _note_rows_for_path_prefix(self.notes_dir)
        self.assertEqual(len(all_rows), 1, "After one save + one append: must still be one DB row")


class TestSaveNoteDBAfterDisk(unittest.TestCase):
    """If the file write fails, no DB row should be created."""

    def setUp(self):
        _clear_notes_db()
        self.notes_dir = tempfile.mkdtemp()

    def test_no_db_row_when_file_write_fails(self):
        """If open() raises an exception, save_note must not leave a DB orphan."""
        import builtins

        from capabilities.notes import executor as notes_exec

        initial_count = _count_all_notes()

        real_open = builtins.open

        def _failing_open(path, *args, **kwargs):
            # Allow non-note files (e.g. config reads), only blow up for .md writes
            if isinstance(path, str) and path.endswith(".md") and "w" in str(args):
                raise OSError("Simulated disk full")
            return real_open(path, *args, **kwargs)

        with patch.object(memory, "_get_embedding", return_value=None), \
             patch.object(notes_exec, "_format_note", side_effect=lambda t, _: t), \
             patch.object(notes_exec, "NOTES_DIR", Path(self.notes_dir)), \
             patch("builtins.open", side_effect=_failing_open):
            try:
                notes_exec.save_note("This note will fail to write.", response_lang="en")
            except OSError:
                pass

        final_count = _count_all_notes()
        self.assertEqual(
            initial_count, final_count,
            f"A failed file write must not add a DB row (before={initial_count}, after={final_count})",
        )

    def test_db_row_exists_after_successful_save(self):
        """A successful save_note must create exactly one DB row."""
        from capabilities.notes import executor as notes_exec

        with patch.object(memory, "_get_embedding", return_value=None), \
             patch.object(notes_exec, "_format_note", side_effect=lambda t, _: t), \
             patch.object(notes_exec, "NOTES_DIR", Path(self.notes_dir)):
            result = notes_exec.save_note("A successful note.", response_lang="en")

        self.assertTrue(result["success"])
        path = result["details"]["path"]
        self.assertTrue(os.path.exists(path), "Note file must exist on disk")
        self.assertEqual(_note_count_for_path(path), 1, "Must be exactly one DB row")

    def test_similar_notes_found_before_self_is_in_db(self):
        """find_similar_notes() must search BEFORE the new note is inserted.
        Concretely: saving two notes about the same topic must NOT return the
        note itself as its own similar match."""
        from capabilities.notes import executor as notes_exec

        fake_embedding = [0.1] * 10

        def _fake_embed(text):
            return fake_embedding

        with patch.object(memory, "_get_embedding", side_effect=_fake_embed), \
             patch.object(notes_exec, "_format_note", side_effect=lambda t, _: t), \
             patch.object(notes_exec, "NOTES_DIR", Path(self.notes_dir)):
            # Save first note — no similar notes yet
            result1 = notes_exec.save_note("Topic A first note.", response_lang="en")
            self.assertEqual(result1["details"]["similar"], [],
                             "First note must have no similar matches")

            # Save second note about the same topic — should find first, NOT itself
            result2 = notes_exec.save_note("Topic A second note.", response_lang="en")

        similar2 = result2["details"]["similar"]
        path2 = result2["details"]["path"]
        self_refs = [s for s in similar2 if s.get("path") == path2]
        self.assertEqual(self_refs, [],
                         "A note must never appear as similar to itself")


if __name__ == "__main__":
    unittest.main()
