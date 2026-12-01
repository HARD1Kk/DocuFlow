"""Smoke test: the installed package must be importable as-is.

Regression guard for the missing build-system: without an installable
package, `python -m docuflow.main` and every test that imports `docuflow`
fail with ModuleNotFoundError.
"""


def test_docuflow_is_importable() -> None:
    import docuflow

    assert docuflow.__file__ is not None
