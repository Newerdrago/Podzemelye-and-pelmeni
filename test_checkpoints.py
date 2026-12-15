"""Проверки контрольных точек и защиты от сломанного JSON."""
import tempfile
import unittest
from pathlib import Path
from game import checkpoints, easter_eggs
from game.characters import get_character
from game.models import PlayerState

class CheckpointTest(unittest.TestCase):
    def test_roundtrip_preserves_character_items_flags_and_journal(self):
        ch = get_character('grandma')
        hero = PlayerState(None, 'Бабуля', ch, 4, 20, 5, 10, 9)
        hero.flags.update({'difficulty': 'hard', 'personal_branch_0': 'together'})
        hero.achievements.add('first_step'); hero.journal.append('Важное событие')
        for egg in easter_eggs.EGGS:
            easter_eggs.discover(hero, egg)
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / 'save.json')
            checkpoints.write(path, hero, 's3_glade', {2})
            restored, scene, seen = checkpoints.read(path)
            self.assertEqual(scene, 's3_glade'); self.assertEqual(seen, {2})
            self.assertEqual(restored.character.id, 'grandma')
            self.assertEqual(restored.hp, 4)
            self.assertEqual(restored.flags['easter_reward'], True)
            self.assertEqual(restored.flags['difficulty'], 'hard')
            self.assertEqual(restored.journal, ['Важное событие'])
            self.assertIn('first_step', restored.achievements)
            self.assertEqual(restored.inventory[0].id, 'star_dumpling')
            checkpoints.delete(path)
            self.assertIsNone(checkpoints.read(path))

    def test_invalid_and_finished_save_not_offered(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'x'
            path.write_text('{broken', encoding='utf8')
            self.assertIsNone(checkpoints.read(str(path)))
            self.assertIsNone(checkpoints.read(None))
