import ast
import os
import unittest


def read_online():
    filename = os.path.join(os.path.dirname(__file__), 'mod_server_online_autoconnect.py')
    with open(filename, 'rb') as handle:
        nodes = ast.parse(handle.read(), filename).body
    selected = [node for node in nodes if isinstance(node, ast.FunctionDef) and node.name == '_extract_online_data']
    target = {}
    exec compile(ast.Module(body=selected), filename, 'exec') in target
    return target['_extract_online_data']


class OnlineDataTest(unittest.TestCase):
    def test_bad_rows_do_not_discard_valid_servers(self):
        payload = [
            {'name': ' EU1 ', 'online': 9000},
            {'name': 5, 'online': 2000},
            {'name': 'bad infinity', 'online': float('inf')},
            {'name': 'bad negative', 'online': -2},
            {'name': 'bad bool', 'online': True},
            {'name': 'EU2', 'online': '10000'},
        ]
        try:
            results = read_online()(payload)
        except (AttributeError, OverflowError) as error:
            self.fail('Ignored valid servers after an invalid row: ' + str(error))
        self.assertEqual({'EU1': 9000, 'EU2': 10000}, results)


if __name__ == '__main__':
    unittest.main()
