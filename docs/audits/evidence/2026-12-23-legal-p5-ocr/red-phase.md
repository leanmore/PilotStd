```text

=================================== ERRORS ====================================
____________ ERROR collecting tests/unit/compliance/test_p4_ocr.py ____________
ImportError while importing test module 'D:\PilotStd-wt\legal-p5-ocr\tests\unit\compliance\test_p4_ocr.py'.
Hint: make sure your test modules/packages have valid Python names.
Traceback:
C:\Program Files\Python314\Lib\importlib\__init__.py:88: in import_module
    return _bootstrap._gcd_import(name[level:], package, level)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests\unit\compliance\test_p4_ocr.py:8: in <module>
    from pilotstd.compliance.policy_ocr import clean_ocr_text, run_policy_ocr
E   ModuleNotFoundError: No module named 'pilotstd.compliance.policy_ocr'
============================== warnings summary ===============================
..\..\PilotStd\.venv\Lib\site-packages\_pytest\config\__init__.py:885
  D:\PilotStd\.venv\Lib\site-packages\_pytest\config\__init__.py:885: PytestAssertRewriteWarning: Module already imported so cannot be rewritten; tests.fixtures.notification_fixture
    self.import_plugin(import_spec)

..\..\PilotStd\.venv\Lib\site-packages\_pytest\config\__init__.py:885
  D:\PilotStd\.venv\Lib\site-packages\_pytest\config\__init__.py:885: PytestAssertRewriteWarning: Module already imported so cannot be rewritten; tests.fixtures.workspace_fixture
    self.import_plugin(import_spec)

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
=========================== short test summary info ===========================
ERROR tests/unit/compliance/test_p4_ocr.py
!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
2 warnings, 1 error in 1.40s

```
