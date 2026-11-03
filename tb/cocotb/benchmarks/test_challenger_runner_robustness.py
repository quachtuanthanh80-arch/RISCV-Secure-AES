"""
Challenger Adversarial Stress Harness: Runner Robustness & Failure Reporting
Simulates various failure modes on run_benchmarks.py's verify_benchmark_suite
and the top-level benchmark aggregation and exit code logic.
"""
import sys
import tempfile
from pathlib import Path
import xml.etree.ElementTree as ET

# Import verify_benchmark_suite from run_benchmarks
sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_benchmarks import verify_benchmark_suite


def run_mock_runner(suites_mock):
    """Replicates the main loop logic of run_benchmarks.py with mock suite functions."""
    total_tests = 0
    total_passed = 0
    total_failed = 0
    suite_errors = []

    for name, run_func, expected in suites_mock:
        try:
            res_xml = run_func()
            ok, n_tests, n_failed = verify_benchmark_suite(name, res_xml, expected)
            total_tests += n_tests
            total_failed += n_failed
            total_passed += (n_tests - n_failed)
            if not ok or n_failed > 0:
                suite_errors.append(f"{name}: {n_failed} failures out of {n_tests} tests")
        except Exception as e:
            suite_errors.append(f"{name}: Exception {e}")
            total_failed += 1

    if suite_errors or total_failed > 0 or total_tests != 19 or total_passed != 19:
        return 1, total_tests, total_passed, total_failed, suite_errors
    return 0, total_tests, total_passed, total_failed, []


def test_runner_robustness():
    print("=" * 60)
    print("RUNNER ADVERSARIAL STRESS TEST SUITE")
    print("=" * 60)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)

        # -------------------------------------------------------------
        # Case 1: XML containing a <failure> tag
        # -------------------------------------------------------------
        xml_fail = tmp_path / "results_fail.xml"
        xml_fail.write_text(
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<testsuites name="results">\n'
            '  <testsuite name="all" tests="10" failures="1" errors="0" package="all">\n'
            '    <testcase classname="test_act" name="test_act_1" time="0.001" />\n'
            '    <testcase classname="test_act" name="test_act_2" time="0.001">\n'
            '      <failure message="AssertionError: Expected 0x80, got 0x00" />\n'
            '    </testcase>\n'
            '  </testsuite>\n'
            '</testsuites>\n'
        )
        ok, n_tests, n_failed = verify_benchmark_suite("ACT Suite", xml_fail, 10)
        assert not ok, "Case 1: verify_benchmark_suite must return ok=False on failure"
        assert n_failed >= 1, f"Case 1: expected n_failed >= 1, got {n_failed}"
        print("[PASS] Case 1: Caught test <failure> tag accurately.")

        # -------------------------------------------------------------
        # Case 2: XML containing an <error> tag
        # -------------------------------------------------------------
        xml_err = tmp_path / "results_err.xml"
        xml_err.write_text(
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<testsuites name="results">\n'
            '  <testsuite name="all" tests="10" failures="0" errors="1" package="all">\n'
            '    <testcase classname="test_act" name="test_act_1" time="0.001" />\n'
            '    <testcase classname="test_act" name="test_act_2" time="0.001">\n'
            '      <error message="Simulator crash or timeout" />\n'
            '    </testcase>\n'
            '  </testsuite>\n'
            '</testsuites>\n'
        )
        ok, n_tests, n_failed = verify_benchmark_suite("ACT Suite", xml_err, 10)
        assert not ok, "Case 2: verify_benchmark_suite must return ok=False on error"
        print("[PASS] Case 2: Caught test <error> tag accurately.")

        # -------------------------------------------------------------
        # Case 3: Test count mismatch (e.g. only 8 tests executed instead of 10)
        # -------------------------------------------------------------
        xml_incomplete = tmp_path / "results_incomplete.xml"
        xml_incomplete.write_text(
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<testsuites name="results">\n'
            '  <testsuite name="all" tests="8" package="all">\n'
            '    <testcase classname="test_act" name="test_act_1" time="0.001" />\n'
            '  </testsuite>\n'
            '</testsuites>\n'
        )
        ok, n_tests, n_failed = verify_benchmark_suite("ACT Suite", xml_incomplete, 10)
        assert not ok, "Case 3: Incomplete test count must trigger failure"
        print("[PASS] Case 3: Caught test count mismatch accurately.")

        # -------------------------------------------------------------
        # Case 4: Missing results.xml file
        # -------------------------------------------------------------
        xml_missing = tmp_path / "nonexistent.xml"
        ok, n_tests, n_failed = verify_benchmark_suite("Missing Suite", xml_missing, 10)
        assert not ok, "Case 4: Missing file must return ok=False"
        assert n_failed == 1, "Case 4: Missing file must report n_failed=1"
        print("[PASS] Case 4: Handled missing results.xml cleanly.")

        # -------------------------------------------------------------
        # Case 5: End-to-end exit code verification
        # -------------------------------------------------------------
        # Clean suite XMLs for all 19 tests
        def make_clean_xml(name, count):
            p = tmp_path / f"clean_{name}.xml"
            cases = "".join(f'<testcase classname="{name}" name="t_{i}" time="0.001"/>\n' for i in range(count))
            p.write_text(
                f'<?xml version="1.0" encoding="utf-8"?>\n'
                f'<testsuites name="results"><testsuite name="all" tests="{count}">{cases}</testsuite></testsuites>'
            )
            return p

        clean_act = make_clean_xml("act", 10)
        clean_emb = make_clean_xml("emb", 5)
        clean_tiny = make_clean_xml("tiny", 2)
        clean_poly = make_clean_xml("poly", 2)

        # 5a: All clean -> exit code 0
        suites_all_clean = [
            ("ACT", lambda: clean_act, 10),
            ("Embench", lambda: clean_emb, 5),
            ("TinyML", lambda: clean_tiny, 2),
            ("PolyBench", lambda: clean_poly, 2),
        ]
        ret, tot, pas, fai, errs = run_mock_runner(suites_all_clean)
        assert ret == 0 and tot == 19 and pas == 19 and fai == 0, f"Expected 0, got {ret}, tot={tot}"
        print("[PASS] Case 5a: All 19 clean tests returns exit code 0.")

        # 5b: 1 test fails in TinyML -> must return exit code 1
        suites_tinyml_fail = [
            ("ACT", lambda: clean_act, 10),
            ("Embench", lambda: clean_emb, 5),
            ("TinyML", lambda: xml_fail, 2), # fail here!
            ("PolyBench", lambda: clean_poly, 2),
        ]
        ret, tot, pas, fai, errs = run_mock_runner(suites_tinyml_fail)
        assert ret == 1, f"Expected exit code 1 when TinyML fails, got {ret}"
        assert fai > 0, "Expected failures recorded"
        print("[PASS] Case 5b: Single suite failure returns exit code 1.")

        # 5c: Exception thrown during build/run -> must return exit code 1
        def throwing_func():
            raise RuntimeError("Build error in iverilog!")

        suites_exception = [
            ("ACT", lambda: clean_act, 10),
            ("Embench", throwing_func, 5),
            ("TinyML", lambda: clean_tiny, 2),
            ("PolyBench", lambda: clean_poly, 2),
        ]
        ret, tot, pas, fai, errs = run_mock_runner(suites_exception)
        assert ret == 1, f"Expected exit code 1 on exception, got {ret}"
        print("[PASS] Case 5c: Exception during runner returns exit code 1.")

    print("\n" + "=" * 60)
    print("ALL RUNNER ADVERSARIAL CASES PASSED 100% CLEANLY!")
    print("=" * 60)


if __name__ == "__main__":
    test_runner_robustness()
