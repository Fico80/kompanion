"""Note editing, organization and assistant index stay consistent."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../backend')))
import memory
from capabilities.notes import executor as notes


class NotesEditorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for target, field, value in [(notes, 'NOTES_DIR', Path(self.tmp.name) / 'notes'),
                                     (memory, '_DB_PATH', str(Path(self.tmp.name) / 'memory.db')),
                                     (memory, '_get_embedding', lambda _: None)]:
            mock = patch.object(target, field, value)
            mock.start()
            self.addCleanup(mock.stop)
        memory.init_db()

    def test_lifecycle_and_index(self):
        note = notes.write_note_file('# Python Projekt\nIdeen sammeln', important=True)
        self.assertEqual(note['category'], 'Arbeit & Projekte')
        self.assertTrue(notes.list_note_files()[0]['important'])
        updated = notes.write_note_file('# Urlaub\nHotel buchen', 'Reisen', False, True,
                                        note['name'], note['revision'])
        self.assertTrue(updated['archived'])
        self.assertEqual(len(memory.get_notes()), 1)
        self.assertIn('Hotel', memory.get_notes()[0]['content'])
        self.assertEqual(len(notes.list_note_files('reisen')), 1)
        with self.assertRaises(FileExistsError):
            notes.write_note_file('stale', name=note['name'], revision=note['revision'])
        with self.assertRaises(FileExistsError):
            notes.delete_note_file(note['name'], note['revision'])
        notes.delete_note_file(updated['name'], updated['revision'])
        self.assertEqual(notes.list_note_files(), [])
        self.assertEqual(memory.get_notes(), [])

    def test_legacy_notes_and_symlinks(self):
        root = Path(notes.NOTES_DIR)
        root.mkdir()
        (root / 'old.md').write_text('# Einkauf\nMilch', encoding='utf-8')
        outside = Path(self.tmp.name) / 'outside.md'
        outside.write_text('private', encoding='utf-8')
        (root / 'linked.md').symlink_to(outside)
        self.assertIsNone(notes.read_note_file('linked.md'))
        self.assertEqual(len(notes.list_note_files()), 1)
        note = notes.read_note_file('old.md')
        self.assertEqual(note['category'], 'Alltag')
        notes.write_note_file('# Einkauf\nBrot', name=note['name'], revision=note['revision'])
        self.assertEqual(len(memory.get_notes()), 1)
        with self.assertRaises(FileNotFoundError):
            notes.write_note_file('bad', name='../outside.md')
        self.assertEqual(outside.read_text(), 'private')

    def test_suggestions_do_not_modify_notes(self):
        with patch.object(notes, 'llm_complete', return_value='{"category":"Mein Projekt","important":true}'):
            result = notes.suggest_note_organization('Meeting')
        self.assertEqual(result['source'], 'assistant')
        self.assertTrue(result['important'])
        with patch.object(notes, 'llm_complete', return_value='not json'):
            result = notes.suggest_note_organization('Milch kaufen')
        self.assertEqual(result['category'], 'Alltag')
        self.assertEqual(result['source'], 'local')
        self.assertEqual(notes.list_note_files(), [])

    def test_edit_keeps_creation_time_and_skips_unneeded_embedding(self):
        calls = []

        def fake_embedding(text):
            calls.append(text)
            return [1.0, 0.0]

        with patch.object(memory, '_get_embedding', fake_embedding):
            note = notes.write_note_file('# Alt\nInhalt')
            path = str(Path(notes.NOTES_DIR) / note['name'])
            with memory._conn() as conn:
                conn.execute("UPDATE notes SET ts = '2020-01-01T00:00:00' WHERE path = ?", (path,))
                conn.commit()
            # Metadata-only change: no new embedding, date unchanged.
            note = notes.write_note_file('# Alt\nInhalt', archived=True,
                                         name=note['name'], revision=note['revision'])
            self.assertEqual(len(calls), 1)
            # Text change: re-embedded, date still unchanged.
            notes.write_note_file('# Alt\nNeuer Inhalt', name=note['name'], revision=note['revision'])
            self.assertEqual(len(calls), 2)
        rows = memory.get_notes()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['ts'], '2020-01-01T00:00:00')
        self.assertIn('Neuer Inhalt', rows[0]['content'])
        self.assertEqual(memory.get_notes_since(7), [])

    def test_new_notes_get_readable_unique_names(self):
        first = notes.write_note_file('# Einkaufsliste für\'s Wochenende!\nMilch')
        self.assertRegex(first['name'], r'^\d{4}-\d{2}-\d{2}_einkaufsliste-fuer-s-wochenende\.md$')
        second = notes.write_note_file('# Einkaufsliste für\'s Wochenende!\nBrot')
        self.assertEqual(second['name'], first['name'][:-3] + '-2.md')
        self.assertIn('Milch', notes.read_note_file(first['name'])['content'])
        plain = notes.write_note_file('Nur ein kurzer Gedanke ohne Überschrift')
        self.assertTrue(plain['name'].endswith('_nur-ein-kurzer-gedanke-ohne-ueberschrift.md'))
        self.assertTrue(notes.write_note_file('???')['name'].endswith('_notiz.md'))

    def test_empty_note_rejected(self):
        with self.assertRaises(ValueError):
            notes.write_note_file('   ')


class NotesEndpointTests(unittest.TestCase):
    def test_routes_validation_and_conflict(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from api.content import router
        app = FastAPI()
        app.include_router(router)
        client = TestClient(app, base_url="http://127.0.0.1:8000")
        self.assertEqual(client.post('/api/notes', json={'content': ''}).status_code, 422)
        with patch.object(notes, 'write_note_file', return_value={'name': 'test.md'}) as save:
            self.assertEqual(client.post('/api/notes', json={'content': '# Test'}).status_code, 200)
            self.assertEqual(save.call_args.kwargs['content'], '# Test')
        with patch.object(notes, 'write_note_file', side_effect=FileExistsError('changed')):
            self.assertEqual(client.put('/api/notes/test.md', json={'content': 'edit'}).status_code, 409)
        with patch.object(notes, 'delete_note_file', side_effect=FileNotFoundError):
            self.assertEqual(client.delete('/api/notes/missing.md?revision=x').status_code, 404)
        with patch.object(notes, 'suggest_note_organization', return_value={'category': 'Test'}):
            self.assertEqual(client.post('/api/notes/organize', json={'content': 'Test'}).json()['category'], 'Test')
