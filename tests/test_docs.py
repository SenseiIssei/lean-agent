"""Checks what an agent or a reader relies on: the skill header, the short forms and the links.

    python -I tests/test_docs.py
"""
import os
import re
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def read(path):
    with open(os.path.join(ROOT, path), encoding="utf8") as f:
        return f.read()


class Docs(unittest.TestCase):
    def test_skill_header(self):
        head, body = re.match(r"---\n(.*?)\n---\n(.*)", read("skills/lean-agent/SKILL.md"), re.S).groups()
        fields = dict(line.split(": ", 1) for line in head.splitlines())
        self.assertEqual(fields["name"], "lean-agent")
        self.assertLessEqual(len(fields["description"]), 1024)  # limit of the SKILL.md format
        self.assertNotIn(": ", fields["description"])  # would break the YAML
        for name in re.findall(r"scripts/([\w.]+\w)", body):
            self.assertTrue(os.path.exists(os.path.join(ROOT, "skills/lean-agent/scripts", name)), name)

    def test_short_forms_say_the_same(self):
        def rules(path):
            return read(path).split("Build every program", 1)[1].split()
        self.assertEqual(rules("AGENTS.md"), rules(".cursor/rules/lean-agent.mdc"))

    def test_local_links_exist(self):
        for doc in ("README.md", "bench/README.md"):
            for link in re.findall(r"(?:\]\(|(?:src|srcset|href)=\")([^)\"#\s]+)", read(doc)):
                if "://" not in link:
                    path = os.path.join(ROOT, os.path.dirname(doc), link)
                    self.assertTrue(os.path.exists(path), f"{doc}: {link}")


if __name__ == "__main__":
    unittest.main()
