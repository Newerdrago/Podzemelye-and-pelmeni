"""Пасхалки доступны на всех ветвях и не дублируют редкую награду."""
import contextlib
import io
import unittest
from unittest.mock import patch
from game import easter_eggs as eggs
from game.characters import get_character
from game.engine import Game
from game.items import apply_item_effect
from game.models import PlayerState
from game.story import SCENES


def make_player():
    ch = get_character('grandma')
    return PlayerState(None, 'Герой', ch, ch.base_hp, ch.base_hp, ch.base_mana, ch.base_mana, ch.base_luck)


class EasterEggTest(unittest.TestCase):
    def test_every_branch_and_character_has_access(self):
        for egg in eggs.EGGS:
            scenes = [s for s in SCENES.values() if s.step == egg.step]
            self.assertGreaterEqual(len(scenes), 2)
            self.assertTrue(all(s.encounter is None for s in scenes))
            self.assertIsNotNone(eggs.available(make_player(), egg.step))

    def test_collection_reward_once_and_usable(self):
        hero = make_player()
        for number, egg in enumerate(eggs.EGGS, 1):
            count, reward = eggs.discover(hero, egg)
            self.assertEqual(count, number)
            self.assertEqual(reward, number == 4)
            self.assertIsNone(eggs.available(hero, egg.step))
        self.assertEqual(eggs.discover(hero, eggs.EGGS[-1]), (4, False))
        self.assertEqual(len(hero.inventory), 1)
        reward = hero.inventory[0]
        self.assertTrue(reward.consumable)
        apply_item_effect(hero, reward)
        self.assertEqual(hero.flags['next_roll_bonus'], 7)

    def test_finding_is_optional_and_returns_to_same_scene(self):
        hero = make_player()
        game = Game(use_db=False); game.player = hero
        scene = next(s for s in SCENES.values() if s.step == 3)
        with patch('game.engine.ui.menu', side_effect=[len(scene.actions)+1, 0]), patch('game.engine.ui.pause'), contextlib.redirect_stdout(io.StringIO()):
            selected = game.present_scene(scene)
        self.assertIs(selected, scene.actions[0])
        self.assertTrue(hero.flags['easter_button'])
        self.assertEqual(len(hero.journal), 1)

    def test_new_player_starts_without_findings(self):
        hero = make_player()
        self.assertTrue(all(eggs.available(hero, e.step) for e in eggs.EGGS))
        self.assertFalse(hero.inventory)
