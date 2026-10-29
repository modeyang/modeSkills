"""Contract check for the INVESTRAG adapter shipped inside this skill."""
import importlib.util
import os
import unittest
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1] / 'investrag' / 'build_ontology_view.py'


class InvestragEngineTest(unittest.TestCase):
    def test_engine_exposes_investrag_cli_and_ontology_registry(self):
        os.environ.setdefault('INVESTRAG_ROOT', str(Path.cwd()))
        spec = importlib.util.spec_from_file_location('investrag_engine', ENGINE)
        self.assertIsNotNone(spec)
        self.assertIsNotNone(spec.loader)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(module.ROOT, Path(os.environ['INVESTRAG_ROOT']).resolve())
        self.assertIn('thermal', module.ONTOLOGIES)
        self.assertTrue(callable(module.main))
        self.assertTrue(callable(module.build_data))


if __name__ == '__main__':
    unittest.main()
