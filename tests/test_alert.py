"""Unit tests for the low health alert: detector, settings validation, fade envelope and sound."""
import os
import tempfile
import unittest
from unittest import mock

from huddidor import alert


def run(det, fractions, combat=True):
    return [det.update(f, combat) for f in fractions]


class DetectorTests(unittest.TestCase):
    def setUp(self):
        self.d = alert.LowHealthAlert(0.5, 0.6)

    def test_starts_armed_and_quiet_at_full_health(self):
        self.assertTrue(self.d.armed)
        self.assertEqual(run(self.d, [1.0, 1.0, 0.9, 0.7]), [False] * 4)

    def test_fires_below_threshold_once(self):
        self.assertEqual(run(self.d, [1.0, 0.6, 0.49, 0.4, 0.1]), [False, False, True, False, False])

    def test_exactly_at_threshold_does_not_fire(self):
        self.assertEqual(run(self.d, [1.0, 0.5]), [False, False])

    def test_fluctuating_around_threshold_fires_once(self):
        self.assertEqual(run(self.d, [1, .49, .51, .49, .55, .48, .58, .47]).count(True), 1)

    def test_rearms_at_recovery(self):
        self.assertEqual(run(self.d, [1, .49, .59, .45, .6, .45]), [False, True, False, False, False, True])

    def test_never_fires_outside_combat(self):
        self.assertEqual(run(self.d, [1, .1], combat=False), [False, False])

    def test_pause_preserves_disarmed_state(self):
        run(self.d, [1, .4])
        self.d.update(.4, False)
        self.assertFalse(self.d.update(.3, True))

    def test_rearms_outside_combat_but_fires_only_in_combat(self):
        run(self.d, [1, .4])
        self.assertFalse(self.d.update(.7, False))
        self.assertTrue(self.d.armed)
        self.assertTrue(self.d.update(.4, True))

    def test_reset_rearms(self):
        run(self.d, [1, .4])
        self.assertFalse(self.d.armed)
        self.d.reset()
        self.assertTrue(self.d.armed)

    def test_custom_thresholds(self):
        d = alert.LowHealthAlert(0.3, 0.8)
        self.assertEqual(run(d, [1, .4, .29, .79, .28, .8, .29]),
                         [False, False, True, False, False, False, True])


class ValidateSettingsTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(alert.validate_settings(0.5, 0.6, 2.0), (0.5, 0.6, 2.0, None))

    def test_recovery_must_exceed_threshold(self):
        for threshold, recovery in ((0.5, 0.5), (0.6, 0.5)):
            result = alert.validate_settings(threshold, recovery, 2.0)
            self.assertEqual(result[:3], (0.5, 0.6, 2.0))
            self.assertIn('using defaults', result[3])

    def test_fractions_must_be_valid(self):
        for threshold, recovery in ((0, 0.6), (-0.1, 0.6), (0.5, 1.5), (float('nan'), 0.6), (0.5, float('inf'))):
            self.assertIsNotNone(alert.validate_settings(threshold, recovery, 2.0)[3], (threshold, recovery))

    def test_recovery_of_one_is_allowed(self):
        self.assertEqual(alert.validate_settings(0.5, 1.0, 2.0), (0.5, 1.0, 2.0, None))

    def test_duration_must_be_positive(self):
        for duration in (0, -1, float('nan')):
            result = alert.validate_settings(0.4, 0.7, duration)
            self.assertEqual(result[:3], (0.4, 0.7, 2.0))
            self.assertIn('duration', result[3])

    def test_both_problems_give_one_warning(self):
        result = alert.validate_settings(0.9, 0.2, -1)
        self.assertEqual(result[:3], (0.5, 0.6, 2.0))
        self.assertEqual(result[3].count('low_health_alert'), 1)


class AlphaTests(unittest.TestCase):
    def test_starts_fully_visible(self):
        self.assertEqual(alert.alert_alpha(0.0, 2.0), 1.0)

    def test_pulses_twice_then_holds(self):
        self.assertAlmostEqual(alert.alert_alpha(0.15, 2.0), 1.0 - alert.PULSE_DEPTH, places=6)
        self.assertAlmostEqual(alert.alert_alpha(0.30, 2.0), 1.0, places=6)
        self.assertAlmostEqual(alert.alert_alpha(0.45, 2.0), 1.0 - alert.PULSE_DEPTH, places=6)
        self.assertEqual(alert.alert_alpha(0.9, 2.0), 1.0)
        self.assertEqual(alert.alert_alpha(1.0, 2.0), 1.0)

    def test_fades_out_smoothly_to_zero(self):
        start = 2.0 - alert.FADE_SECONDS
        values = [alert.alert_alpha(start + alert.FADE_SECONDS * i / 10, 2.0) for i in range(11)]
        self.assertEqual(values[0], 1.0)
        self.assertEqual(values[-1], 0.0)
        self.assertEqual(values, sorted(values, reverse=True))
        self.assertTrue(all(0.0 <= v <= 1.0 for v in values))

    def test_outside_the_duration_is_invisible(self):
        self.assertEqual(alert.alert_alpha(-0.1, 2.0), 0.0)
        self.assertEqual(alert.alert_alpha(2.0, 2.0), 0.0)
        self.assertEqual(alert.alert_alpha(5.0, 2.0), 0.0)

    def test_short_duration_still_ends_at_zero(self):
        self.assertEqual(alert.alert_alpha(0.5, 0.5), 0.0)
        self.assertGreater(alert.alert_alpha(0.1, 0.5), 0.0)

    def test_depends_only_on_real_elapsed_seconds(self):
        self.assertEqual(alert.alert_alpha(1.5, 2.0), alert.alert_alpha(1.5, 2.0))


class SoundTests(unittest.TestCase):
    def setUp(self):
        alert._playback = None

    def tearDown(self):
        alert._playback = None

    def test_sound_file_exists(self):
        self.assertTrue(os.path.isfile(alert.SOUND_PATH))
        self.assertTrue(alert.SOUND_PATH.lower().endswith('.ogg'))

    def test_ogg_plays_through_miniaudio(self):
        device = mock.Mock()
        with mock.patch('miniaudio.PlaybackDevice', return_value=device) as device_cls, \
                mock.patch('miniaudio.stream_file', return_value=iter([b'pcm'])) as stream:
            self.assertTrue(alert.play_sound())
        device_cls.assert_called_once_with()
        stream.assert_called_once_with(alert.SOUND_PATH)
        device.start.assert_called_once()
        self.assertIs(alert._playback, device)

    def test_wav_plays_through_winsound(self):
        import winsound
        with tempfile.NamedTemporaryFile(suffix='.wav') as file, \
                mock.patch('winsound.PlaySound') as play:
            self.assertTrue(alert.play_sound(file.name))
        play.assert_called_once()
        path, flags = play.call_args[0]
        self.assertEqual(path, file.name)
        self.assertTrue(flags & winsound.SND_ASYNC)
        self.assertTrue(flags & winsound.SND_FILENAME)
        self.assertFalse(flags & winsound.SND_LOOP)

    def test_new_sound_stops_the_previous_playback(self):
        first, second = mock.Mock(), mock.Mock()
        with mock.patch('miniaudio.PlaybackDevice', side_effect=[first, second]), \
                mock.patch('miniaudio.stream_file', return_value=iter([b'pcm'])):
            alert.play_sound()
            alert.play_sound()
        first.close.assert_called_once()
        self.assertIs(alert._playback, second)

    def test_missing_file_is_skipped_quietly(self):
        with mock.patch('miniaudio.PlaybackDevice') as device_cls, \
                mock.patch('winsound.PlaySound') as play:
            self.assertFalse(alert.play_sound(os.path.join(os.path.dirname(__file__), 'no-such.ogg')))
        device_cls.assert_not_called()
        play.assert_not_called()

    def test_playback_errors_do_not_propagate(self):
        with mock.patch('miniaudio.PlaybackDevice', side_effect=RuntimeError('no audio device')):
            self.assertFalse(alert.play_sound())

    def test_failed_start_closes_the_device(self):
        device = mock.Mock()
        device.start.side_effect = RuntimeError('bad stream')
        with mock.patch('miniaudio.PlaybackDevice', return_value=device), \
                mock.patch('miniaudio.stream_file', return_value=iter([b'pcm'])):
            self.assertFalse(alert.play_sound())
        device.close.assert_called_once()
        self.assertIsNone(alert._playback)


if __name__ == '__main__':
    unittest.main()
