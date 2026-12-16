import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from gh_tin_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        for text in ('We validate Ghana TINs.', 'Ghanaian tax number validation is supported.',
                     'Check Ghana TIN', 'verify gh tin'):
            self.assertEqual(claims(text), (True, False), text)
        self.assertEqual(claims('We do not validate Ghana TIN.'), (False, True))
        self.assertEqual(claims('No Ghana TIN checking; verify gh tin.'), (True, True))
        self.assertEqual(claims(prose('```python\nvalidate Ghana TIN\n```\n~~~\ncheck gh tin\n~~~')), (False, False))
        self.assertEqual(claims('Unrelated prose.'), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.gh.tin\nstdnum.gh.tin.validate(x)',
                       'from stdnum.gh import tin as tax\ntax.is_valid(x)',
                       'from stdnum.gh.tin import validate as check\ncheck(x)',
                       'from custom import is_valid_gh_tin\nis_valid_gh_tin(x)',
                       'obj.check_ghana_tin(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.gh.tin import validate\nvalidate = other\nvalidate(x)',
                       'from stdnum.gh import tin\ntin = other\ntin.validate(x)',
                       'def validate(x): pass\nvalidate(x)', 'broken !'):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate Ghana TINs.\n')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.gh.tin import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'gh_tin_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-gh-tin-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'app.py').write_text('from stdnum.gh.tin import is_valid\nis_valid(x)\n')
            (root / 'README.md').write_text('It does not validate Ghana TIN.\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-gh-tin-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(run(str(root / 'missing')).returncode, 1)

    def test_self_audit(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))

    def test_version(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
        result = subprocess.run([sys.executable, '-m', 'gh_tin_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_tin(self):
        from stdnum.gh import tin
        from stdnum.exceptions import InvalidFormat, InvalidLength, InvalidChecksum
        for name in ('validate', 'is_valid', 'compact', 'calc_check_digit'):
            self.assertTrue(callable(getattr(tin, name)), name)
        self.assertFalse(hasattr(tin, 'format'))
        for value, expected in (("C0000803561", "C0000803561"),
                                *((p + "0000803561", p + "0000803561") for p in "PGQV"),
                                ("c0000803561", "C0000803561"),
                                ("  C0000803561  ", "C0000803561"),
                                ("C000 0803561", "C0000803561"),
                                ("C000000006X", "C000000006X")):
            with self.subTest(value=value):
                self.assertEqual(tin.validate(value), expected)
                self.assertEqual(tin.compact(value), expected)
                self.assertTrue(tin.is_valid(value))
                self.assertEqual(tin.calc_check_digit(expected), expected[-1])
        self.assertEqual(tin.compact('C000-0803561'), 'C000-0803561')
        for exc, values in ((InvalidLength, ('12345', 'C00008035611', '', 'C000-0803561')),
                            (InvalidFormat, ('A0000803561', 'C0100803561')),
                            (InvalidChecksum, ('C0000803562', 'C000080356X', 'C000080356A'))):
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(exc):
                        tin.validate(value)
                    self.assertFalse(tin.is_valid(value))
        for func in (tin.validate, tin.is_valid):
            with self.assertRaises(ValueError):
                func('C00008035A1')


if __name__ == '__main__':
    unittest.main()
