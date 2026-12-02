import imp
import os
import sys
import types
import unittest


class CacheTest(unittest.TestCase):
    def setUp(self):
        self.previous = dict(sys.modules)
        self.addCleanup(self.restore_modules)
        self.module('BigWorld').callback = lambda delay, worker: worker()
        self.results = {}
        self.commands = self.module('AccountCommands')
        for index, key in enumerate(('RES_NON_PLAYER', 'RES_CACHE', 'RES_COOLDOWN', 'RES_STREAM',
                                     'RES_FAILURE', 'CMD_REQ_BATTLE_RESULTS', 'REQUEST_ID_NO_RESPONSE')):
            setattr(self.commands, key, index)
        store = self.module('account_helpers').BattleResultsCache = types.ModuleType('BattleResultsCache')
        store.clean = lambda: None
        store.load = lambda name, arena: self.results.get((name, arena))
        store.convertToFullForm = lambda results: results
        self.module('debug_utils').LOG_CURRENT_EXCEPTION = lambda: self.fail('Unexpected exception')
        path = os.environ.get('CACHE_SUBJECT') or os.path.join(os.path.dirname(__file__), 'mod_battle_results_cache_fix.py')
        loader = imp.load_compiled if path.endswith('.pyc') else imp.load_source
        self.mod = loader('cache_subject', path)
        self.cache = self.mod.FixedBattleResultsCache()

    def module(self, name):
        mod = types.ModuleType(name)
        sys.modules[name] = mod
        return mod

    def restore_modules(self):
        for name in set(sys.modules) - set(self.previous):
            sys.modules.pop(name, None)
        sys.modules.update(self.previous)

    def connect(self, name):
        account = type('Account', (), {})()
        account.name = name
        requests, streams = [], []
        account._doCmdInt3 = lambda *args: requests.append(args[-1])
        account._subscribeForStream = lambda request, callback: streams.append(callback)
        self.cache.setAccount(account)
        self.cache.onAccountBecomePlayer()
        return requests, streams

    def test_old_response_cannot_complete_request_after_relogin(self):
        old, unused_streams = self.connect('old')
        received = []
        self.cache.get(4, lambda *args: received.append(('old', args)))
        self.cache.onAccountBecomeNonPlayer()
        new, streams = self.connect('new')
        self.cache.get(4, lambda *args: received.append(('new', args)))
        old[0](9, self.commands.RES_STREAM, '')
        self.assertEqual([], streams)
        self.assertEqual([], received)
        new[0](10, self.commands.RES_FAILURE, '')
        self.assertEqual([('new', (self.commands.RES_FAILURE, None))], received)

    def test_old_stream_does_not_update_new_account(self):
        old, streams = self.connect('old')
        self.cache.get(4, lambda *args: self.fail('Closed account got a new response'))
        old[0](9, self.commands.RES_STREAM, '')
        self.assertEqual(1, len(streams))
        self.cache.onAccountBecomeNonPlayer()
        new, unused_streams = self.connect('new')
        received = []
        self.cache.get(4, lambda *args: received.append(args))
        streams[0](False, None)
        self.assertEqual([], received)
        new[0](10, self.commands.RES_FAILURE, '')
        self.assertEqual([(self.commands.RES_FAILURE, None)], received)

    def test_background_retry_from_old_account_is_discarded(self):
        old, unused_streams = self.connect('old')
        jobs = []
        sys.modules['BigWorld'].callback = lambda delay, worker: jobs.append(worker)
        self.cache.get(1, lambda *args: None)
        self.cache.get(2, lambda *args: self.fail('Old queued request was submitted again'))
        old[0](9, self.commands.RES_FAILURE, '')
        self.assertEqual(1, len(jobs))
        self.cache.onAccountBecomeNonPlayer()
        new, streams = self.connect('new')
        jobs[0]()
        self.assertEqual([], new)

    def test_queued_cached_result_is_delivered_once(self):
        requests, streams = self.connect('own')
        seen = []
        self.cache.get(1, lambda *args: seen.append(('first', args)))
        callback = lambda *args: seen.append(('queued', args))
        self.cache.get(2, callback)
        self.results['own', 2] = {'credits': 20}
        requests[0](11, self.commands.RES_FAILURE, '')
        self.cache.onAccountBecomeNonPlayer()
        self.assertEqual([
            ('first', (self.commands.RES_FAILURE, None)),
            ('queued', (self.commands.RES_CACHE, {'credits': 20})),
        ], sorted(seen))
        self.assertEqual(1, len(requests))


if __name__ == '__main__':
    unittest.main()
