"""Проверки дневника и условий новых достижений."""
import contextlib
import io
import os
import unittest
from unittest.mock import patch
from game import achievements
from game.characters import get_character
from game.engine import Game
from game.models import PlayerState


def player():
    char = get_character('werewolf')
    return PlayerState(None, 'Гость', char, 10, 10, 5, 5, 5)


class JournalAchievementsTest(unittest.TestCase):
    def test_journal_is_for_current_player_and_escaped_for_web(self):
        game = Game(use_db=False)
        game.player = player()
        out = io.StringIO()
        with patch.dict(os.environ, {'DND_WEB': '1'}), contextlib.redirect_stdout(out):
            game._journal('Встреча с союзником')
        self.assertEqual(game.player.journal, ['Встреча с союзником'])
        self.assertIn('\x1b]7777;', out.getvalue())
        self.assertTrue(out.getvalue().endswith('\x07'))
        self.assertNotIn('Встреча', out.getvalue())  # JSON is ASCII encoded for the terminal

    def test_milestones_and_no_duplicate_unlocks(self):
        hero = player()
        awarded = achievements.check_after_step(hero, 50)
        self.assertTrue({'first_step', 'steps_5', 'steps_10', 'steps_25', 'steps_50'} <= {a.code for a in awarded})
        self.assertFalse(achievements.check_after_step(hero, 50))
        self.assertNotIn('steps_100', hero.achievements)

    def test_personal_choices_items_rolls_and_victory(self):
        hero = player()
        hero.flags.update({f'personal_branch_{i}': 'together' for i in range(5)})
        self.assertEqual({a.code for a in achievements.check_personal(hero)}, {'personal_1', 'personal_5', 'together_5'})
        hero.items_used = 3
        self.assertEqual({a.code for a in achievements.check_after_item_use(hero)}, {'items_1', 'hoarder'})
        hero.rolls_history = [7] * 25
        self.assertTrue({'rolls_10', 'rolls_25'} <= {a.code for a in achievements.check_after_roll(hero, 'success')})
        hero.flags['difficulty'] = 'extreme'
        result = {a.code for a in achievements.check_on_finish(hero, victory=True)}
        self.assertTrue({'victory', 'werewolf_victory', 'extreme_victory'} <= result)
        defeated = player()
        achievements.check_on_finish(defeated, victory=False)
        self.assertNotIn('werewolf_victory', defeated.achievements)
