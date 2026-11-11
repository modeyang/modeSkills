# project-flow tests

Run these commands from the skill directory:

```bash
sh tests/check_structure.sh
python3 -m unittest discover -s tests -p 'test_*.py'
```

The tests cover the required package, stable named IDs, valid three-file state, project-ID consistency, and the rule that a `done` task must have both progress evidence and an accepted verification record.
