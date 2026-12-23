import unittest
from emulator_api import execute, PRESETS, MAX_STAGES


class EmulatorTest(unittest.TestCase):
    def test_presets_finish_with_expected_result(self):
        for preset, expected in [('1', 67), ('2', 1220000)]:
            state = execute({'preset': preset, 'action': 'run'})
            self.assertTrue(state['halted'])
            self.assertFalse(state['limited'])
            self.assertEqual(state['result16' if preset == '1' else 'result32'], expected)

    def test_microstages_and_replay(self):
        request = {'source': 'LDA 10\nADD 20\nSTA [0x420]\nHLT', 'action': 'stage'}
        first = execute(request)
        self.assertEqual((first['stage'], first['stages'], first['registers'][0]['raw']), ('DECODE', 1, 0))
        second = execute(dict(request, stages=first['stages']))
        self.assertEqual((second['stage'], second['stages']), ('EXECUTE', 2))
        third = execute(dict(request, stages=second['stages']))
        self.assertEqual((third['stage'], third['registers'][0]['raw']), ('FETCH', 10))
        end = execute(dict(request, action='run', stages=third['stages']))
        self.assertEqual(end['result16'], 30)
        self.assertTrue(end['halted'])
        # A second window has a fresh processor, not the previous state.
        self.assertEqual(execute(dict(request, action='load'))['registers'][0]['raw'], 0)

    def test_instruction_from_middle_of_cycle(self):
        state = execute({'source': 'LDA -5\nHLT', 'stages': 1, 'action': 'instruction'})
        self.assertEqual(state['stages'], 3)
        self.assertEqual(state['registers'][0]['signed'], -5)

    def test_infinite_loop_bounded(self):
        state = execute({'source': 'JMP 0', 'action': 'run'})
        self.assertTrue(state['limited'])
        self.assertEqual(state['stages'], MAX_STAGES)

    def test_assembly_errors(self):
        for source in ('NOPE 5', 'LDA [oops]', 'STA 5\nHLT'):
            with self.subTest(source=source), self.assertRaises((ValueError, SyntaxError)):
                execute({'source': source, 'action': 'run'})

    def test_invalid_requests(self):
        for payload in ({'stages': -1}, {'stages': MAX_STAGES+1}, {'source': ''}, {'action': 'oops'}, {'preset': '3'}):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                execute(payload)


if __name__ == '__main__':
    unittest.main()
