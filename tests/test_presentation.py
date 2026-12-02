import unittest
from datetime import datetime, timedelta, timezone
from abyss.presentation import choose, presentation, remember


class PresentationTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 2, 12, tzinfo=timezone.utc)
        self.source = {'scene_diversity': True, 'recording_window_hours': 48,
                       'scoring': {'min_score': .3}}

    def view(self, family, score=.75, age=2, quality=.8):
        return {'selection_score': score, 'quality': {'score': quality},
                'captured_at': (self.now - timedelta(hours=age)).isoformat(),
                'framing': {'scene_id': family, 'framing_score': .9 if family else 0}}

    def test_context_families_rotate_without_altering_intrinsic_scores(self):
        views = [self.view('overview', .78), self.view('base', .76), self.view('plume', .74)]
        state = {}; selected = []
        for i in range(6):
            now = self.now + timedelta(hours=i*3)
            winner = choose(views, self.source, state.get('scene_history', []), now)
            selected.append(winner['framing']['scene_id'])
            remember(state, winner, self.source, now)
        self.assertEqual(selected, ['overview', 'base', 'plume'] * 2)
        self.assertEqual([v['selection_score'] for v in views], [.78, .76, .74])
        self.assertEqual(len(state['scene_history']), 2)

    def test_freshness_prefers_recent_comparable_view(self):
        recent = self.view('overview', .74, age=2)
        older = self.view('overview', .78, age=46)
        self.assertIs(choose([older, recent], self.source, [], self.now), recent)

    def test_rotation_does_not_promote_failed_quality_or_macro_over_context(self):
        good = self.view('base', .70)
        bad = self.view('plume', .99, quality=.1)
        macro = self.view(None, .80)
        history = [{'scene_id': 'base', 'selected_at': self.now.isoformat()}]
        self.assertIs(choose([good, bad, macro], self.source, history, self.now), good)
        self.assertIsNone(choose([bad], self.source, history, self.now))

    def test_unavailable_context_falls_back_and_other_sources_are_unchanged(self):
        macro = self.view(None, .80)
        self.assertIs(choose([macro], self.source, [], self.now), macro)
        older = self.view('overview', .81, age=46)
        self.assertIs(choose([macro, older], {}, [], self.now), older)

    def test_expired_or_future_history_does_not_apply_penalty(self):
        item = self.view('base')
        history = [{'scene_id': 'base', 'selected_at': (self.now-timedelta(hours=25)).isoformat()},
                   {'scene_id': 'base', 'selected_at': (self.now+timedelta(hours=1)).isoformat()}]
        self.assertEqual(presentation(item, self.source, history, self.now)['scene_penalty'], 0)
